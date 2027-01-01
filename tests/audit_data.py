"""Score the collected data for parsing problems. Run: python tests/audit_data.py <data dir>

  ① 한국 trade parsed=false        ② 수량은 있는데 단가 0 (px 없는 옛 기록, 원문도 단가가 빈 것은 따로 셈)
  ③ '단가 확인 필요' 플래그 (원문 단가 칸도 그 값인 것은 따로 셈, 각주에서 읽은 단가는 원문 확인 아님)   ④ debug/ 견본 중 지금 파서로도 못 읽는 것
  ⑤ runs.log 최근 24시간 실패·남은 대기   ⑥ 미국 단가 이상치인데 플래그 없는 것 (원문 값 그대로인 것은 따로 셈)
  ⑦ 직위 없음: 한국은 직위·지분율 모두 없음, 미국은 보고자가 여럿인데 직위 없음 (첫 보고자만 읽음, 원문에 아무도 직위 표시가
    없는 것은 따로 셈) · 보고자 1명은 참고
  ⑧ 한국 대량보유 보고 중 보유비율·변동·사유 모두 없음 (majorstock이 그 번호를 싣지 않음, DART가 원문도 013으로 답한 것은 따로 셈)
"""
import datetime as dt
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "collect"))
from build import _issuer, price_flag  # noqa: E402
from dart import no_holder, no_rate, parse_trade_rows  # noqa: E402
from sec import parse_form4  # noqa: E402

MAX_IDS = 20


def _load(data, mk):
    out = []
    for p in sorted(glob.glob(os.path.join(data, "events", mk, "*.json"))):
        with open(p, encoding="utf-8") as f:
            out += json.load(f)
    return out


def _res(ids):
    ids = sorted(ids)
    return len(ids), ids[:MAX_IDS]


def _no_price(e):
    """Buy or sell shares not covered by priced rows (px only keeps rows with qty and price)."""
    for side, q in (("b", e.get("buyQ") or 0), ("s", e.get("sellQ") or 0)):
        if q and sum(x[2] for x in e["px"] if x[1] == side) < q - 0.5:
            return True
    return False


def _raw(data, mk, eid):
    """The saved original (debug/kr_<id>.xml, debug/us_<id>.txt) read by today's parser, as buyQ/sellQ/px; None if absent."""
    p = os.path.join(data, "debug", f"{mk}_{eid}.{'xml' if mk == 'kr' else 'txt'}")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        text = f.read()
    try:
        if mk == "us":
            r = parse_form4(text)
            if r:  # price read from a footnote (cell empty/0) is our reading, not the filer's number (FBLL, PR #11)
                r["note"] = r["px"] != parse_form4(re.sub(r"<footnotes>.*</footnotes>", "", text, flags=re.S))["px"]
            return r
        rows = [r for r in parse_trade_rows(text) if r["cat"] in ("buy", "sell") and r["stock"]]
    except Exception:
        return None
    return {"buyQ": sum(r["qty"] for r in rows if r["cat"] == "buy"), "sellQ": sum(r["qty"] for r in rows if r["cat"] == "sell"),
            "px": [[r["date"], r["cat"][0], r["qty"], r["price"]] for r in rows if r["qty"] and r["price"]]}


def _split_raw(data, mk, ids, same):
    """Split problem ids into (still open, confirmed from the original): `same(event_id, raw)` decides."""
    open_, done = [], []
    for eid in ids:
        r = _raw(data, mk, eid)
        (done if r is not None and same(eid, r) else open_).append(eid)
    return open_, done


REL = re.compile(r"<reportingOwnerRelationship>(.*?)</reportingOwnerRelationship>", re.S)
MARK = re.compile(r"<(isDirector|isOfficer|isTenPercentOwner)>\s*(1|true)\s*<", re.I)


def _any_role(path):
    """Whether any reporting owner in the saved Form 4 is marked director, officer or 10% owner."""
    with open(path, encoding="utf-8") as f:
        return any(MARK.search(r) for r in REL.findall(f.read()))


def _us_odd(trades, flagged):
    """10x+ price gaps the flag misses: two-report companies (a flagged report is no yardstick), and rows inside one report."""
    by_co = {}
    for e in trades:
        pts = [x for x in e.get("px") or [] if x[2] and x[3]]
        if pts and e["id"] not in flagged:
            by_co.setdefault(_issuer(e), []).append((e["id"], pts))
    odd = set()
    for rows in by_co.values():
        for eid, pts in rows:
            for side in "bs":
                ps = [x[3] for x in pts if x[1] == side]
                if ps and max(ps) > 10 * min(ps):
                    odd.add(eid)
        if len(rows) == 2:
            (i1, p1), (i2, p2) = rows
            a1 = sum(x[2] * x[3] for x in p1) / sum(x[2] for x in p1)
            a2 = sum(x[2] * x[3] for x in p2) / sum(x[2] for x in p2)
            if max(a1, a2) > 10 * min(a1, a2):
                odd |= {i1, i2}
    return odd - flagged


LOG_T = re.compile(r"^\[(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\] (.*)$")


def _runs(path):
    lines = []
    if os.path.exists(path):
        for line in open(path, encoding="utf-8").read().splitlines():
            m = LOG_T.match(line)
            if m:
                try:
                    t = dt.datetime(2024, *map(int, m.groups()[:5]))
                except ValueError:
                    continue
                lines.append((t, m.group(6)))
    det = {"fail": 0, "403": 0, "wait_kr": 0, "wait_us": 0}
    ids = []
    if not lines:
        return (0, []), det
    end = lines[-1][0]
    for t, msg in lines:
        if t > end:  # log crossed a new year
            t = t.replace(year=2023)
        if end - t > dt.timedelta(hours=24):
            continue
        m = re.match(r"KR: (\d{14}) 실패", msg)
        if m:
            det["fail"] += 1
            ids.append(m.group(1))
        if msg.startswith("US: 읽음"):
            det["fail"] += sum(int(x) for x in re.findall(r"실패 (\d+)건", msg))
            det["403"] += sum(int(x) for x in re.findall(r"403 (\d+)회", msg))
        w = re.search(r"남은 대기 (\d+)건", msg)
        if w and msg.startswith(("KR: 처리", "US: 읽음")):
            det["wait_kr" if msg.startswith("KR") else "wait_us"] = int(w.group(1))
    n = det["fail"] + det["wait_kr"] + det["wait_us"]
    return (n, sorted(set(ids))[:MAX_IDS]), det


def audit(data):
    kr, us = _load(data, "kr"), _load(data, "us")
    kt = [e for e in kr if e["t"] == "trade"]
    ut = [e for e in us if e["t"] == "trade"]
    flag_us = price_flag(us)
    debug = []
    for p in sorted(glob.glob(os.path.join(data, "debug", "kr_*.xml"))):
        with open(p, encoding="utf-8") as f:
            if not parse_trade_rows(f.read()):
                debug.append(os.path.basename(p)[3:-4])
    runs, det = _runs(os.path.join(data, "runs.log"))
    # ② whose original has no price either (cell empty / 0), ⑥ whose original says the same price: not misreads
    zk, rk = _split_raw(data, "kr", [e["id"] for e in kt if "px" in e and _no_price(e)], lambda i, r: _no_price(r))
    zu, ru = _split_raw(data, "us", [e["id"] for e in ut if "px" in e and _no_price(e)], lambda i, r: _no_price(r))
    pxs = {e["id"]: e.get("px") for e in kt + ut}
    ou, ro = _split_raw(data, "us", _us_odd(ut, flag_us), lambda i, r: r["px"] == pxs[i] and not r["note"])
    # ③ whose original says the same price: the filer typed it, the flag is right (not a misread)
    fk, fkr = _split_raw(data, "kr", price_flag(kr), lambda i, r: r["px"] == pxs.get(i))
    fu, fur = _split_raw(data, "us", flag_us, lambda i, r: r["px"] == pxs.get(i) and not r["note"])
    # ⑦ several reporting owners, role from the first only: confirmed when the original marks no owner at all
    nr = [e["id"] for e in ut if not (e.get("role") or "").strip() and " 외 " in e.get("who", "")]
    raw_us = lambda i: os.path.join(data, "debug", f"us_{i}.txt")  # noqa: E731
    nro = [i for i in nr if not os.path.exists(raw_us(i)) or _any_role(raw_us(i))]
    # ⑧ whose document DART answers 013 (no such number, resample saved debug/km_<id>.none): nothing left to read
    nrt = [e["id"] for e in kr if e["t"] == "major" and no_rate(e)]
    gone = lambda i: os.path.exists(os.path.join(data, "debug", f"km_{i}.none"))  # noqa: E731
    return {
        "kr_trades": len(kt), "us_trades": len(ut),
        "parsed": _res(e["id"] for e in kt if not e.get("parsed")),
        "zero_kr": _res(zk), "raw_nopx_kr": _res(rk),
        "old_kr": _res(e["id"] for e in kt if "px" not in e),
        "zero_us": _res(zu), "raw_nopx_us": _res(ru),
        "flag_kr": _res(fk), "flag_raw_kr": _res(fkr), "flag_us": _res(fu), "flag_raw_us": _res(fur),
        "debug": _res(debug), "runs": runs, "runs_detail": det,
        "us_odd": _res(ou), "odd_raw": _res(ro),
        "nohold_kr": _res(e["id"] for e in kt if no_holder(e)),
        "norate_kr": _res(i for i in nrt if not gone(i)), "norate_raw_kr": _res(i for i in nrt if gone(i)),
        "norole_us": _res(nro), "norole_raw_us": _res(i for i in nr if i not in nro),
        "norole1_us": _res(e["id"] for e in ut if not (e.get("role") or "").strip() and " 외 " not in e.get("who", "")),
    }


ROWS = (("parsed", "① 한국 trade parsed=false"), ("zero_kr", "② 단가 0 (한국)"), ("zero_us", "② 단가 0 (미국)"),
        ("raw_nopx_kr", "   원문도 단가 칸 비어 있음·0 (원문 확인, 한국)"), ("raw_nopx_us", "   원문도 단가 칸 비어 있음·0 (원문 확인, 미국)"),
        ("old_kr", "   옛 기록(px 없음, 한국)"), ("flag_kr", "③ 단가 확인 필요 (한국)"), ("flag_us", "③ 단가 확인 필요 (미국)"),
        ("flag_raw_kr", "   원문 값 그대로 (원문 확인, 한국)"), ("flag_raw_us", "   원문 값 그대로 (원문 확인, 미국)"),
        ("debug", "④ debug 견본 못 읽음"), ("runs", "⑤ 최근 24시간 실패+남은 대기"), ("us_odd", "⑥ 미국 이상치(플래그 없음)"),
        ("odd_raw", "   원문 값 그대로 (원문 확인, 미국)"), ("nohold_kr", "⑦ 직위·지분율 없음 (한국)"),
        ("norole_us", "⑦ 직위 없음, 보고자 여럿 (미국)"), ("norole_raw_us", "   원문도 모든 보고자 직위 표시 없음 (원문 확인, 미국)"),
        ("norole1_us", "   직위 없음, 보고자 1명 (미국, 참고)"), ("norate_kr", "⑧ 대량보유 보유비율·변동·사유 없음 (한국)"),
        ("norate_raw_kr", "   DART에 원문 없음 (013 접수번호 오류, 원문 확인, 한국)"))


def main():
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    a = audit(args[0] if args else "data")
    print(f"한국 trade {a['kr_trades']:,}건 · 미국 trade {a['us_trades']:,}건")
    for k, label in ROWS:
        n, ids = a[k]
        print(f"{label}: {n:,}")
        if ids and k not in ("old_kr", "norole1_us"):
            print("    " + " ".join(ids))
    print("   ⑤ 내역:", json.dumps(a["runs_detail"], ensure_ascii=False))
    if "--json" in sys.argv:
        print(json.dumps(a, ensure_ascii=False))


if __name__ == "__main__":
    main()
