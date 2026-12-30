"""Korea: OpenDART filings -> events.

Event types
  trade    임원·주요주주 특정증권등 소유상황보고서 (원문 '세부변동내역' 표에서 장내매수/장내매도 수량·단가)
  major    주식등의 대량보유상황보고서 (5% 보유)
  buyback  주요사항보고서 자기주식 취득 결정
  control  거래소공시 최대주주 변경
"""
import datetime as dt
import html
import io
import json
import os
import re
import time
import urllib.parse
import zipfile

from common import get, now_kst, to_num

API = "https://opendart.fss.or.kr/api/"
LISTED = {"Y": "코스피", "K": "코스닥"}
DEPTH = 62  # days of history to hold (two '1달' windows of 20 trading days)
RETRY = 10  # later runs that read a trade report again when its document.xml was not ready yet
LATE_H = 72  # after those, once an hour until this many hours after it was first seen (12-15 evening: none for 90 min)


class RateLimited(Exception):
    pass


class Dart:
    def __init__(self, key):
        self.key = key
        self.calls = 0
        self._ele = {}
        self._major = {}

    def call(self, name, **params):
        params["crtfc_key"] = self.key
        raw = get(API + name + "?" + urllib.parse.urlencode(params))
        self.calls += 1
        time.sleep(0.08)
        if raw is None:
            return None
        if name == "document.xml":
            if raw[:2] == b"PK":
                return raw
            text = raw.decode("utf-8", "replace")
            if "<status>020" in text:
                raise RateLimited()
            return None
        data = json.loads(raw.decode("utf-8"))
        st = data.get("status")
        if st == "000":
            return data
        if st == "013":
            return {"list": []}
        if st == "020":
            raise RateLimited()
        raise RuntimeError(f"DART {name} {st} {data.get('message')}")

    def elestock(self, corp):
        if corp not in self._ele:
            data = self.call("elestock.json", corp_code=corp) or {}
            self._ele[corp] = {r.get("rcept_no"): r for r in data.get("list", [])}
        return self._ele[corp]

    def majorstock(self, corp):
        if corp not in self._major:
            data = self.call("majorstock.json", corp_code=corp) or {}
            self._major[corp] = {r.get("rcept_no"): r for r in data.get("list", [])}
        return self._major[corp]


def kind_of(item):
    nm = item.get("report_nm", "")
    if "정정" in nm or item.get("corp_cls") not in LISTED:
        return None
    if "자회사의주요경영사항" in re.sub(r"\s", "", nm):  # a holding company passing on a subsidiary's decision
        return None
    n = re.sub(r"\s|\[.*?\]", "", nm)
    if "소유상황보고서" in n and "임원" in n:
        return "trade"
    if "대량보유상황보고서" in n:
        return "major"
    # the company's own decision is a 주요사항보고서; a bare '자기주식취득결정' on the exchange list (rcept_no ..80..) is a
    # holding company's notice of a subsidiary's (SK스퀘어 20261028800051 = SK하이닉스 20261028000014)
    if n.startswith("주요사항보고서(자기주식취득결정"):
        return "buyback"
    if n == "최대주주변경" or n.startswith("최대주주변경("):
        return "control"
    return None


def scan(d, ty, bgn, end, seen, max_pages, stop_on_seen=True):
    """Newest-first listing; normally stops after a page with nothing new."""
    out, page = [], 1
    while page <= max_pages:
        data = d.call("list.json", bgn_de=bgn, end_de=end, pblntf_ty=ty,
                      page_no=page, page_count=100, sort="date", sort_mth="desc") or {}
        rows = data.get("list", [])
        fresh = [r for r in rows if r.get("rcept_no") not in seen]
        out += fresh
        if not rows or (stop_on_seen and not fresh) or page >= int(data.get("total_page") or 1):
            break
        page += 1
    return out


# ---------- 원문 파싱 ----------
ROW = re.compile(r"<TR\b[^>]*>(.*?)</TR>", re.S | re.I)
CELL = re.compile(r"<(TE|TD|TU|TH)\b([^>]*)>(.*?)</\1>", re.S | re.I)
SIGNED = re.compile(r"\((\+|-|－|＋)\)")
CODE = re.compile(r'\b(?:AUNIT|ACODE)="([A-Z0-9_]+)"')
AVAL = re.compile(r'\bAUNITVALUE="([^"]*)"')
DOT_THOUSANDS = re.compile(r"^\d{1,3}\.\d{3}$")


def _clean(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def unzip_text(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        parts = []
        for n in z.namelist():
            b = z.read(n)
            for enc in ("utf-8", "cp949"):
                try:
                    parts.append(b.decode(enc))
                    break
                except UnicodeDecodeError:
                    continue
        return "\n".join(parts)


def parse_trade_rows(text):
    """Rows of the '세부변동내역' table.

    Cells are read by their DART codes (RPT_RSN 보고사유, MDF_DM 변동일, STR_KND 종류,
    MDF_STK_CNT 증감, ACI_AMT2 단가). Older layouts without codes fall back to column order:
    보고사유 | 변동일 | 종류 | 변동 전 | 증감 | 변동 후 | 단가 | 비고
    """
    out, dotted = [], []
    for row in ROW.findall(text):
        raw = CELL.findall(row)
        if len(raw) < 7:
            continue
        by = {}
        for _, attrs, body in raw:
            m = CODE.search(attrs)
            if m:
                v = AVAL.search(attrs)
                by[m.group(1)] = (_clean(body), v.group(1) if v else "")
        if "RPT_RSN" in by and "MDF_STK_CNT" in by:
            reason = by["RPT_RSN"][0]
            date = by.get("MDF_DM", ("", ""))[1] or by.get("MDF_DM", ("", ""))[0]
            kind = by.get("STR_KND", ("", ""))[0]
            qty_s = by.get("MDF_STK_CNT", ("", ""))[0]
            price_s = by.get("ACI_AMT2", ("", ""))[0]
        else:
            cells = [_clean(c[2]) for c in raw]
            reason = cells[0]
            if not SIGNED.search(reason):
                continue
            date, kind, qty_s, price_s = cells[1], cells[2], cells[4], cells[6]
        if not reason or "합계" in reason.replace(" ", ""):
            continue
        stock = "주" in kind and not any(k in kind for k in ("사채", "권", "증서"))
        qty = abs(to_num(qty_s))
        price = abs(to_num(price_s))
        if "장내매수" in reason:
            cat = "buy"
        elif "장내매도" in reason:
            cat = "sell"
        else:
            cat = "other"
        out.append({
            "reason": SIGNED.sub("", reason).strip(),
            "date": re.sub(r"\D", "", date)[:8],
            "stock": stock,
            "qty": qty,
            "price": price,
            "cat": cat,
        })
        dotted.append(bool(DOT_THOUSANDS.match(price_s.strip())))
    # '1.442' with no comma is 1,442원 typed with a period (20261111000333), when another row backs it (within 10x)
    for r, d in zip(out, dotted):
        k = float(round(r["price"] * 1000))
        if d and any(not dd and o["price"] and k / 10 <= o["price"] <= k * 10 for o, dd in zip(out, dotted)):
            r["price"] = k
    return out


def _clean_role(s):
    s = (s or "").strip()
    return "" if s in ("-", "") else s


HOLDER = re.compile(r'<T[EU]\b[^>]*\b(?:ACODE|AUNIT)="(STF_PSM|MAIN_SH|AFR_UN_RT|MDF_UN_RT)"[^>]*>(.*?)</T[EU]>', re.S)


def parse_holder(text):
    """Role and holding (%) from the report's own cells (직위명 STF_PSM, 주요주주 MAIN_SH, 보고 후 비율 AFR_UN_RT,
    증감 MDF_UN_RT): the values elestock gives, for reports elestock does not list yet (20261110000379)."""
    by = {}
    for code, body in HOLDER.findall(text or ""):
        by.setdefault(code, _clean(body))
    if "AFR_UN_RT" not in by:
        return {}
    role = _clean_role(by.get("STF_PSM")) or ("주요주주" if _clean_role(by.get("MAIN_SH")) else "")
    return {"role": role, "rate": to_num(by["AFR_UN_RT"]), "rateChg": to_num(by.get("MDF_UN_RT"))}


def no_holder(e):
    """Stored with no role and no holding: elestock did not list the report when it was read."""
    return not e.get("role") and not e.get("rate") and not e.get("rateChg")


def _date(rcept_dt):
    return f"{rcept_dt[:4]}-{rcept_dt[4:6]}-{rcept_dt[6:8]}"


def _hours(since, now):
    """Hours from a 'YYYY-MM-DDTHH:MM' (KST) stamp to `now`; no stamp counts as long ago."""
    try:
        t = dt.datetime.strptime(since, "%Y-%m-%dT%H:%M").replace(tzinfo=now.tzinfo)
    except (TypeError, ValueError):
        return float("inf")
    return (now - t).total_seconds() / 3600


def base_event(item, t, seen_at):
    return {
        "id": item["rcept_no"], "mk": "kr", "t": t,
        "date": _date(item["rcept_dt"]), "seen": seen_at,
        "code": item.get("stock_code", ""), "co": item.get("corp_name", ""),
        "corp": item.get("corp_code", ""), "cls": LISTED.get(item.get("corp_cls"), ""),
        "who": item.get("flr_nm", ""),
    }


def build_trade(d, item, seen_at, debug):
    ev = base_event(item, "trade", seen_at)
    e = d.elestock(item["corp_code"]).get(item["rcept_no"], {})
    if e.get("repror"):
        ev["who"] = e["repror"]
    role = _clean_role(e.get("isu_exctv_ofcps"))
    if not role and _clean_role(e.get("isu_main_shrholdr")):
        role = "주요주주"
    ev["role"] = role
    ev["rate"] = to_num(e.get("sp_stock_lmp_rate"))
    ev["rateChg"] = to_num(e.get("sp_stock_lmp_irds_rate"))
    raw = d.call("document.xml", rcept_no=item["rcept_no"])
    text = unzip_text(raw) if raw else ""
    rows = parse_trade_rows(text) if raw else []
    if raw and not rows and len(debug) < 3:
        debug.append((item["rcept_no"], text[:60000]))
    if not e:  # not in elestock yet: the same values from the report itself
        ev.update(parse_holder(text))
    ev.update(trade_fields(rows, ev["date"]))
    if raw is None:  # not published yet (DART 014) right after filing: collect() reads it again later
        ev["_noraw"] = True
    return ev


def trade_fields(rows, report_date):
    """Amounts of a trade event from its '세부변동내역' rows (build_trade, and run.reread_kr from debug/)."""
    ev = {}
    b = [r for r in rows if r["cat"] == "buy" and r["stock"]]
    s = [r for r in rows if r["cat"] == "sell" and r["stock"]]
    ev["buyQ"] = sum(r["qty"] for r in b)
    ev["buyAmt"] = sum(r["qty"] * r["price"] for r in b)
    ev["sellQ"] = sum(r["qty"] for r in s)
    ev["sellAmt"] = sum(r["qty"] * r["price"] for r in s)
    # per-row trade date and unit price, for the company price chart
    ev["px"] = [[r["date"] if len(r["date"]) == 8 else report_date, r["cat"][0], r["qty"], r["price"]]
                for r in b + s if r["qty"] and r["price"]]
    ev["other"] = sorted({r["reason"] for r in rows if r["cat"] == "other"})
    ev["parsed"] = bool(rows)
    return ev


def no_rate(e):
    """Major report stored with no holding, no change and no reason: majorstock did not list it when it was read."""
    return not e.get("rate") and not e.get("rateChg") and not e.get("reason")


def requeue_unparsed(state, events, flag="requeued", want=lambda e: e.get("parsed") is False, kind="trade", rt=0):
    """Once per `flag`: stored trade reports that were never read (document not ready, or an older parser;
    with no_holder: elestock did not list them yet; kind 'major' with no_rate: majorstock did not) -> retry list.
    `rt`: reads already done (RETRY: the next read is the last one)."""
    if state.get(flag):
        return 0
    state[flag] = 1
    cls = {v: k for k, v in LISTED.items()}
    retry = state.setdefault("retry", [])
    have = {r["rcept_no"] for r in retry}
    n = 0
    for e in events:
        if e.get("t") == kind and want(e) and e["id"] not in have:
            retry.append({"rcept_no": e["id"], "rcept_dt": e["date"].replace("-", ""), "corp_code": e.get("corp", ""),
                          "corp_name": e.get("co", ""), "stock_code": e.get("code", ""),
                          "corp_cls": cls.get(e.get("cls"), ""), "flr_nm": e.get("who", ""),
                          "_k": kind, "_seen": e.get("seen", ""), "_rt": rt})
            n += 1
    return n


def build_major(d, item, seen_at, doc=False):
    ev = base_event(item, "major", seen_at)
    r = d.majorstock(item["corp_code"]).get(item["rcept_no"], {})
    ev["who"] = r.get("repror") or ev["who"]
    ev["rate"] = to_num(r.get("stkrt"))
    ev["rateChg"] = to_num(r.get("stkrt_irds"))
    ev["reason"] = (r.get("report_resn") or "").strip()[:80]
    if not r and doc:  # last read, still no row (신일제약 20261224000137: only the same-day 정정 000451): the report itself
        raw = d.call("document.xml", rcept_no=item["rcept_no"])
        r = parse_major(unzip_text(raw)) if raw else {}
        ev.update(r)
    ev["new"] = ev["rate"] >= 5 and ("신규" in (r.get("report_tp") or "") + ev["reason"]
                                     or abs(ev["rate"] - ev["rateChg"]) < 0.01)
    if not r:  # read the day it was filed, majorstock lists it about a day later (12-09~): collect() reads it again
        ev["_norow"] = True
    return ev


def parse_major(text):
    """Holding after, change and reason of a 대량보유상황보고서 from its own document, by the form's summary cell codes
    (majorstock's stkrt / stkrt_irds / report_resn: SUM_TMT_RT / SUM_TMT_RT - SUM_BMT_RT / SUM_CHN_RWN)."""
    def cell(code):
        m = re.search(rf'<TE\b[^>]*\bACODE="{code}"[^>]*>(.*?)</TE>', text, re.S)
        return _clean(m.group(1)) if m else None
    after = cell("SUM_TMT_RT")
    if after is None:
        return {}
    rate = to_num(after)
    return {"rate": rate, "rateChg": round(rate - to_num(cell("SUM_BMT_RT")), 2), "reason": (cell("SUM_CHN_RWN") or "")[:80]}


def build_buyback(d, item, seen_at):
    ev = base_event(item, "buyback", seen_at)
    data = d.call("tsstkAqDecsn.json", corp_code=item["corp_code"],
                  bgn_de=item["rcept_dt"], end_de=item["rcept_dt"]) or {}
    r = next((x for x in data.get("list", []) if x.get("rcept_no") == item["rcept_no"]), {})
    ev["amt"] = to_num(r.get("aqpln_prc_ostk")) + to_num(r.get("aqpln_prc_estk"))
    ev["from"] = r.get("aqexpd_bgd", "")
    ev["to"] = r.get("aqexpd_edd", "")
    ev["how"] = (r.get("aq_mth") or "").strip()[:40]
    if not r:  # the API has no row for this number (매커스 20261105000118: only 20261105000183): read the report itself
        raw = d.call("document.xml", rcept_no=item["rcept_no"])
        ev.update(parse_buyback(unzip_text(raw)) if raw else {})
    return ev


def parse_buyback(text):
    """Amount, period and method of a 자기주식 취득 결정 from its own document, by the form's cell codes."""
    def cell(code):
        m = re.search(rf'<T[EU]\b[^>]*\b(?:ACODE|AUNIT)="{code}"[^>]*>(.*?)</T[EU]>', text, re.S)
        return _clean(m.group(1)) if m else None
    o, e = cell("ACQ_OSTK_PRC"), cell("ACQ_ESTK_PRC")
    if o is None and e is None:
        return {}
    return {"amt": to_num(o) + to_num(e), "from": cell("ACQ_BGN") or "", "to": cell("ACQ_END") or "",
            "how": (cell("ACQ_MTH") or "")[:40]}


def collect(state, store_event, budget_s, log):
    """Pull new filings into the store. `state` is mutated (seen/pending/backfill)."""
    key = os.environ.get("DART_API_KEY")
    if not key:
        log("KR: DART_API_KEY 없음, 건너뜀")
        return []
    d = Dart(key)
    t0 = time.time()
    today = now_kst().date()
    seen = state.setdefault("seen", {})
    pending = state.setdefault("pending", [])
    in_pending = {p["rcept_no"] for p in pending}
    todo = state.get("retry", [])  # from earlier runs; read once more each run
    retry = state["retry"] = []  # added this run
    debug = []
    now = now_kst()
    seen_at = now.strftime("%Y-%m-%dT%H:%M")

    def ymd(x):
        return x.strftime("%Y%m%d")

    try:
        backfill = not state.get("backfilled")
        # days since the last complete listing: after a stop longer than the usual 2-day look-back, list the whole gap
        try:
            gap = (today - dt.date.fromisoformat(state["scanned"])).days
        except (KeyError, ValueError):
            gap = DEPTH
        behind = not backfill and gap > 1
        reread_b = not state.get("requeued_buyback")  # until 12-25 자기주식취득결정 was marked seen without being stored
        for ty, days, pages, deep in (("D", 30, 120, 200), ("B", 30, 40, 60), ("I", 3, 60, 300)):
            bgn = today - dt.timedelta(days=days if backfill else min(gap + 1, DEPTH) if behind else 2)
            skip = in_pending if ty == "B" and reread_b else set(seen) | in_pending
            rows = scan(d, ty, ymd(bgn), ymd(today), skip, pages if backfill else deep if behind else 8,
                        stop_on_seen=not behind)
            for r in rows:
                k = kind_of(r)
                if k and r["rcept_no"] not in in_pending:
                    r["_k"] = k
                    pending.append(r)
                    in_pending.add(r["rcept_no"])
                elif not k:
                    seen[r["rcept_no"]] = r.get("rcept_dt", "")
        state["backfilled"] = True
        state["requeued_buyback"] = 1
        state["scanned"] = today.isoformat()
        if behind:
            log(f"KR: 마지막 훑기 뒤 {gap}일치 목록을 다시 받음, 대기 {len(pending)}건")

        # reach further back once (older segment only), so '1달' can be compared with the month before
        if state.get("deep", 0) < DEPTH:
            end = ymd(today - dt.timedelta(days=28))
            for ty, pages in (("D", 200), ("B", 60)):
                for r in scan(d, ty, ymd(today - dt.timedelta(days=DEPTH)), end, set(seen) | in_pending, pages,
                              stop_on_seen=False):
                    k = kind_of(r)
                    if k and r["rcept_no"] not in in_pending:
                        r["_k"] = k
                        pending.append(r)
                        in_pending.add(r["rcept_no"])
                    elif not k:
                        seen[r["rcept_no"]] = r.get("rcept_dt", "")
            state["deep"] = DEPTH
            log(f"KR: {DEPTH}일 전까지 목록을 더 받음, 대기 {len(pending)}건")

        pending.sort(key=lambda r: r["rcept_no"], reverse=True)
        done = 0
        while pending and time.time() - t0 < budget_s:
            item = pending.pop(0)
            k = item["_k"]
            try:
                if k == "trade":
                    ev = build_trade(d, item, seen_at, debug)
                elif k == "major":
                    ev = build_major(d, item, seen_at)
                elif k == "buyback":
                    ev = build_buyback(d, item, seen_at)
                else:
                    ev = base_event(item, "control", seen_at)
            except RateLimited:
                pending.insert(0, item)
                raise
            except Exception as e:  # one bad filing must not stop the run
                item["_tries"] = item.get("_tries", 0) + 1
                log(f"KR: {item['rcept_no']} 실패 ({item['_tries']}회): {e}")
                if item["_tries"] < 3:
                    pending.append(item)
                else:
                    seen[item["rcept_no"]] = item["rcept_dt"]
                continue
            if ev.pop("_noraw", False) | ev.pop("_norow", False):
                retry.append(dict(item, _seen=seen_at))
            store_event(ev)
            seen[item["rcept_no"]] = item["rcept_dt"]
            done += 1
        log(f"KR: 처리 {done}건, 남은 대기 {len(pending)}건, API {d.calls}회")

        tried = fixed = 0
        while todo and time.time() - t0 < budget_s:
            item = todo.pop(0)
            if item.get("_rt", 0) >= RETRY and _hours(item.get("_at"), now) < 1:  # slow reads: once an hour
                retry.append(item)
                continue
            try:
                at = item.get("_seen") or seen_at
                last = item.get("_rt", 0) + 1 >= RETRY and _hours(item.get("_seen"), now) >= LATE_H
                ev = build_major(d, item, at, last) if item.get("_k") == "major" else build_trade(d, item, at, debug)
            except RateLimited:
                todo.insert(0, item)
                raise
            except Exception as e:
                ev = None
                log(f"KR: {item['rcept_no']} 실패 (다시 읽기): {e}")
            tried += 1
            item["_rt"] = item.get("_rt", 0) + 1
            item["_at"] = seen_at
            if ev is not None and not (ev.pop("_noraw", False) | ev.pop("_norow", False)):  # still none: keep the stored one
                store_event(ev)
                fixed += 1
                continue
            if item["_rt"] < RETRY or _hours(item.get("_seen"), now) < LATE_H:
                retry.append(item)
        if tried:
            log(f"KR: 원문 다시 읽기 {tried}건 중 {fixed}건 읽음, 다음 실행에 {len(todo) + len(retry)}건")
    except RateLimited:
        log(f"KR: DART 호출 한도 도달, 다음 실행에 이어서 (API {d.calls}회)")
    finally:
        state["retry"] = todo + retry
    return debug
