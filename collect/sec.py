"""US: SEC EDGAR Form 4 -> open-market trade events (codes P = purchase, S = sale).

Sources
  daily index  https://www.sec.gov/Archives/edgar/daily-index/YYYY/QTRn/form.YYYYMMDD.idx  (past days)
  current feed browse-edgar?action=getcurrent&type=4&output=atom                              (today)
Each filing is read once from its full-text .txt (the Form 4 XML is inside).
"""
import datetime as dt
import os
import re
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET

from common import get

BASE = "https://www.sec.gov"
ACC = re.compile(r"(\d{10}-\d{2}-\d{6})")
ATOM = {"a": "http://www.w3.org/2005/Atom"}
TRIES = 12  # runs that try one filing before giving it up
ET_TZ = dt.timezone(dt.timedelta(hours=-5))


class Sec:
    def __init__(self, ua):
        self.h = {"User-Agent": ua, "Accept-Encoding": "identity"}
        self.calls = 0
        self.forbidden = 0
        self._last = 0.0
        self._lock = threading.Lock()

    def get(self, url):
        with self._lock:  # stay under SEC's 10 requests/second across threads
            wait = 0.14 - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            self.calls += 1
        try:
            return get(url, headers=self.h, timeout=15, tries=1)
        except urllib.error.HTTPError as e:
            if e.code == 403:  # EDGAR answers 403 for missing files (and for blocked clients)
                self.forbidden += 1
                return None
            raise


def daily_index(sec, day):
    q = (day.month - 1) // 3 + 1
    raw = sec.get(f"{BASE}/Archives/edgar/daily-index/{day.year}/QTR{q}/form.{day:%Y%m%d}.idx")
    if raw is None:
        return None  # weekend / holiday / not yet published
    out = []
    for line in raw.decode("latin-1").splitlines():
        if not line.startswith("4 "):
            continue
        m = re.search(r"(edgar/data/(\d+)/(\d{10}-\d{2}-\d{6})\.txt)\s*$", line)
        if m:
            out.append({"acc": m.group(3), "cik": m.group(2), "date": day.isoformat()})
    return out


def current_feed(sec, pages):
    out, seen = [], set()
    for p in range(pages):
        raw = sec.get(f"{BASE}/cgi-bin/browse-edgar?action=getcurrent&type=4&company=&dateb=&owner=include"
                      f"&start={p * 100}&count=100&output=atom")
        if not raw:
            break
        root = ET.fromstring(raw)
        entries = root.findall("a:entry", ATOM)
        for e in entries:
            title = e.findtext("a:title", "", ATOM)
            if not title.startswith("4 "):
                continue
            link = e.find("a:link", ATOM)
            href = link.get("href", "") if link is not None else ""
            m, c = ACC.search(href), re.search(r"/data/(\d+)/", href)
            if not (m and c) or m.group(1) in seen:
                continue
            seen.add(m.group(1))
            up = e.findtext("a:updated", "", ATOM)
            out.append({"acc": m.group(1), "cik": c.group(1), "date": up[:10]})
        if len(entries) < 100:
            break
    return out


def _f(x):
    try:
        return float(x or 0)
    except ValueError:
        return 0.0


# "at a price of $2.93 per share" (debug/us_0001193125-26-392060.txt ZDGE); ranges and exercise prices do not match
# "at a sale price of $26.30 per share of Class A common stock" (MWH)
# "Represents the sale price of $26.30 per share" (MWH), "The price was $1.118068." (CANG)
# "aggregate purchase price of $1,212,440" is a total; "at $10.00 per unit for an aggregate ..." is the price (FBLL)
FN_PX = re.compile(r"(?:\b(?:(?:at an?|represents the) (?:weighted[- ]average |average )?(?:sale )?"
                   r"|(?<!aggregate )(?<!total )purchase |for a unit )price of"
                   r"|(?<!valued )\bat(?= \$[\d,.]+ per unit\b)"
                   r"|\bthe price was"
                   # "The actual price for this transaction was $0.001, which represents the weighted average sale price" (KPTIQ)
                   r"|\bthe actual price for this transaction was"
                   # "combined public offering price for each share of common stock and accompanying ... Warrant is $2.90" (PYXS)
                   r"|\boffering price for each share [^$.]{0,120}? is"
                   # "aggregate cash consideration of $81,176, or $0.70 per share" (PARA)
                   r"|\bconsideration of \$\s?\d[\d,]*(?:\.\d+)?,? or(?= \$[\d,.]+ per share)"
                   # "The weighted average purchase price is $9.43 per share." (ADIG)
                   r"|\b(?:weighted[- ]average|average) (?:purchase |sale )?price (?:per share )?is"
                   # "Each private placement unit was purchased for $10.00 per unit" (BHAI)
                   r"|\b(?:unit|share) was purchased for(?= \$[\d,.]+ per (?:unit|share)))"
                   r" \$\s?(\d[\d,]*(?:\.\d+)?)(?!\d|,\d|\.\d| to \$)", re.I)
# "Purchased 98 shares at $55.6681 per share, 55 shares at $55.7542 per share and 97 shares at ..." (FDBC)
FN_LOT = re.compile(r"\b(\d[\d,]*) shares at \$\s?(\d[\d,]*(?:\.\d+)?) per share", re.I)


def _note_price(cell, notes, shares):
    """Price cell left empty or 0 with a footnote: use the one price the note states, or the weighted
    average of lots ('N shares at $X per share') that add up to the row's shares, else 0."""
    texts = [notes.get(fn.get("id"), "") for fn in cell.findall("footnoteId")]
    found = {_f(m.replace(",", "")) for t in texts for m in FN_PX.findall(t)}
    if len(found) == 1:
        return found.pop()
    lots = [(_f(q.replace(",", "")), _f(p.replace(",", ""))) for t in texts for q, p in FN_LOT.findall(t)]
    if not found and shares and abs(sum(q for q, _ in lots) - shares) < 0.5:
        return sum(q * p for q, p in lots) / shares
    return 0.0


def _yes(x):
    return (x or "").strip().lower() in ("1", "true")


def parse_form4(txt):
    m = re.search(r"<XML>\s*(.*?)\s*</XML>", txt, re.S)
    if not m:
        return None
    root = ET.fromstring(m.group(1).strip().encode("utf-8"))
    if root.tag != "ownershipDocument":
        return None
    iss = root.find("issuer")
    owners = root.findall("reportingOwner")
    if iss is None or not owners:
        return None
    def _role(o):
        rel = o.find("reportingOwnerRelationship")
        title = (rel.findtext("officerTitle") or "").strip() if rel is not None else ""
        if rel is not None and _yes(rel.findtext("isOfficer")) and title:
            return title
        if rel is not None and _yes(rel.findtext("isDirector")):
            return "이사"
        if rel is not None and _yes(rel.findtext("isTenPercentOwner")):
            return "10% 주주"
        return title
    # joint filing: the first owner with a role (officer/director/10%) stands for the report, else the first owner
    o = next((x for x in owners if _role(x)), owners[0])
    role = _role(o)
    who = (o.findtext("reportingOwnerId/rptOwnerName") or "").strip()
    if len(owners) > 1:
        who += f" 외 {len(owners) - 1}명"
    buyQ = buyAmt = sellQ = sellAmt = 0.0
    tdates = []
    pxs = []
    codes = set()
    notes = {fn.get("id"): " ".join("".join(fn.itertext()).split()) for fn in root.findall("footnotes/footnote")}
    for t in root.findall("nonDerivativeTable/nonDerivativeTransaction") + root.findall("derivativeTable/derivativeTransaction"):
        code = (t.findtext("transactionCoding/transactionCode") or "").strip()
        codes.add(code)
        if t.tag == "derivativeTransaction":
            continue
        sh = _f(t.findtext("transactionAmounts/transactionShares/value"))
        px = _f(t.findtext("transactionAmounts/transactionPricePerShare/value"))
        cell = t.find("transactionAmounts/transactionPricePerShare")
        if not px and cell is not None and code in ("P", "S"):
            px = _note_price(cell, notes, sh)
        if code == "P":
            buyQ += sh
            buyAmt += sh * px
        elif code == "S":
            sellQ += sh
            sellAmt += sh * px
        else:
            continue
        d = (t.findtext("transactionDate/value") or "")[:10]
        if d:
            tdates.append(d)
            if sh and px:
                pxs.append([d, "b" if code == "P" else "s", sh, px])
    tk = (iss.findtext("issuerTradingSymbol") or "").strip().upper()
    if tk in ("", "NONE", "N/A"):
        tk = ""
    return {
        "tk": tk, "co": (iss.findtext("issuerName") or "").strip(),
        "cik": (iss.findtext("issuerCik") or "").strip().lstrip("0"),
        "who": who, "role": role,
        "buyQ": buyQ, "buyAmt": buyAmt, "sellQ": sellQ, "sellAmt": sellAmt,
        "tdate": min(tdates) if tdates else "", "px": pxs,
        "trade": bool(buyQ or sellQ), "codes": sorted(c for c in codes if c),
    }


def collect(state, store_event, budget_s, log):
    ua = os.environ.get("SEC_USER_AGENT")
    if not ua:
        log("US: SEC_USER_AGENT 없음, 건너뜀")
        return
    sec = Sec(ua)
    t0 = time.time()
    seen = state.setdefault("seen", {})
    pending = state.setdefault("pending", [])
    issuers = state.setdefault("issuers", {})
    queued = {p["acc"] for p in pending}
    done_days = set(state.setdefault("days", []))
    today_et = dt.datetime.now(ET_TZ).date()

    def add(items):
        for it in items:
            if it["acc"] not in seen and it["acc"] not in queued:
                pending.append(it)
                queued.add(it["acc"])

    try:
        add(current_feed(sec, 6))
    except Exception as e:  # EDGAR hiccup: the daily index covers it later
        log(f"US: 오늘 목록 실패: {type(e).__name__}: {e}")
    for back in range(1, 63):
        day = today_et - dt.timedelta(days=back)
        if day.weekday() >= 5 or day.isoformat() in done_days:
            continue
        try:
            items = daily_index(sec, day)
        except Exception as e:
            log(f"US: {day} 목록 실패: {type(e).__name__}: {e}")
            break
        if items is not None:
            add(items)
            done_days.add(day.isoformat())
        if time.time() - t0 > budget_s / 4:
            break
    state["days"] = sorted(done_days)[-70:]

    pending.sort(key=lambda p: (p["date"], p["acc"]), reverse=True)

    def fetch(it):
        try:
            raw = sec.get(f"{BASE}/Archives/edgar/data/{it['cik']}/{it['acc']}.txt")
            if raw is None:  # 403: EDGAR may be blocking us, not only missing the file
                raise PermissionError(it["acc"])
            return it, parse_form4(raw.decode("utf-8", "replace")), None
        except Exception as e:
            return it, None, e

    n = kept = failed = 0
    bad_batches = 0
    later = []  # failed in this run
    with ThreadPoolExecutor(4) as pool:
        while pending and time.time() - t0 < budget_s and bad_batches < 3:
            batch = [pending.pop(0) for _ in range(min(40, len(pending)))]
            errs = 0
            for it, info, err in pool.map(fetch, batch):
                if err is not None:  # timeout / 503: try again in a later run
                    errs += 1
                    it["_tries"] = it.get("_tries", 0) + 1
                    if it["_tries"] < TRIES:
                        later.append(it)
                    else:
                        seen[it["acc"]] = it["date"]
                    continue
                seen[it["acc"]] = it["date"]
                n += 1
                if not info:
                    continue
                # every issuer that filed a Form 4 becomes searchable, trades or not
                key = re.sub(r"[^A-Za-z0-9.\-]", "-", info["tk"] or f"cik{info['cik']}")
                last = issuers.get(key, ["", ""])[1]
                issuers[key] = [info["co"], max(last, it["date"])]
                if not info.pop("trade"):
                    continue
                info.pop("codes", None)
                cik_dir = it["acc"].replace("-", "")
                info.update({
                    "id": it["acc"], "mk": "us", "t": "trade", "date": it["date"],
                    "url": f"{BASE}/Archives/edgar/data/{it['cik']}/{cik_dir}/{it['acc']}-index.htm",
                })
                store_event(info)
                kept += 1
            failed += errs
            # EDGAR busy (most of a batch failing): back off, and stop after three such batches
            if errs > len(batch) // 2:
                bad_batches += 1
                time.sleep(10)
            else:
                bad_batches = 0
    pending += later
    pending.sort(key=lambda p: (p["date"], p["acc"]), reverse=True)
    log(f"US: 읽음 {n}건, 장내거래 {kept}건, 실패 {failed}건(다음에 다시), 남은 대기 {len(pending)}건, "
        f"요청 {sec.calls}회, 403 {sec.forbidden}회{', EDGAR 응답 지연으로 일찍 멈춤' if bad_batches >= 3 else ''}")
