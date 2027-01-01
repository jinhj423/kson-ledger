"""One collection run: KR (DART) + US (SEC) -> data/state, then rebuild data/site.

Layout under DATA_DIR
  state/kr.json, state/us.json   seen / pending queues
  events/kr/YYYY-MM-DD.json      events by report (filing) date
  events/us/YYYY-MM-DD.json
  site/                          what the website reads
  debug/                         raw samples the KR parser could not read
"""
import datetime as dt
import glob
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(__file__))

import build  # noqa: E402
import dart  # noqa: E402
import sec  # noqa: E402
from common import get, load_json, now_kst, save_json  # noqa: E402

DATA = os.environ.get("DATA_DIR", "data")
KEEP_DAYS = {"kr": 130, "us": 95}


LOG = []


def log(msg):
    line = f"[{now_kst():%m-%d %H:%M:%S}] {msg}"
    LOG.append(line)
    print(line, flush=True)


class Store:
    """Events grouped in one JSON file per day, keyed by event id."""

    def __init__(self, mk):
        self.mk = mk
        self.dir = os.path.join(DATA, "events", mk)
        self.days = {}

    def _day(self, d):
        if d not in self.days:
            self.days[d] = {e["id"]: e for e in load_json(os.path.join(self.dir, f"{d}.json"), [])}
        return self.days[d]

    def add(self, ev):
        self._day(ev["date"])[ev["id"]] = ev

    def flush(self):
        for d, evs in self.days.items():
            save_json(os.path.join(self.dir, f"{d}.json"), sorted(evs.values(), key=lambda e: e["id"]))

    def prune_and_load(self):
        cutoff = (dt.date.today() - dt.timedelta(days=KEEP_DAYS[self.mk])).isoformat()
        out = []
        for path in sorted(glob.glob(os.path.join(self.dir, "*.json"))):
            day = os.path.basename(path)[:-5]
            if day < cutoff:
                os.remove(path)
                continue
            out += load_json(path, [])
        return out


def resample(data, listing, fetch, log, limit=10, buyback=None, api=None, major=None, api_major=None):
    """Save the raw DART document of each filing number in `listing` (collect/resample.txt) to
    debug/kr_<no>.xml once, so a parser problem can be fixed from the real text. A stored buyback
    ({no: corp_code}) goes to debug/kb_<no>.xml instead (not a trade report, ④ stays), with `api(no, corp)`'s
    자사주 API answer in debug/kb_<no>.json (amount 0: that API had no row for the number). A stored major
    report goes to debug/km_<no>.xml the same way, with `api_major(no, corp)`'s majorstock answer in km_<no>.json.
    DART answering 013 (no such number) leaves <pre>_<no>.none with its answer, and the number is not asked again."""
    if not os.path.exists(listing):
        return
    with open(listing, encoding="utf-8") as f:
        nos = re.findall(r"^\s*(\d{14})\b", f.read(), re.M)[:limit]
    buyback, major = buyback or {}, major or {}
    for no in nos:
        pre, call, corp, what = (("kb", api, buyback.get(no), "자사주") if no in buyback else
                                 ("km", api_major, major.get(no), "대량보유") if no in major else ("kr", None, "", ""))
        out = os.path.join(data, "debug", f"{pre}_{no}.xml")
        js = out[:-4] + ".json"
        if call and not os.path.exists(js):
            try:
                body = call(no, corp)
            except Exception as e:
                log(f"KR: {what} API 다시 받기 {no} 실패, 다음 실행에: {type(e).__name__}")
                break
            os.makedirs(os.path.dirname(js), exist_ok=True)
            with open(js, "w", encoding="utf-8") as f:
                f.write((body or b"").decode("utf-8", "replace")[:300000])
            log(f"KR: {what} API 답 받음 {no}")
        none = out[:-4] + ".none"  # DART answered 013 (no such number, 벡트로보틱스 20261217000422): ask no more
        if os.path.exists(out) or os.path.exists(none):
            continue
        try:
            raw = fetch(no)
        except Exception as e:  # DART busy or unreachable: try the rest next run
            log(f"KR: 원문 다시 받기 {no} 실패, 다음 실행에: {type(e).__name__}")
            break
        if raw and raw[:2] == b"PK":
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "w", encoding="utf-8") as f:
                f.write(dart.unzip_text(raw)[:300000])
            log(f"KR: 원문 다시 받음 {no}")
        else:
            why = " ".join(re.sub(r"<[^>]+>", " ", (raw or b"").decode("utf-8", "replace")).split())[:100]
            log(f"KR: 원문 다시 받기 {no} 없음: {why or '응답 없음'}")
            if why.startswith("013 "):
                os.makedirs(os.path.dirname(none), exist_ok=True)
                with open(none, "w", encoding="utf-8") as f:
                    f.write(why)


def resample_us(data, listing, fetch, log, limit=10):
    """SEC side of resample(): lines '<accession> <filer CIK>' -> debug/us_<accession>.txt (Form 4 full text)."""
    if not os.path.exists(listing):
        return
    with open(listing, encoding="utf-8") as f:
        items = re.findall(r"^[ \t]*(\d{10}-\d{2}-\d{6})[ \t]+(\d+)\b", f.read(), re.M)[:limit]
    for acc, cik in items:
        out = os.path.join(data, "debug", f"us_{acc}.txt")
        if os.path.exists(out):
            continue
        try:
            raw = fetch(cik, acc)
        except Exception as e:  # EDGAR busy: try the rest next run
            log(f"US: 원문 다시 받기 {acc} 실패, 다음 실행에: {type(e).__name__}")
            break
        if not raw:
            log(f"US: 원문 다시 받기 {acc} 없음 (CIK {cik})")
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            f.write(raw.decode("utf-8", "replace")[:300000])
        log(f"US: 원문 다시 받음 {acc}")


def reread_us(data, store, log):
    """Apply the current Form 4 parser to stored US trades whose original is in debug/us_<acc>.txt
    (saved by resample_us), so a parser fix reaches reports read before it. Returns how many changed."""
    raws = {os.path.basename(p)[3:-4]: p for p in glob.glob(os.path.join(data, "debug", "us_*.txt"))}
    n = 0
    for ev in store.prune_and_load() if raws else []:
        if ev.get("t") != "trade" or ev["id"] not in raws:
            continue
        try:
            with open(raws[ev["id"]], encoding="utf-8") as f:
                info = sec.parse_form4(f.read())
        except Exception:  # cut short or not a Form 4: leave the stored event as it is
            continue
        if not info or not info.pop("trade"):
            continue
        info.pop("codes", None)
        new = dict(ev, **info)
        if new != ev:
            store.add(new)
            n += 1
            log(f"US: 원문으로 다시 읽음 {ev['id']}")
    return n


def reread_kr(data, store, log):
    """KR side of reread_us(): stored trades whose original is in debug/kr_<no>.xml get their amounts from
    the current '세부변동내역' parser (who, role, rate ... kept). Originals with no rows are left alone."""
    raws = {os.path.basename(p)[3:-4]: p for p in glob.glob(os.path.join(data, "debug", "kr_*.xml"))}
    n = 0
    for ev in store.prune_and_load() if raws else []:
        if ev.get("t") != "trade" or ev["id"] not in raws:
            continue
        try:
            with open(raws[ev["id"]], encoding="utf-8") as f:
                rows = dart.parse_trade_rows(f.read())
        except Exception:  # unreadable sample: leave the stored event as it is
            continue
        if not rows:
            continue
        new = dict(ev, **dart.trade_fields(rows, ev["date"]))
        if new != ev:
            store.add(new)
            n += 1
            log(f"KR: 원문으로 다시 읽음 {ev['id']}")
    return n


def reread_kb(data, store, log):
    """Stored buybacks with amount 0 whose document is in debug/kb_<no>.xml: amount, period, method from it."""
    raws = {os.path.basename(p)[3:-4]: p for p in glob.glob(os.path.join(data, "debug", "kb_*.xml"))}
    n = 0
    for ev in store.prune_and_load() if raws else []:
        if ev.get("t") != "buyback" or ev.get("amt") or ev["id"] not in raws:
            continue
        with open(raws[ev["id"]], encoding="utf-8", errors="replace") as f:
            got = dart.parse_buyback(f.read())
        if got.get("amt"):
            store.add(dict(ev, **got))
            n += 1
            log(f"KR: 자사주 결정 원문으로 다시 읽음 {ev['id']}")
    return n


def drop_exchange_buybacks(store, log):
    """Stored buybacks from the exchange list (rcept_no ..80.., not a 주요사항보고서 ..00..): a holding company's notice of
    a subsidiary's buyback, shown as its own with no amount (SK스퀘어 20261028800051); dart.kind_of no longer takes them."""
    n = 0
    for ev in store.prune_and_load():
        if ev.get("t") == "buyback" and ev["id"][8:10] != "00":
            store._day(ev["date"]).pop(ev["id"], None)
            n += 1
    if n:
        log(f"KR: 거래소 목록의 자기주식취득결정(자회사 공시) {n}건 뺌")
    return n


def prune_debug(data, listing, keep=200):
    """Keep the `keep` newest-named originals per market, never one still listed in `listing`
    (collect/resample.txt), which would otherwise be fetched again on every run."""
    listed = set()
    if os.path.exists(listing):
        with open(listing, encoding="utf-8") as f:
            listed = set(re.findall(r"^[ \t]*(\d{14}|\d{10}-\d{2}-\d{6})\b", f.read(), re.M))
    for pattern in ("kr_*.xml", "us_*.txt"):
        files = sorted(glob.glob(os.path.join(data, "debug", pattern)))
        spare = [p for p in files if os.path.basename(p)[3:].rsplit(".", 1)[0] not in listed]
        for old in spare[:max(0, len(files) - keep)]:
            os.remove(old)


def prune_seen(state, keep_days):
    cutoff = (dt.date.today() - dt.timedelta(days=keep_days + 10)).strftime("%Y%m%d")
    seen = state.get("seen", {})
    state["seen"] = {k: v for k, v in seen.items() if (v or "").replace("-", "") >= cutoff}


def requeue_kr(state, store, log):
    """Once each: stored KR trades never read, those stored with no role/holding, and majors with no rate -> dart's
    retry list."""
    if not state.get("requeued"):
        n = dart.requeue_unparsed(state, store.prune_and_load())
        log(f"KR: 저장된 못 읽은 보고 {n}건을 원문 다시 읽기 목록에 넣음")
    if not state.get("requeued_holder"):
        n = dart.requeue_unparsed(state, store.prune_and_load(), "requeued_holder", dart.no_holder)
        log(f"KR: 직위·지분율 없이 저장된 보고 {n}건을 다시 읽기 목록에 넣음")
    if not state.get("requeued_late"):  # left the list after RETRY reads, before hourly reads (12-15 evening)
        n = dart.requeue_unparsed(state, store.prune_and_load(), "requeued_late")
        log(f"KR: 원문이 늦어 못 읽은 보고 {n}건을 다시 읽기 목록에 넣음")
    if not state.get("requeued_major"):  # read the day they were filed, before majorstock listed them (12-09~)
        n = dart.requeue_unparsed(state, store.prune_and_load(), "requeued_major", dart.no_rate, "major")
        if n:
            log(f"KR: 보유비율 없이 저장된 대량보유 보고 {n}건을 다시 읽기 목록에 넣음")
    if not state.get("requeued_major_doc"):  # majorstock never listed them after RETRY reads (62 on 12-30): last read
        n = dart.requeue_unparsed(state, store.prune_and_load(), "requeued_major_doc", dart.no_rate, "major", dart.RETRY)
        if n:
            log(f"KR: majorstock에 끝내 없는 대량보유 보고 {n}건을 원문으로 읽게 다시 읽기 목록에 넣음")


def main():
    budget = float(os.environ.get("MAX_SECONDS", "780"))
    t0 = time.time()
    os.makedirs(DATA, exist_ok=True)

    kr_state = load_json(os.path.join(DATA, "state", "kr.json"), {})
    kr = Store("kr")
    if os.environ.get("DART_API_KEY"):
        requeue_kr(kr_state, kr, log)
    try:
        debug = dart.collect(kr_state, kr.add, budget * 0.5, log)
    except Exception as e:  # keep what we have and still publish
        log(f"KR: 중단 {type(e).__name__}: {e}")
        debug = []
    kr.flush()
    prune_seen(kr_state, KEEP_DAYS["kr"])
    save_json(os.path.join(DATA, "state", "kr.json"), kr_state)
    for rc, text in debug:
        os.makedirs(os.path.join(DATA, "debug"), exist_ok=True)
        with open(os.path.join(DATA, "debug", f"kr_{rc}.xml"), "w", encoding="utf-8") as f:
            f.write(text)
    key = os.environ.get("DART_API_KEY")
    if key:
        since = lambda no: (dt.datetime.strptime(no[:8], "%Y%m%d") - dt.timedelta(days=30)).strftime("%Y%m%d")  # noqa: E731
        stored = kr.prune_and_load()
        resample(DATA, os.path.join(os.path.dirname(__file__), "resample.txt"),
                 lambda no: get(dart.API + "document.xml?" + urllib.parse.urlencode(
                     {"crtfc_key": key, "rcept_no": no}), timeout=30, tries=1), log,
                 buyback={e["id"]: e.get("corp", "") for e in stored if e.get("t") == "buyback"},
                 api=lambda no, corp: get(dart.API + "tsstkAqDecsn.json?" + urllib.parse.urlencode(
                     {"crtfc_key": key, "corp_code": corp, "bgn_de": since(no),
                      "end_de": now_kst().strftime("%Y%m%d")}), timeout=30, tries=1),
                 major={e["id"]: e.get("corp", "") for e in stored if e.get("t") == "major"},
                 api_major=lambda no, corp: get(dart.API + "majorstock.json?" + urllib.parse.urlencode(
                     {"crtfc_key": key, "corp_code": corp}), timeout=30, tries=1))
    if reread_kr(DATA, kr, log) + reread_kb(DATA, kr, log) + drop_exchange_buybacks(kr, log):
        kr.flush()

    us_state = load_json(os.path.join(DATA, "state", "us.json"), {})
    us = Store("us")
    try:
        sec.collect(us_state, us.add, max(60.0, budget - (time.time() - t0) - 60), log)
    except Exception as e:
        log(f"US: 중단 {type(e).__name__}: {e}")
    us.flush()
    ua = os.environ.get("SEC_USER_AGENT")
    if ua:
        s = sec.Sec(ua)
        resample_us(DATA, os.path.join(os.path.dirname(__file__), "resample.txt"),
                    lambda cik, acc: s.get(f"{sec.BASE}/Archives/edgar/data/{cik}/{acc}.txt"), log)
    if reread_us(DATA, us, log):
        us.flush()
    prune_debug(DATA, os.path.join(os.path.dirname(__file__), "resample.txt"))
    prune_seen(us_state, KEEP_DAYS["us"])
    cutoff = (dt.date.today() - dt.timedelta(days=KEEP_DAYS["us"])).isoformat()
    us_state["issuers"] = {k: v for k, v in us_state.get("issuers", {}).items() if v[1] >= cutoff}
    save_json(os.path.join(DATA, "state", "us.json"), us_state)

    # still backfilling? ask the workflow to run again right away
    more = os.path.join(DATA, ".more")
    if len(kr_state.get("pending", [])) > 100 or len(us_state.get("pending", [])) > 400:
        open(more, "w").close()
    elif os.path.exists(more):
        os.remove(more)

    # filings are worked newest-first, so days after the newest still-waiting filing are complete
    kr_wait = [f"{p['rcept_dt'][:4]}-{p['rcept_dt'][4:6]}-{p['rcept_dt'][6:8]}" for p in kr_state.get("pending", [])]
    us_wait = [p["date"] for p in us_state.get("pending", [])]
    complete = {"kr": max(kr_wait, default=""), "us": max(us_wait, default="")}

    site = os.path.join(DATA, "site")
    for mk, store in (("kr", kr), ("us", us)):
        events = store.prune_and_load()
        build.build_market(mk, events, site, now_kst().isoformat(timespec="minutes"),
                           us_state.get("issuers") if mk == "us" else None, complete[mk])
        log(f"{mk}: 화면 자료 {len(events)}건으로 만듦")
    save_json(os.path.join(site, "meta.json"), {"built": now_kst().isoformat(timespec="minutes")})
    log(f"끝 ({time.time() - t0:.0f}초)")
    path = os.path.join(DATA, "runs.log")
    old = open(path, encoding="utf-8").read().splitlines() if os.path.exists(path) else []
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join((old + LOG)[-400:]) + "\n")


if __name__ == "__main__":
    main()
