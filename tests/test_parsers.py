"""Run: python tests/test_parsers.py"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "collect"))

from build import display  # noqa: E402
from common import fmt_krw, fmt_usd, iga, to_num  # noqa: E402
from dart import parse_trade_rows  # noqa: E402
from sec import parse_form4  # noqa: E402

# test events keep fixed dates that age past run.KEEP_DAYS (e.g. us 2026-09-15 was pruned on 12-20): no pruning in tests
NO_PRUNE = {"kr": 36500, "us": 36500}
DART_DOC = """
<TABLE-GROUP><TITLE>세부변동내역</TITLE>
<TABLE><THEAD>
<TR><TH ROWSPAN="2">보고사유</TH><TH ROWSPAN="2">변동일*</TH><TH ROWSPAN="2">특정증권등의 종류</TH>
<TH COLSPAN="3">특정증권등의 수(주)</TH><TH ROWSPAN="2">취득/처분 단가(원)**</TH><TH ROWSPAN="2">비 고</TH></TR>
<TR><TH>변동 전</TH><TH>증감</TH><TH>변동 후</TH></TR></THEAD>
<TBODY>
<TR><TE ACODE="RPT_RSN">장내매수(+)</TE><TE>2026년 11월 12일</TE><TE>보통주</TE><TE>1,000</TE><TE>150,000</TE><TE>151,000</TE><TE>39,000</TE><TE></TE></TR>
<TR><TE>장내매수(+)</TE><TE>2026.11.13</TE><TE>보통주</TE><TE>151,000</TE><TE>50,000</TE><TE>201,000</TE><TE>39,200</TE><TE>-</TE></TR>
<TR><TE>장내매도(-)</TE><TE>2026.11.13</TE><TE>보통주</TE><TE>201,000</TE><TE>-1,000</TE><TE>200,000</TE><TE>40,000</TE><TE></TE></TR>
<TR><TE>증여(-)</TE><TE>2026.11.13</TE><TE>보통주</TE><TE>200,000</TE><TE>-500</TE><TE>199,500</TE><TE>-</TE><TE></TE></TR>
<TR><TE>장내매수(+)</TE><TE>2026.11.13</TE><TE>전환사채</TE><TE>0</TE><TE>10</TE><TE>10</TE><TE>10,000</TE><TE></TE></TR>
<TR><TE>합 계</TE><TE></TE><TE></TE><TE>1,000</TE><TE>198,510</TE><TE>199,510</TE><TE></TE><TE></TE></TR>
</TBODY></TABLE></TABLE-GROUP>
"""

# Real DART layout: cells carry AUNIT/ACODE codes, reasons may have no (+)/(-).
DART_CODED = """<TBODY>
<TR ACOPY="Y"><TU AUNIT="RPT_RSN" AUNITVALUE="89">주식병합</TU><TU AUNIT="MDF_DM" AUNITVALUE="20261013">2026.10.13</TU><TU AUNIT="STR_KND" AUNITVALUE="1">보통주</TU>
<TE ACODE="BFR_STK_CNT">5,749,229</TE><TE ACODE="MDF_STK_CNT">-4,599,384</TE><TE ACODE="AFR_STK_CNT">1,149,845</TE><TE ACODE="ACI_AMT2">-</TE><TE ACODE="RMK">-</TE><TU AUNIT="TRD_PLN_RD" AUNITVALUE="-">-</TU></TR>
<TR ACOPY="Y"><TU AUNIT="RPT_RSN" AUNITVALUE="1">장내매수</TU><TU AUNIT="MDF_DM" AUNITVALUE="20261112">2026년 11월 12일</TU><TU AUNIT="STR_KND" AUNITVALUE="1">보통주</TU>
<TE ACODE="BFR_STK_CNT">1,000</TE><TE ACODE="MDF_STK_CNT">3,000</TE><TE ACODE="AFR_STK_CNT">4,000</TE><TE ACODE="ACI_AMT2">12,500</TE><TE ACODE="RMK"></TE><TU AUNIT="TRD_PLN_RD" AUNITVALUE="-">-</TU></TR>
<TR ACOPY="N"><TD COLSPAN="3">합 계</TD><TE>1</TE><TE>2</TE><TE>3</TE><TE>-</TE><TE>-</TE><TE>-</TE></TR>
</TBODY>"""

FORM4 = """<SEC-DOCUMENT>
<DOCUMENT><TYPE>4<TEXT>
<XML>
<?xml version="1.0"?>
<ownershipDocument>
  <issuer><issuerCik>0001234567</issuerCik><issuerName>Halden Robotics Inc</issuerName><issuerTradingSymbol>hldn</issuerTradingSymbol></issuer>
  <reportingOwner>
    <reportingOwnerId><rptOwnerCik>0009999999</rptOwnerCik><rptOwnerName>Doe Jane</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship><isDirector>0</isDirector><isOfficer>1</isOfficer><officerTitle>Chief Executive Officer</officerTitle></reportingOwnerRelationship>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-11-12</value></transactionDate>
      <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
      <transactionAmounts><transactionShares><value>10000</value></transactionShares><transactionPricePerShare><value>24.5</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-11-13</value></transactionDate>
      <transactionCoding><transactionCode>M</transactionCode></transactionCoding>
      <transactionAmounts><transactionShares><value>5000</value></transactionShares><transactionPricePerShare><value>1</value></transactionPricePerShare></transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>
</XML>
</TEXT></DOCUMENT></SEC-DOCUMENT>"""


def test_dart():
    rows = parse_trade_rows(DART_DOC)
    assert len(rows) == 5, rows
    buys = [r for r in rows if r["cat"] == "buy" and r["stock"]]
    assert sum(r["qty"] for r in buys) == 200000
    assert sum(r["qty"] * r["price"] for r in buys) == 150000 * 39000 + 50000 * 39200
    sells = [r for r in rows if r["cat"] == "sell"]
    assert sells[0]["qty"] == 1000 and sells[0]["price"] == 40000
    assert rows[0]["date"] == "20261112"
    assert [r["reason"] for r in rows if r["cat"] == "other"] == ["증여"]
    assert not rows[4]["stock"]


def test_dart_coded():
    rows = parse_trade_rows(DART_CODED)
    assert [r["reason"] for r in rows] == ["주식병합", "장내매수"], rows
    assert rows[0]["cat"] == "other" and rows[0]["date"] == "20261013"
    assert rows[1]["cat"] == "buy" and rows[1]["qty"] == 3000 and rows[1]["price"] == 12500 and rows[1]["date"] == "20261112"


# debug/kr_20261111000333.xml (서울식품공업, 2026-11-11): second row's price typed with a period as the
# thousands separator ("1.442" for 1,442원; first row 1,360원)
SEOUL_ROWS = """<TBODY>
<TR ACOPY="Y" ADELETE="N" HEIGHT="30">
<TU ALIGN="CENTER" AUNIT="RPT_RSN" AUNITVALUE="01" ENG="Acquisition in exchange(+)">장내매수(+)</TU>
<TU ALIGN="CENTER" AUNIT="MDF_DM" AUNITVALUE="20261109">2026년 11월 09일</TU>
<TU ALIGN="CENTER" AUNIT="STR_KND" AUNITVALUE="1" ENG="Common stock">보통주</TU>
<TE ALIGN="RIGHT" ACODE="BFR_STK_CNT">1,262,878</TE>
<TE ALIGN="RIGHT" ACODE="MDF_STK_CNT">2,484</TE>
<TE ALIGN="RIGHT" ACODE="AFR_STK_CNT">1,265,362</TE>
<TE ALIGN="RIGHT" ACODE="ACI_AMT2">1,360</TE>
<TE ALIGN="CENTER" ACODE="RMK">-</TE>
<TU ALIGN="CENTER" AUNIT="TRD_PLN_RD" AUNITVALUE="-">-</TU>
</TR>
<TR ACOPY="Y" ADELETE="Y" HEIGHT="30">
<TU ALIGN="CENTER" AUNIT="RPT_RSN" AUNITVALUE="01" ENG="Acquisition in exchange(+)">장내매수(+)</TU>
<TU ALIGN="CENTER" AUNIT="MDF_DM" AUNITVALUE="20261111">2026년 11월 11일</TU>
<TU ALIGN="CENTER" AUNIT="STR_KND" AUNITVALUE="1" ENG="Common stock">보통주</TU>
<TE ALIGN="RIGHT" ACODE="BFR_STK_CNT">1,265,362</TE>
<TE ALIGN="RIGHT" ACODE="MDF_STK_CNT">38,252</TE>
<TE ALIGN="RIGHT" ACODE="AFR_STK_CNT">1,303,614</TE>
<TE ALIGN="RIGHT" ACODE="ACI_AMT2">1.442</TE>
<TE ALIGN="CENTER" ACODE="RMK">-</TE>
<TU ALIGN="CENTER" AUNIT="TRD_PLN_RD" AUNITVALUE="-">-</TU>
</TR>
</TBODY>"""


def test_dart_period_as_thousands():
    rows = parse_trade_rows(SEOUL_ROWS)
    assert [(r["qty"], r["price"]) for r in rows] == [(2484, 1360), (38252, 1442)], rows
    # only when another row of the same report backs the thousands reading (within 10x)
    one = SEOUL_ROWS.split("</TR>", 1)[1]
    assert [r["price"] for r in parse_trade_rows(one)] == [1.442]
    far = SEOUL_ROWS.replace(">1,360<", ">136,000<")
    assert [r["price"] for r in parse_trade_rows(far)] == [136000, 1.442]
    # a real decimal (weighted average) or a comma-grouped price is read as written
    for cell, want in (("1,442.5", 1442.5), ("1.44", 1.44), ("1.4425", 1.4425)):
        assert parse_trade_rows(SEOUL_ROWS.replace(">1.442<", f">{cell}<"))[1]["price"] == want, cell


def test_reread_kr_from_debug():
    # stored 2026-11-11 (before 'px' existed) with the 1.442 price; its original is debug/kr_<no>.xml
    import json
    import tempfile
    import run
    d = tempfile.mkdtemp()
    no = "20261111000333"
    old = {"id": no, "mk": "kr", "t": "trade", "date": "2026-11-11", "seen": "2026-11-15T18:06", "code": "004410",
           "co": "서울식품공업", "corp": "00130879", "cls": "코스피", "who": "서인호", "role": "대표이사", "rate": 3.29,
           "rateChg": 0.11, "buyQ": 40736.0, "buyAmt": 3433399.384, "sellQ": 0, "sellAmt": 0, "other": [], "parsed": True}
    blank = dict(old, id="20261110000379", buyQ=0, buyAmt=0, px=[])
    broken = dict(blank, id="20261112000595")
    os.makedirs(os.path.join(d, "events", "kr"))
    os.makedirs(os.path.join(d, "debug"))
    with open(os.path.join(d, "events", "kr", "2026-11-11.json"), "w") as f:
        json.dump([old, blank, broken], f)
    with open(os.path.join(d, "debug", f"kr_{broken['id']}.xml"), "wb") as f:
        f.write(b"<TR>\xff\xfe cut short")  # not UTF-8: skipped, the run goes on
    for n, text in ((no, SEOUL_ROWS), (blank["id"], "<P>no table</P>"), ("20261019000202", SEOUL_ROWS)):
        with open(os.path.join(d, "debug", f"kr_{n}.xml"), "w", encoding="utf-8") as f:
            f.write(text)  # last one has no stored event
    old_data, run.DATA, run.KEEP_DAYS = (run.DATA, run.KEEP_DAYS), d, NO_PRUNE
    try:
        store, logs = run.Store("kr"), []
        assert run.reread_kr(d, store, logs.append) == 1
        store.flush()
    finally:
        run.DATA, run.KEEP_DAYS = old_data
    with open(os.path.join(d, "events", "kr", "2026-11-11.json"), encoding="utf-8") as f:
        evs = {e["id"]: e for e in json.load(f)}
    new = evs[no]
    assert new.pop("buyAmt") == 2484 * 1360 + 38252 * 1442
    assert new.pop("px") == [["20261109", "b", 2484.0, 1360.0], ["20261111", "b", 38252.0, 1442.0]], new
    assert new == {k: v for k, v in old.items() if k != "buyAmt"}  # who, role, rate, seen ... kept
    assert evs[blank["id"]] == blank and evs[broken["id"]] == broken and len(evs) == 3
    assert logs == [f"KR: 원문으로 다시 읽음 {no}"], logs


def test_form4():
    ev = parse_form4(FORM4)
    assert ev["tk"] == "HLDN" and ev["cik"] == "1234567"
    assert ev["role"] == "Chief Executive Officer"
    assert ev["buyQ"] == 10000 and ev["buyAmt"] == 245000 and ev["sellQ"] == 0
    assert ev["tdate"] == "2026-11-12"
    assert ev["trade"] and ev["codes"] == ["M", "P"]
    assert ev["px"] == [["2026-11-12", "b", 10000.0, 24.5]]
    other = parse_form4(FORM4.replace(">P<", ">F<"))
    assert other["trade"] is False and other["co"] == "Halden Robotics Inc"


def _owner(name, rel):
    return (f"<reportingOwner><reportingOwnerId><rptOwnerCik>1</rptOwnerCik><rptOwnerName>{name}</rptOwnerName>"
            f"</reportingOwnerId><reportingOwnerRelationship>{rel}</reportingOwnerRelationship></reportingOwner>")


def _form4_owners(*owners):
    return re.sub(r"<reportingOwner>.*?</reportingOwner>", lambda _: "".join(owners), FORM4, count=1, flags=re.S)


# Joint filings: the first owner is only isOther, a later one is director / 10% owner (relationship rows as in the original)
SOLUS = ("<isDirector>0</isDirector><isOfficer>0</isOfficer><isTenPercentOwner>0</isTenPercentOwner><isOther>1</isOther>"
         "<officerTitle></officerTitle><otherText>See below</otherText>")
FORMER10 = ("<isDirector>false</isDirector><isOfficer>false</isOfficer><isTenPercentOwner>false</isTenPercentOwner>"
            "<isOther>true</isOther><otherText>Former 10% Owner</otherText>")


def test_form4_role_from_later_owner():
    # debug/us_0000902664-26-004808.txt (VTOL): Solus LP, Solus GP LLC (isOther), Pucillo Christopher (isDirector=1)
    ev = parse_form4(_form4_owners(_owner("Solus Alternative Asset Management LP", SOLUS), _owner("Solus GP LLC", SOLUS),
                                   _owner("Pucillo Christopher", "<isDirector>1</isDirector><isOfficer>0</isOfficer>"
                                          "<isTenPercentOwner>0</isTenPercentOwner><isOther>0</isOther>"
                                          "<officerTitle></officerTitle><otherText></otherText>")))
    assert (ev["who"], ev["role"]) == ("Pucillo Christopher 외 2명", "이사"), ev
    # debug/us_0001193125-26-401380.txt (ASPN): Wood River Capital (Former 10% Owner), Koch, Inc. (isTenPercentOwner)
    ev = parse_form4(_form4_owners(_owner("Wood River Capital, LLC", FORMER10), _owner(
        "Koch, Inc.", "<isDirector>false</isDirector><isOfficer>false</isOfficer>"
        "<isTenPercentOwner>true</isTenPercentOwner><isOther>false</isOther>")))
    assert (ev["who"], ev["role"]) == ("Koch, Inc. 외 1명", "10% 주주"), ev
    # no owner marked director/officer/10%: first owner stays, role empty (debug/us_0001999371-26-027056.txt, LFST)
    ev = parse_form4(_form4_owners(_owner("TPG GP A, LLC", FORMER10), _owner("David Bonderman", FORMER10)))
    assert (ev["who"], ev["role"]) == ("TPG GP A, LLC 외 1명", ""), ev


# debug/us_0001193125-26-392060.txt (ZDGE, 2026-09-15): price cell is only <footnoteId id="F1"/>, F1 gives the price
ZDGE_F1 = ("The shares of Class B common stock and the warrants to purchase Class B common stock were purchased under "
           "the same agreement in a private offering (&quot;Private Placement&quot;) at a price of $2.93 per share of "
           "Class B common stock and the purchaser received warrants to purchase 90% of the shares of Class B common "
           "stock purchased. Each warrant has an exercise price of $3.22 per share, and will become exercisable")


def _form4_fn(price_cell, note):
    return (FORM4.replace("<transactionPricePerShare><value>24.5</value></transactionPricePerShare>",
                          f"<transactionPricePerShare>{price_cell}</transactionPricePerShare>", 1)
            .replace("</ownershipDocument>", f'<footnotes><footnote id="F1">{note}</footnote></footnotes></ownershipDocument>'))


def test_form4_price_from_footnote():
    ev = parse_form4(_form4_fn('<footnoteId id="F1"/>', ZDGE_F1))
    assert ev["px"] == [["2026-11-12", "b", 10000.0, 2.93]] and abs(ev["buyAmt"] - 29300) < 1e-6, ev
    # only a range (debug/us_0002039852-26-000130.txt TBBK), or 0 + weighted-average range (us_0001225208-26-008537.txt LMT)
    tbbk = parse_form4(_form4_fn('<footnoteId id="F1"/>', "Shares were purchased at prices ranging from $46.61 to $46.85."))
    lmt = parse_form4(_form4_fn('<value>0</value><footnoteId id="F1"/>',
                                "The price reported in Column 4 is a weighted average price. These shares were sold in "
                                "multiple transactions at prices ranging from $601.14 to $602.04, inclusive."))
    for ev in (tbbk, lmt):
        assert ev["buyQ"] == 10000 and ev["buyAmt"] == 0 and ev["px"] == [], ev
    # a price in the cell wins over the note
    assert parse_form4(_form4_fn('<value>24.5</value><footnoteId id="F1"/>', ZDGE_F1))["px"][0][3] == 24.5
    # two more wordings, original rows: debug/us_0000919574-26-006609.txt PYXS F2, us_0001493152-26-045031.txt PARA F1
    pyxs = parse_form4(_form4_fn('<footnoteId id="F1"/>', "The combined public offering price for each share of common "
                                 "stock and accompanying Common Stock Purchase Warrant is $2.90."))
    para = parse_form4(_form4_fn('<footnoteId id="F1"/>', "On September 28, 2026, the Reporting Person purchased 115,965 "
                                 "shares of the Issuer's Class B common stock directly from the Issuer for aggregate cash "
                                 "consideration of $81,176, or $0.70 per share, pursuant to a subscription agreement."))
    assert pyxs["px"] == [["2026-11-12", "b", 10000.0, 2.9]] and abs(pyxs["buyAmt"] - 29000) < 1e-6, pyxs
    assert para["px"] == [["2026-11-12", "b", 10000.0, 0.7]] and abs(para["buyAmt"] - 7000) < 1e-6, para
    # three more wordings, original rows: debug/us_0001471294-26-000001.txt ADIG F1, us_0001213900-26-115071.txt BHAI F1
    # (unit = 1 share + a right to 1/4 share), us_0001472375-26-000222.txt AASP F4 (unit = 1 share + 1 warrant)
    for note, px in (("The weighted average purchase price is $9.43 per share. Shares were purchased at multiple prices "
                      "ranging from $9.38 to $9.48 per share.", 9.43),
                     ("Reflects the 225,000 Class A ordinary shares of the registrant that are included in the 225,000 "
                      "private placement units of the registrant purchased by BHAV Partners II LLC (the \"Sponsor\"). Each "
                      "private placement unit was purchased for $10.00 per unit and consists of one Class A ordinary share "
                      "and one right to receive one-fourth (1/4) of one Class A ordinary share upon consummation of the "
                      "registrant's initial business combination.", 10.0),
                     ("The 300,000 shares of common stock and warrants to purchase 300,000 shares of common stock of the "
                      "Issuer were sold as part of 300,000 units (each consisting of one share of common stock and one "
                      "warrant to purchase one share of common stock) for a unit price of $5.00.", 5.0)):
        ev = parse_form4(_form4_fn('<footnoteId id="F1"/>', note))
        assert ev["px"] == [["2026-11-12", "b", 10000.0, px]], (note, ev)
    # "at a sale price of" (debug/us_0001193125-26-485390.txt MWH F5, sale row's price cell is only the footnote)
    mwh = parse_form4(_form4_fn('<footnoteId id="F1"/>', "Represents the sale of 901,496 shares of Class A common stock, "
                                "2,575,946 shares of Class A common stock and 5,486,739 shares of Class A common stock by "
                                "ASP Investco, ASP SOLV Aggregator and New ASP, respectively, at a sale price of $26.30 per "
                                "share of Class A common stock.").replace(">P<", ">S<"))
    assert mwh["px"] == [["2026-11-12", "s", 10000.0, 26.3]] and abs(mwh["sellAmt"] - 263000) < 1e-6, mwh
    # two more sale wordings, original rows: debug/us_0001193125-26-485389.txt MWH F4, us_0001493152-26-055943.txt CANG F1
    # + debug/us_0001193125-26-506850.txt KPTIQ F1 (sale row's price cell is only the footnote; the range is not the price)
    for note, px in (("Represents the sale price of $26.30 per share of Class A common stock.", 26.3),
                     ("The price was $1.118068.", 1.118068),
                     ("The actual price for this transaction was $0.001, which represents the weighted average sale "
                      "price. These shares were sold in multiple transactions at prices ranging from $0.0008 to $0.00105, "
                      "inclusive.", 0.001)):
        ev = parse_form4(_form4_fn('<footnoteId id="F1"/>', note).replace(">P<", ">S<"))
        assert ev["px"] == [["2026-11-12", "s", 10000.0, px]], (note, ev)
    # SPAC private placement units, price cell F1+F2 (debug/us_0001104659-26-135962.txt FBLL): $10.00 per unit, not the total
    fbll_f2 = ("The private placement units were purchased pursuant to a Private Placement Units Purchase Agreement, dated "
               "December 3, 2026, by and between the Sponsor and the Issuer, at $10.00 per unit for an aggregate purchase "
               "price of $1,212,440.")
    fbll = parse_form4(_form4_fn('<footnoteId id="F1"/><footnoteId id="F2"/>', "Represents private placement units, with "
                                 "each unit consisting of one Class A ordinary share and one warrant, with each warrant "
                                 "entitling the holder thereof to purchase one Class A ordinary share for $11.50 per share, "
                                 "subject to adjustment.").replace("</footnotes>", f'<footnote id="F2">{fbll_f2}</footnote></footnotes>'))
    assert fbll["px"] == [["2026-11-12", "b", 10000.0, 10.0]] and abs(fbll["buyAmt"] - 100000) < 1e-6, fbll
    # lots at several prices that add up to the row's shares (us_0001437749-26-030422.txt FDBC F1): weighted average
    lots = "Purchased 98 shares at $55.6681 per share, 55 shares at $55.7542 per share and 97 shares at $55.5750 per share."
    fdbc = parse_form4(_form4_fn('<footnoteId id="F1"/>', lots).replace("<value>10000</value>", "<value>250</value>", 1))
    assert abs(fdbc["buyAmt"] - (98 * 55.6681 + 55 * 55.7542 + 97 * 55.5750)) < 1e-6 and fdbc["px"][0][2] == 250, fdbc
    # an exercise price, a total alone, a note exchange, or lots that do not add up to the row are not a share price
    for note in ("Exercise price of $3.5, subject to adjustments as set forth in the Common Stock Purchase Warrant.",
                 "The shares were sold for aggregate cash consideration of $81,176.",
                 "The units were purchased for an aggregate purchase price of $1,212,440.",  # FBLL F2 total alone
                 "600 MN8 Common Units (valued at $0.913060 per unit)",  # us_0001753926-26-002327.txt: a valuation
                 "Pursuant to the amendment, the entire outstanding principal balance of $1,000,000 was immediately "
                 "exchanged for 200,000 shares of Common Stock and warrants to purchase 200,000 shares of Common Stock, "
                 "based on the price and warrant coverage applicable to the offering discussed in footnote 4.",  # AASP F1
                 lots):
        assert parse_form4(_form4_fn('<footnoteId id="F1"/>', note))["buyAmt"] == 0, note


def test_reread_us_from_debug():
    # stored 2026-09-15 with buyAmt 0; its original was saved to debug/us_<acc>.txt by resample_us
    import json
    import tempfile
    import run
    d = tempfile.mkdtemp()
    acc = "0001193125-26-392060"
    old = {"id": acc, "mk": "us", "t": "trade", "date": "2026-09-15", "url": "u", "tk": "HLDN", "co": "Halden Robotics Inc",
           "cik": "1234567", "who": "Doe Jane", "role": "Chief Executive Officer", "buyQ": 10000.0, "buyAmt": 0.0,
           "sellQ": 0.0, "sellAmt": 0.0, "tdate": "2026-11-12", "px": []}
    same = dict(old, id="0002039852-26-000130")
    os.makedirs(os.path.join(d, "events", "us"))
    os.makedirs(os.path.join(d, "debug"))
    with open(os.path.join(d, "events", "us", "2026-09-15.json"), "w") as f:
        json.dump([old, same], f)
    for a, note in ((acc, ZDGE_F1), (same["id"], "Shares were purchased at prices ranging from $46.61 to $46.85."),
                    ("0001225208-26-008537", ZDGE_F1)):  # last one has no stored event
        with open(os.path.join(d, "debug", f"us_{a}.txt"), "w") as f:
            f.write(_form4_fn('<footnoteId id="F1"/>', note))
    with open(os.path.join(d, "debug", "us_0000000000-26-000001.txt"), "w") as f:
        f.write("<XML><broken")
    old_data, run.DATA, run.KEEP_DAYS = (run.DATA, run.KEEP_DAYS), d, NO_PRUNE
    try:
        store, logs = run.Store("us"), []
        assert run.reread_us(d, store, logs.append) == 1
        store.flush()
    finally:
        run.DATA, run.KEEP_DAYS = old_data
    with open(os.path.join(d, "events", "us", "2026-09-15.json")) as f:
        evs = {e["id"]: e for e in json.load(f)}
    new = evs[acc]
    assert abs(new.pop("buyAmt") - 29300) < 1e-6 and new.pop("px") == [["2026-11-12", "b", 10000.0, 2.93]], new
    assert new == {k: v for k, v in old.items() if k not in ("buyAmt", "px")}  # id, date, url, who ... kept
    assert evs[same["id"]] == same and len(evs) == 2
    assert logs == [f"US: 원문으로 다시 읽음 {acc}"], logs


def test_format():
    assert to_num("(1,234)") == -1234 and to_num("-") == 0 and to_num("39,000원") == 39000
    assert iga("박O준") == "이" and iga("정O우") == "가" and iga("(주)누리온홀딩스") == "가"
    assert fmt_krw(7.8e9) == "78.0억" and fmt_krw(2.1e11) == "2,100억" and fmt_krw(3.4e7) == "3,400만"
    assert fmt_krw(-9.21e9, sign=True) == "−92.1억"
    assert fmt_usd(2.4e6) == "$2.4M" and fmt_usd(860e3) == "$860K"


def test_display():
    ev = {"id": "20261113000123", "mk": "kr", "t": "trade", "date": "2026-11-13", "seen": "2026-11-13T18:02",
          "code": "000001", "co": "가람반도체", "who": "박O준", "role": "대표이사",
          "buyQ": 200000, "buyAmt": 7.8e9, "sellQ": 0, "sellAmt": 0, "rateChg": 0.42}
    row = display(ev)
    assert row["sub"] == "대표이사 박O준이 장내에서 샀어요", row["sub"]
    assert row["amt"] == "78.0억" and row["d"] == "+0.42%p" and row["dk"] == "buy" and row["time"] == "18:02"
    assert row["link"] == "/c/000001/"


def test_periods_and_prices():
    import datetime as dt
    import json
    import tempfile
    from build import build_market
    days, d = [], dt.date(2026, 11, 13)
    while len(days) < 45:
        if d.weekday() < 5:
            days.append(d.isoformat())
        d -= dt.timedelta(days=1)
    evs = [{"id": f"r{i}", "mk": "kr", "t": "trade", "date": day, "code": "000001", "co": "가람", "cls": "코스피",
            "who": "박O준", "role": "대표이사", "buyQ": 100, "buyAmt": 100 * 1000, "sellQ": 0, "sellAmt": 0}
           for i, day in enumerate(days)]
    evs[0]["px"] = [["20261112", "b", 100, 1000], ["20261113", "b", 300, 2000]]
    out = tempfile.mkdtemp()
    site = build_market("kr", evs, out, "2026-11-13T18:00")
    one, two = site["p"]["1m"]["w"], site["p"]["2w"]["w"]
    assert one["n"] == 20 and two["n"] == 10 and one["hasPrev"] and site["w"] == one
    assert one["from"] == days[19] and two["from"] == days[9]
    # exact totals in won for the headline number (20 days x 100,000원)
    assert one["netAmt"] == 2_000_000 and one["prevNetAmt"] == 2_000_000 and two["netAmt"] == 1_000_000
    # a filing still waiting inside the earlier month: no comparison yet
    site = build_market("kr", evs, out, "2026-11-13T18:00", complete_after=days[25])
    assert not site["p"]["1m"]["w"]["hasPrev"] and site["p"]["2w"]["w"]["hasPrev"]
    c = json.load(open(os.path.join(out, "c", "000001.json"), encoding="utf-8"))
    assert c["tv"] == "KRX:000001"
    assert c["netAmt"] == 4_500_000 and c["buyAmt"] == 4_500_000 and c["sellAmt"] == 0
    pr = c["price"]
    first = [x for x in pr["pts"] if x["d"] == "2026-11-13"][0]
    assert first["p"] == 1750 and first["q"] == 400  # (100*1000 + 300*2000) / 400, latest row date
    assert pr["from"] == "2026-08-15" and pr["avgSell"] == 0


def test_price_flag_and_filtered_rank():
    import json
    import tempfile
    from build import build_market, price_flag

    def ev(i, tk, co, role, q, p, day="2026-11-13", cik="1"):
        return {"id": f"u{i}", "mk": "us", "t": "trade", "date": day, "tk": tk, "cik": cik, "co": co,
                "who": f"P{i}", "role": role, "buyQ": q, "buyAmt": q * p, "sellQ": 0, "sellAmt": 0,
                "px": [[day, "b", q, p]]}

    lona = ev(1, "LONA", "LeonaBio, Inc.", "10% 주주", 3149470, 3149.47)
    acme = [ev(2, "ACME", "Acme Corp", "Chief Executive Officer", 1000, 10),
            ev(3, "ACME", "Acme Corp", "이사", 1000, 11),
            ev(4, "ACME", "Acme Corp", "이사", 1000, 120)]
    fund = ev(5, "NFRX", "2023 ETF Series Trust", "이사", 5000, 30)
    nokey = ev(6, "", "Hancock Senior Loan Trust", "이사", 9000, 30, cik="1742951")
    holder = ev(7, "BIGH", "Big Holder Inc", "10% 주주", 9000, 30)
    good = ev(8, "GOOD", "Good Inc", "Chief Financial Officer", 2000, 40)
    evs = [lona, *acme, fund, nokey, holder, good]
    assert price_flag(evs) == {"u1", "u4"}
    # SCHMID 0002125667-26-000005: $1,731,429/share on 60,000 shares (under 100,000) and the company has
    # only one other report, so neither rule above catches it; same for SIMPPLE's $162,219 sale
    shmd = [ev(9, "SHMD", "SCHMID Group N.V.", "CFO", 11394, 4.51, day="2026-10-01"),
            ev(10, "SHMD", "SCHMID Group N.V.", "CFO", 60000, 1731429.0, day="2026-11-25")]
    sppl = ev(11, "SPPL", "SIMPPLE LTD.", "Acting Chief Executive Officer", 62894, 162219.43)
    nvr = ev(12, "NVR", "NVR INC", "이사", 300, 7500)  # a real $1,000+ stock, small trade: kept
    late = ev(13, "LATE", "Late Filer Inc", "이사", 100, 20, day="2026-11-25")
    late["px"][0][0] = "2023-04-03"  # filed years late but the price is fine: kept
    assert price_flag(shmd + [sppl, nvr, late]) == {"u10", "u11"}
    # a report already flagged above is no yardstick for the others: with SHMD's third report (director buy
    # 63,689 @ $1.81, 0001881975-26-000005) the median of "others" averaged in $1,731,429 and flagged
    # both the $1.81 buy and the $4.51 sale (0002125667-26-000004, the price the original states)
    shmd.append(ev(14, "SHMD", "SCHMID Group N.V.", "이사", 63689, 1.81, day="2026-11-30"))
    assert price_flag(shmd) == {"u10"}
    # SanDisk 8-for-1 split (2026-11-19): two officers sold at $98.01 / $90.9904 on 11-23
    # (0001242648-26-000055, -000059) against $1,158~$1,735 before; each is backed by another
    # person's report within 14 days, so neither side of the split is flagged
    sndk = [ev(20 + i, "SNDK", "Sandisk Corp", "이사", q, p, day=d) for i, (q, p, d) in enumerate(
        ((14364, 1522.5874, "2026-09-16"), (1000, 1568.83, "2026-09-16"), (9604, 1568.9988, "2026-09-21"),
         (600, 1734.94, "2026-10-02"), (600, 1158.26, "2026-11-03"), (1968, 98.01, "2026-11-24"),
         (26016, 90.9904, "2026-11-24")))]
    assert price_flag(sndk) == set()
    # still flagged: a lone outlier (GPUS 0001214659-26-011803 $18 vs ~$0.18), or one backed only by the
    # same person's own report, or by another person's report more than 14 days away
    gpus = [ev(30 + i, "GPUS", "Hyperscale Data", "이사", 1000, p, day=d) for i, (p, d) in enumerate(
        ((0.1826, "2026-09-15"), (0.1859, "2026-09-17"), (0.177, "2026-09-21"), (18.0, "2026-09-18"),
         (17.5, "2026-09-18"), (18.2, "2026-10-20")))]
    gpus[4]["who"] = gpus[3]["who"]
    assert price_flag(gpus) == {"u33", "u34", "u35"}
    # UUU 0001214659-26-011872 $5.01 / -011957 $5.0889 next to the same director's -012438 $5,134 (the price the
    # original states): with two others the "median" was their mean ($2,569) and flagged both $5 buys once the
    # older reports aged out (12-27). With an even count a price is off only when 10x from both middle values
    uuu = [ev(50 + i, "UUU", "UNIVERSAL SAFETY PRODUCTS, INC.", "이사", q, p, day=d) for i, (q, p, d) in enumerate(
        ((100, 5.01, "2026-09-22"), (15434, 5.0889, "2026-09-24"), (18000, 5134.0, "2026-10-01")))]
    for e in uuu:
        e["who"] = "AULT MILTON C III"
    assert price_flag(uuu) == {"u52"}
    # one ticker, two issuers: US Alliance Corp (CIK 1463913, 0001437749-26-040969 $1.00) and USA Compression
    # Partners (CIK 1522727, 0001779172-26-000008 $23.98) both file as "USAC"; another issuer is no yardstick
    # (u62 is a made-up second US Alliance report so the median rule has 2 others)
    usac = [ev(60, "USAC", "US Alliance Corp", "Chairman, President, and CEO", 28154, 1.0, day="2026-12-31", cik="1463913"),
            ev(61, "USAC", "USA Compression Partners, LP", "이사", 5000, 23.98, day="2026-11-30", cik="1522727"),
            ev(62, "USAC", "US Alliance Corp", "이사", 1000, 1.0, day="2026-12-01", cik="1463913")]
    assert price_flag(usac) == set()
    # rows of one report on the same side, within 14 days, 10x apart: flagged even when the company has no
    # other report to compare with. LOOP 0001733547-26-000004 bought 15,893,835 @ $203 and 596,165 @ $0.203
    # on 2026-11-25 ($3.2B); 바이오인프라 20261012000115 10,000 @ 6,723,919원 (10-08) and 500 @ 321,838원 (10-12)
    loop = ev(40, "LOOP", "Loop Industries, Inc.", "이사", 16490000, 0)
    loop["px"] = [["2026-11-25", "b", 15893835.0, 203.0], ["2026-11-25", "b", 596165.0, 0.203]]
    bio = {"id": "k1", "mk": "kr", "t": "trade", "date": "2026-10-12", "code": "199730", "co": "바이오인프라",
           "who": "전희철", "buyQ": 10500, "buyAmt": 67400109000, "sellQ": 0, "sellAmt": 0,
           "px": [["20261008", "b", 10000.0, 6723919.0], ["20261012", "b", 500.0, 321838.0]]}
    # kept: a late report whose price fell 50x over months but never 10x within 14 days (VISM
    # 0001654954-26-009239, 2022-11 $0.4505 -> 2023-06 $0.0087), and 보통주/우선주 rows in one report
    # under 10x apart (아모레퍼시픽 20261006000216: 146,700원 and 46,593원 on 09-17)
    vism = ev(41, "VISM", "VISIUM TECHNOLOGIES", "CFO", 1, 1)
    vism["px"] = [["2022-11-18", "b", 1000.0, 0.4505], ["2022-12-06", "b", 1100.0, 0.205],
                  ["2023-04-14", "b", 200.0, 0.1379], ["2023-06-21", "b", 25000.0, 0.013], ["2023-06-29", "b", 7500.0, 0.0087]]
    amore = dict(bio, id="k2", code="090430", co="아모레퍼시픽",
                 px=[["20260917", "b", 41923.0, 146700.0], ["20260917", "b", 1664.0, 46593.0], ["20260922", "s", 2835.0, 142790.0]])
    assert price_flag([loop, vism]) == {"u40"}
    assert price_flag([bio, amore]) == {"k1"}

    out = tempfile.mkdtemp()
    site = build_market("us", evs, out, "2026-11-13T18:00")
    x = [r["link"] for r in site["p"]["1m"]["rankBuyX"]]
    assert x == ["/u/GOOD/", "/u/ACME/"], x  # 80,000 > 21,000 (flagged 120,000 left out)
    allr = [r["link"] for r in site["p"]["1m"]["rankBuy"]]
    assert "/u/LONA/" not in allr and "/u/BIGH/" in allr
    lrow = [r for r in site["feed"] if r["id"] == "u1"][0]
    assert lrow["chk"] and lrow["d"] == "단가 확인 필요"
    rec = json.load(open(os.path.join(out, "recent_us.json"), encoding="utf-8"))
    assert rec["ACME"]["people"] == 3 and rec["ACME"]["netV"] == 0.0 and len(rec["ACME"]["last"]) == 3
    assert rec["GOOD"]["link"] == "/u/GOOD/" and rec["GOOD"]["last"][0]["kind"] == "buy"
    assert rec["LONA"]["last"][0]["chk"] is True


def test_resample_saves_raw_once():
    import io
    import tempfile
    import zipfile
    import run
    d = tempfile.mkdtemp()
    listing = os.path.join(d, "resample.txt")
    with open(listing, "w", encoding="utf-8") as f:
        f.write("# 원문을 다시 받을 접수번호\n20261126000250  삼성전자\n20261125000231\n20261124000331\nabc\n20261123000001\n")
    os.makedirs(os.path.join(d, "debug"))
    with open(os.path.join(d, "debug", "kr_20261125000231.xml"), "w") as f:
        f.write("already saved")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("doc.xml", DART_CODED)
    calls, logs = [], []

    def fetch(no):
        calls.append(no)
        if no == "20261126000250":
            return buf.getvalue()
        return "<result><status>014</status><message>파일이 존재하지 않습니다</message></result>".encode()

    run.resample(d, listing, fetch, logs.append)
    assert calls == ["20261126000250", "20261124000331", "20261123000001"], calls
    with open(os.path.join(d, "debug", "kr_20261126000250.xml"), encoding="utf-8") as f:
        assert len(parse_trade_rows(f.read())) == 2
    assert not os.path.exists(os.path.join(d, "debug", "kr_20261124000331.xml"))
    assert any("20261124000331" in x and "014" in x for x in logs), logs
    calls.clear()
    # 013 (벡트로보틱스 20261217000422 asked every run, 01-02 03:01~04:33): DART has no such number -> mark it, ask no more
    dart013 = "<result><status>013</status><message>접수번호 오류 : 20261123000001</message></result>".encode()
    run.resample(d, listing, lambda no: calls.append(no) or (dart013 if no == "20261123000001" else b""), logs.append)
    assert calls == ["20261124000331", "20261123000001"], calls
    with open(os.path.join(d, "debug", "kr_20261123000001.none"), encoding="utf-8") as f:
        assert "013" in f.read()
    assert not os.path.exists(os.path.join(d, "debug", "kr_20261124000331.none"))  # 014 / empty: may come later
    calls.clear()
    run.resample(d, listing, lambda no: calls.append(no) or b"", logs.append)
    assert calls == ["20261124000331"], calls
    calls.clear()

    def down(no):  # DART unreachable: stop at the first error so the run is not held up
        calls.append(no)
        raise TimeoutError()

    run.resample(d, listing, down, logs.append)
    assert calls == ["20261124000331"], calls


def test_resample_saves_buyback_apart():
    # 자사주 결정 금액 0 (매커스 20261105000118 등 5건): tsstkAqDecsn had no row for the number. Its document goes to
    # debug/kb_ (the trade parser cannot read it: kr_ would raise ④) with the API's answer for the company around it
    import io
    import tempfile
    import zipfile
    import run
    d = tempfile.mkdtemp()
    listing = os.path.join(d, "resample.txt")
    with open(listing, "w", encoding="utf-8") as f:
        f.write("20261105000118 매커스 자사주 금액 0\n20261126000250 삼성전자\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("doc.xml", "<DOCUMENT>자기주식 취득 결정</DOCUMENT>")
    calls = []

    def fetch(no):
        calls.append(no)
        return buf.getvalue()

    def api(no, corp):
        calls.append((no, corp))
        return '{"status":"013","message":"조회된 데이타가 없습니다."}'.encode()

    logs = []
    run.resample(d, listing, fetch, logs.append, buyback={"20261105000118": "00596677"}, api=api)
    assert calls == [("20261105000118", "00596677"), "20261105000118", "20261126000250"], calls
    dbg = os.path.join(d, "debug")
    assert sorted(os.listdir(dbg)) == ["kb_20261105000118.json", "kb_20261105000118.xml", "kr_20261126000250.xml"]
    with open(os.path.join(dbg, "kb_20261105000118.json"), encoding="utf-8") as f:
        assert '"013"' in f.read()
    calls.clear()
    run.resample(d, listing, fetch, logs.append, buyback={"20261105000118": "00596677"}, api=api)
    assert calls == []


def test_resample_saves_major_apart():
    # 대량보유 보고 62건 (신일제약 20261224000137 등): majorstock never listed the number after 10 reads. Its document goes
    # to debug/km_ (kr_ would raise ④) with majorstock's answer for the company (is it there under another number?)
    import io
    import tempfile
    import zipfile
    import run
    d = tempfile.mkdtemp()
    listing = os.path.join(d, "resample.txt")
    with open(listing, "w", encoding="utf-8") as f:
        f.write("20261224000137 신일제약 대량보유 보유비율 없음\n20261105000118 매커스\n20261126000250 삼성전자\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("doc.xml", "<DOCUMENT>주식등의대량보유상황보고서</DOCUMENT>")
    calls = []

    def api(no, corp):
        calls.append((no, corp))
        return '{"status":"000","list":[{"rcept_no":"20261229000131","stkrt":"8.38"}]}'.encode()

    run.resample(d, listing, lambda no: calls.append(no) or buf.getvalue(), lambda m: None,
                 buyback={"20261105000118": "00596677"}, api=lambda no, corp: b"{}",
                 major={"20261224000137": "00137058"}, api_major=api)
    assert calls == [("20261224000137", "00137058"), "20261224000137", "20261105000118", "20261126000250"], calls
    dbg = os.path.join(d, "debug")
    assert sorted(os.listdir(dbg)) == ["kb_20261105000118.json", "kb_20261105000118.xml",
                                       "km_20261224000137.json", "km_20261224000137.xml", "kr_20261126000250.xml"]
    with open(os.path.join(dbg, "km_20261224000137.json"), encoding="utf-8") as f:
        assert "20261229000131" in f.read()
    calls.clear()
    run.resample(d, listing, lambda no: calls.append(no) or buf.getvalue(), lambda m: None,
                 buyback={"20261105000118": "00596677"}, api=lambda no, corp: b"{}",
                 major={"20261224000137": "00137058"}, api_major=api)
    assert calls == [], calls


def test_prune_debug_keeps_200_and_listed():
    # 200 per market: "원문 확인" samples (②·③·⑥·⑦ checked against the original) are mostly not listed,
    # and pruning by name would drop them first once more originals are fetched (US had 97/100 on 2026-12-19)
    import tempfile
    import run
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "debug"))
    for i in range(202):
        open(os.path.join(d, "debug", f"kr_2026110100{i:04d}.xml"), "w").close()
        open(os.path.join(d, "debug", f"us_0000000001-26-{i:06d}.txt"), "w").close()  # SEC originals keep their own 200
    listing = os.path.join(d, "resample.txt")
    with open(listing, "w", encoding="utf-8") as f:  # still in collect/resample.txt: never removed (else fetched again every run)
        f.write("# 목록\n20261101000000 서울식품공업\n0000000001-26-000001 2011487 FBYD\n")
    run.prune_debug(d, listing)
    left = sorted(os.listdir(os.path.join(d, "debug")))
    assert len(left) == 400 and left[:2] == ["kr_20261101000000.xml", "kr_20261101000003.xml"], left[:3]
    assert left[200:202] == ["us_0000000001-26-000001.txt", "us_0000000001-26-000003.txt"], left[200:203]
    run.prune_debug(d, os.path.join(d, "none.txt"), keep=199)  # no listing: keep the 199 newest names
    left = sorted(os.listdir(os.path.join(d, "debug")))
    assert len(left) == 398 and left[0] == "kr_20261101000003.xml" and left[199] == "us_0000000001-26-000003.txt", left[:2]


def test_audit_data():
    import json
    import tempfile
    sys.path.insert(0, os.path.dirname(__file__))
    from audit_data import audit
    d = tempfile.mkdtemp()

    def put(rel, obj):
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(obj if isinstance(obj, str) else json.dumps(obj))

    def kr(i, **kw):
        return dict({"id": i, "mk": "kr", "t": "trade", "date": "2026-11-20", "code": "000001", "co": "가람", "role": "대표이사",
                     "buyQ": 0, "buyAmt": 0, "sellQ": 0, "sellAmt": 0, "parsed": True, "px": []}, **kw)

    def us(i, tk, p, q=100, px=None, **kw):
        return dict({"id": i, "mk": "us", "t": "trade", "date": "2026-11-20", "tk": tk, "co": tk, "cik": "1", "role": "이사",
                     "who": "Doe Jane", "buyQ": q, "buyAmt": q * p, "sellQ": 0, "sellAmt": 0,
                     "px": [["2026-11-20", "b", q, p]] if px is None else px}, **kw)

    put("events/kr/2026-11-20.json", [
        kr("k1", parsed=False, role=""), kr("k2", buyQ=100, px=[]),  # k1: no role, no holding (⑦)
        kr("k3", sellQ=10, sellAmt=10, px=[["20261120", "s", 10, 1]]),
        {k: v for k, v in kr("k4", buyQ=5, buyAmt=0).items() if k != "px"},  # old record: no px field
        {"id": "m1", "mk": "kr", "t": "major", "date": "2026-11-20"},  # ⑧ majorstock never listed it (62 on 12-30)
        {"id": "m2", "mk": "kr", "t": "major", "date": "2026-11-20", "rate": 0.0, "rateChg": -5.1, "reason": "장내매도"},
        {"id": "m3", "mk": "kr", "t": "major", "date": "2026-11-20"}])  # 벡트로보틱스 20261217000422: DART 013
    put("debug/km_m3.none", "013 접수번호 오류 : m3")
    put("events/us/2026-11-20.json", [
        us("a1", "ACME", 10), us("a2", "ACME", 11), us("a3", "ACME", 120),  # a3 flagged (10x off median)
        us("b1", "BETA", 5), us("b2", "BETA", 80),  # only one other report: not flagged, still odd
        us("c1", "CORE", 5, q=200, px=[["2026-11-20", "b", 100, 5], ["2026-11-20", "b", 100, 90]]),  # flagged (rows 10x)
        us("d1", "DELT", 5), us("d2", "DELT", 0, q=200, px=[["2026-11-20", "b", 100, 200], ["2026-11-20", "b", 100, 0.2]]),
        us("z1", "ZERO", 0, px=[]), us("z2", "ZERO", 0, px=[]), us("z3", "ZERO", 0, px=[]),
        us("e1", "EPSI", 10), us("e2", "EPSI", 11), us("e3", "EPSI", 120),  # e3 flagged, like a3
        us("g1", "GAMA", 5), us("g2", "GAMA", 80),  # odd, like b1/b2
        # one ticker, two issuers (USAC: US Alliance Corp $1.00, USA Compression Partners $23.98): not odd
        us("h1", "USAC", 1, cik="1463913"), us("h2", "USAC", 23.98, cik="1522727"),
        # ⑦ no role: only the first of several reporting owners is read (n1 original: 2nd owner is a director),
        # n2 original: no owner marked director/officer/10% (Trustee, isOther), n3 one owner (reference only)
        us("n1", "NONE", 7, role="", who="Fund LP 외 1명"), us("n2", "NTWO", 7, role="", who="Trust A 외 1명"),
        us("n3", "NTRE", 7, role="")])
    other = "<reportingOwnerRelationship><isOther>1</isOther><otherText>Trustee</otherText></reportingOwnerRelationship>"
    owner = re.search(r"<reportingOwner>.*?</reportingOwner>", FORM4, re.S).group(0)
    two = re.sub(r"<reportingOwnerRelationship>.*?</reportingOwnerRelationship>", other, owner, flags=re.S)
    put("debug/us_n1.txt", FORM4.replace(owner, two + owner.replace("<isDirector>0<", "<isDirector>1<")))
    put("debug/us_n2.txt", FORM4.replace(owner, two + two))
    # e3, g1: the price is our reading of a footnote (cell empty), not the filer's number -> not confirmed (FBLL 135962 was
    # counted "원문 값 그대로" at 1,212,440 until the note was read right, PR #11)
    for i, p in (("e3", "120.00"), ("g1", "5.00")):
        put(f"debug/us_{i}.txt", _form4_fn('<footnoteId id="F1"/>', f"The shares were purchased at a price of ${p} per share.")
            .replace("2026-11-12", "2026-11-20").replace(">10000<", ">100<"))
    # originals saved by resample: price cell empty in the filing itself (debug/kr_20261019000202.xml `(   )`,
    # us_0002039852-26-000130.txt TBBK) vs. one the parser now reads (ZDGE note) vs. ⑥ value as filed (NZF $1,093)
    put("debug/kr_k2.xml", DART_CODED.replace(">12,500<", ">(   )<"))
    put("debug/us_z1.txt", _form4_fn('<footnoteId id="F1"/>', "Shares were purchased at prices ranging from $46.61 to $46.85."))
    put("debug/us_z2.txt", _form4_fn('<footnoteId id="F1"/>', ZDGE_F1))
    put("debug/us_b1.txt", FORM4.replace("2026-11-12", "2026-11-20").replace(">10000<", ">100<").replace(">24.5<", ">5<"))
    # ③ flagged and the original says the same price (filer typed it: SPPL 0001493152-26-050230 $270,711.87)
    put("debug/us_a3.txt", FORM4.replace("2026-11-12", "2026-11-20").replace(">10000<", ">100<").replace(">24.5<", ">120<"))
    put("debug/kr_20261120000001.xml", DART_CODED)
    put("debug/kr_20261120000002.xml", "<TABLE><TR><TD>무엇</TD></TR></TABLE>")
    put("runs.log", "\n".join([
        "[11-18 09:00:00] KR: 20261117000001 실패 (1회): old",
        "[11-20 08:00:00] KR: 20261120000009 실패 (1회): HTTPError",
        "[11-20 08:00:01] KR: 처리 3건, 남은 대기 7건, API 9회",
        "[11-20 08:01:00] US: 읽음 10건, 장내거래 2건, 실패 3건(다음에 다시), 남은 대기 5건, 요청 12회, 403 2회",
        "[11-20 09:00:00] 끝 (40초)"]))
    a = audit(d)
    assert a["kr_trades"] == 4
    assert a["parsed"] == (1, ["k1"])
    assert a["zero_kr"] == (0, []) and a["raw_nopx_kr"] == (1, ["k2"]) and a["old_kr"][0] == 1
    assert a["zero_us"] == (2, ["z2", "z3"]) and a["raw_nopx_us"] == (1, ["z1"])
    assert a["flag_us"] == (3, ["c1", "d2", "e3"]) and a["flag_raw_us"] == (1, ["a3"]), (a["flag_us"], a.get("flag_raw_us"))
    assert a["flag_kr"][0] == 0 and a["flag_raw_kr"][0] == 0
    assert a["debug"] == (1, ["20261120000002"])
    assert a["runs"] == (3 + 1 + 7 + 5, ["20261120000009"]) and a["runs_detail"] == {
        "fail": 4, "403": 2, "wait_kr": 7, "wait_us": 5}
    # d1 is not odd: its only sibling d2 is flagged, so it is no yardstick
    assert a["us_odd"] == (3, ["b2", "g1", "g2"]) and a["odd_raw"] == (1, ["b1"]), (a["us_odd"], a["odd_raw"])
    assert a["nohold_kr"] == (1, ["k1"])
    assert a.get("norate_kr") == (1, ["m1"]), a.get("norate_kr")  # m2: sold out (rate 0, change -5.1) is a real answer
    assert a.get("norate_raw_kr") == (1, ["m3"]), a.get("norate_raw_kr")  # m3: DART has no document for the number
    assert a["norole_us"] == (1, ["n1"]) and a["norole_raw_us"] == (1, ["n2"]) and a["norole1_us"] == (1, ["n3"]), (
        a.get("norole_us"), a.get("norole_raw_us"), a.get("norole1_us"))


def _run_dart(state, docs, store, calls, major=None):
    """dart.collect against a stand-in OpenDART: no new listings, no elestock rows, document.xml from `docs`,
    majorstock rows from `major` (corp_code -> rows)."""
    import json
    import dart

    def get(url, headers=None, timeout=40, tries=3):
        name = url.split("/api/")[1].split("?")[0]
        calls.append(name)
        if name == "document.xml":  # not in docs: DART 014 (file not published yet)
            return docs.get(url.split("rcept_no=")[1][:14]) or b"<result><status>014</status></result>"
        if name == "majorstock.json":
            rows = (major or {}).get(url.split("corp_code=")[1][:8])
            return json.dumps({"status": "000", "list": rows} if rows else {"status": "013"}).encode()
        return json.dumps({"status": "013"} if name == "elestock.json" else {"status": "000", "list": []}).encode()
    old_get, old_key = dart.get, os.environ.get("DART_API_KEY")
    dart.get, os.environ["DART_API_KEY"] = get, "test"
    try:
        dart.collect(state, lambda ev: store.__setitem__(ev["id"], ev), 100, lambda m: None)
    finally:
        dart.get = old_get
        os.environ.pop("DART_API_KEY") if old_key is None else os.environ.__setitem__("DART_API_KEY", old_key)


def _zip(text):
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("doc.xml", text)
    return buf.getvalue()


def test_trade_retried_when_document_not_ready():
    # 20261127000388 삼성전자 etc.: document.xml not out yet on the first read, fine days later (debug/kr_20261126000250.xml)
    import dart
    item = {"rcept_no": "20261127000388", "rcept_dt": "20261127", "corp_code": "00126380", "corp_name": "삼성전자",
            "stock_code": "005930", "corp_cls": "Y", "flr_nm": "김O수", "_k": "trade"}
    late = dict(item, rcept_no="20261127000411", corp_code="00999999")
    state = {"backfilled": True, "deep": dart.DEPTH, "seen": {}, "pending": [item, late]}
    docs, store, calls = {}, {}, []
    _run_dart(state, docs, store, calls)
    first, kept = store["20261127000388"], store["20261127000411"]
    assert first["parsed"] is False and "_noraw" not in first
    assert sorted(r["rcept_no"] for r in state["retry"]) == ["20261127000388", "20261127000411"]
    docs["20261127000388"] = _zip(DART_CODED)
    _run_dart(state, docs, store, calls)
    ev = store["20261127000388"]
    assert ev["parsed"] is True and ev["buyQ"] == 3000 and ev["buyAmt"] == 3000 * 12500, ev
    assert ev["seen"] == first["seen"] and ev["date"] == "2026-11-27"
    assert [r["rcept_no"] for r in state["retry"]] == ["20261127000411"]
    for _ in range(dart.RETRY + 3):  # still not out after RETRY more reads: waits an hour (all runs here are seconds apart)
        _run_dart(state, docs, store, calls)
    assert [r["rcept_no"] for r in state["retry"]] == ["20261127000411"] and calls.count("document.xml") == 2 + 1 + dart.RETRY
    assert store["20261127000411"] is kept  # still no document: the stored event is left as it was


def test_trade_retried_hourly_after_quick_reads():
    # 20261215000418 바이오스마트 (seen 12-15 17:10) and 3 more: DART published no document.xml 18:01-19:32 that evening,
    # so after RETRY reads 10 minutes apart they left the retry list and stayed parsed=false. Now: once an hour, 3 days.
    import datetime as dt
    import dart
    from common import KST
    clock = [dt.datetime(2026, 12, 15, 17, 10, tzinfo=KST)]
    old_now, dart.now_kst = dart.now_kst, lambda: clock[0]
    try:
        item = {"rcept_no": "20261215000418", "rcept_dt": "20261215", "corp_code": "00240857", "corp_name": "바이오스마트",
                "stock_code": "038460", "corp_cls": "K", "flr_nm": "박혜린", "_k": "trade"}
        never = dict(item, rcept_no="20261215000447", corp_code="00155531", corp_name="풍산홀딩스", flr_nm="박우동")
        state = {"backfilled": True, "deep": dart.DEPTH, "seen": {}, "pending": [item, never]}
        docs, store, calls = {}, {}, []

        def tick(minutes=10):
            clock[0] += dt.timedelta(minutes=minutes)
            _run_dart(state, docs, store, calls)
        _run_dart(state, docs, store, calls)
        for _ in range(dart.RETRY):
            tick()
        n = calls.count("document.xml")
        assert n == 2 + 2 * dart.RETRY
        assert sorted(r["rcept_no"] for r in state["retry"]) == ["20261215000418", "20261215000447"]  # kept
        for _ in range(5):
            tick()
        assert calls.count("document.xml") == n  # within the hour after the last read: not read
        tick()
        assert calls.count("document.xml") == n + 2
        docs["20261215000418"] = _zip(DART_CODED)
        for _ in range(6):
            tick()
        ev = store["20261215000418"]
        assert ev["parsed"] and ev["buyQ"] == 3000 and ev["seen"] == "2026-12-15T17:10", ev
        assert [r["rcept_no"] for r in state["retry"]] == ["20261215000447"]
        clock[0] = dt.datetime(2026, 12, 18, 17, 20, tzinfo=KST)  # 3 days after it was first seen: last read
        _run_dart(state, docs, store, calls)
        assert state["retry"] == [] and store["20261215000447"]["parsed"] is False
    finally:
        dart.now_kst = old_now


# debug/kr_20261116000739.xml (NH투자증권, stored parsed=false on 11-16): first 세부변동내역 row, attributes trimmed
NH_ROW = """<TR ACOPY="Y"><TU AUNIT="RPT_RSN" AUNITVALUE="01">장내매수(+)</TU><TU AUNIT="MDF_DM" AUNITVALUE="20261110">2026.11.10</TU>
<TU AUNIT="STR_KND" AUNITVALUE="1">보통주</TU><TE ACODE="BFR_STK_CNT">235,192,335</TE><TE ACODE="MDF_STK_CNT">85,000</TE>
<TE ACODE="AFR_STK_CNT">235,277,335</TE><TE ACODE="ACI_AMT2">22,457</TE><TE ACODE="RMK">-</TE></TR>"""


def test_requeue_stored_unparsed_once():
    # stored before the retry list: 20261116000739 NH투자증권 (no document yet), 20261110000270 (older parser)
    import dart
    evs = [{"id": "20261116000739", "mk": "kr", "t": "trade", "date": "2026-11-16", "seen": "2026-11-16T16:23",
            "code": "005940", "co": "NH투자증권", "corp": "00120182", "cls": "코스피", "who": "농협금융지주", "parsed": False},
           {"id": "20261110000270", "t": "trade", "date": "2026-11-10", "cls": "코스닥", "parsed": False},
           {"id": "20261116000740", "t": "trade", "date": "2026-11-16", "parsed": True},
           {"id": "20261116000741", "t": "major", "date": "2026-11-16"}]
    state = {"backfilled": True, "deep": dart.DEPTH, "seen": {}, "pending": []}
    assert dart.requeue_unparsed(state, evs) == 2 and dart.requeue_unparsed(state, evs) == 0  # once only
    r = state["retry"][0]
    assert (r["rcept_dt"], r["corp_code"], r["corp_cls"], r["stock_code"]) == ("20261116", "00120182", "Y", "005940")
    store = {}
    _run_dart(state, {"20261116000739": _zip(NH_ROW)}, store, [])
    ev = store["20261116000739"]
    assert ev["parsed"] and ev["buyQ"] == 85000 and ev["buyAmt"] == 85000 * 22457 and ev["px"] == [["20261110", "b", 85000, 22457]]
    assert (ev["co"], ev["code"], ev["who"], ev["cls"], ev["seen"]) == ("NH투자증권", "005940", "농협금융지주", "코스피", "2026-11-16T16:23")
    assert [r["rcept_no"] for r in state["retry"]] == ["20261110000270"]


# debug/kr_20261110000379.xml (인지디스플레 · 유텍솔루션): elestock did not list it, stored role '' / rate 0 on 11-15.
# '보고자에 관한 사항' and holding cells, attributes trimmed. Same cells as elestock in the other 21 debug/kr_ samples.
HOLDER_10PCT = """<TU AUNIT="STF_RYN" AUNITVALUE="98">-</TU><TD>직위명</TD><TE ACODE="STF_PSM">-</TE>
<TD>주요주주</TD><TU AUNIT="MAIN_SH" AUNITVALUE="1">10%이상주주</TU>
<TE ACODE="AFR_UN_CNT"> 1,149,845</TE><TE ACODE="AFR_UN_RT">13.1</TE>
<TE ACODE="MDF_UN_CNT">-4,599,384</TE><TE ACODE="MDF_UN_RT">0.00</TE>"""
# debug/kr_20261118000322.xml (elestock: 전 무, 0.03, -0.01)
HOLDER_OFFICER = """<TE ACODE="STF_PSM">전 무</TE><TU AUNIT="MAIN_SH" AUNITVALUE="4">-</TU>
<TE ACODE="AFR_UN_RT">0.03</TE><TE ACODE="MDF_UN_RT">-0.01</TE>"""


def test_trade_holder_from_document_when_elestock_lacks_it():
    import dart
    assert dart.parse_holder(HOLDER_10PCT) == {"role": "주요주주", "rate": 13.1, "rateChg": 0.0}
    assert dart.parse_holder(HOLDER_OFFICER) == {"role": "전 무", "rate": 0.03, "rateChg": -0.01}
    assert dart.parse_holder(DART_CODED) == {}  # no holder cells: elestock's values stay
    item = {"rcept_no": "20261110000379", "rcept_dt": "20261110", "corp_code": "01234567", "corp_name": "인지디스플레",
            "stock_code": "037330", "corp_cls": "K", "flr_nm": "유텍솔루션", "_k": "trade"}
    state = {"backfilled": True, "deep": dart.DEPTH, "seen": {}, "pending": [item]}
    store = {}
    _run_dart(state, {"20261110000379": _zip(HOLDER_10PCT + DART_CODED)}, store, [])  # stand-in elestock: no rows
    ev = store["20261110000379"]
    assert (ev["role"], ev["rate"], ev["rateChg"]) == ("주요주주", 13.1, 0.0) and ev["parsed"], ev


def test_requeue_stored_without_holder_once():
    # stored with no role and no holding (elestock did not list them yet): read once more; 상무 0.00% is real, kept
    import dart
    evs = [{"id": "20261110000379", "t": "trade", "date": "2026-11-10", "seen": "2026-11-15T18:06", "code": "037330",
            "co": "인지디스플레", "corp": "01234567", "cls": "코스닥", "who": "유텍솔루션", "role": "", "rate": 0.0,
            "rateChg": 0.0, "parsed": True},
           {"id": "20261116000767", "t": "trade", "date": "2026-11-16", "role": "상무", "rate": 0.0, "rateChg": 0.0},
           {"id": "20261116000741", "t": "major", "date": "2026-11-16", "rate": 0.0}]
    state = {"backfilled": True, "deep": dart.DEPTH, "seen": {}, "pending": [], "requeued": 1}
    assert dart.requeue_unparsed(state, evs, "requeued_holder", dart.no_holder) == 1
    assert dart.requeue_unparsed(state, evs, "requeued_holder", dart.no_holder) == 0  # once only
    store = {}
    _run_dart(state, {"20261110000379": _zip(HOLDER_10PCT + DART_CODED)}, store, [])
    ev = store["20261110000379"]
    assert (ev["role"], ev["rate"], ev["who"], ev["seen"]) == ("주요주주", 13.1, "유텍솔루션", "2026-11-15T18:06"), ev
    assert state["retry"] == []


def test_run_requeues_stored_kr_once_each():
    # run.main (DART key runs): data branch state already has 'requeued' (11-17), so only the no-holder pass runs now
    import json
    import tempfile
    import run
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "events", "kr"))
    evs = [{"id": "20261110000379", "t": "trade", "date": "2026-11-10", "role": "", "rate": 0.0, "rateChg": 0.0,
            "parsed": True}, {"id": "20261110000380", "t": "trade", "date": "2026-11-10", "role": "대표이사", "rate": 3.29,
                              "parsed": False}]
    with open(os.path.join(d, "events", "kr", "2026-11-10.json"), "w") as f:
        json.dump(evs, f)
    old_data, run.DATA, run.KEEP_DAYS = (run.DATA, run.KEEP_DAYS), d, NO_PRUNE
    try:
        state, logs = {"requeued": 1, "requeued_late": 1}, []
        run.requeue_kr(state, run.Store("kr"), logs.append)
        assert [r["rcept_no"] for r in state["retry"]] == ["20261110000379"] and state["requeued_holder"] == 1
        run.requeue_kr(state, run.Store("kr"), logs.append)  # once only
        assert len(state["retry"]) == 1 and len(logs) == 1 and "1건" in logs[0], logs
        fresh = {}
        run.requeue_kr(fresh, run.Store("kr"), logs.append)
        assert sorted(r["rcept_no"] for r in fresh["retry"]) == ["20261110000379", "20261110000380"]
    finally:
        run.DATA, run.KEEP_DAYS = old_data


def test_run_requeues_stored_unparsed_again_once():
    # 20261215000418 etc. left the retry list before hourly reads existed ('requeued' was used on 11-17): read again once
    import json
    import tempfile
    import run
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "events", "kr"))
    evs = [{"id": "20261215000418", "t": "trade", "date": "2026-12-15", "seen": "2026-12-15T17:10", "corp": "00240857",
            "role": "", "rate": 0.0, "rateChg": 0.0, "parsed": False},
           {"id": "20261215000419", "t": "trade", "date": "2026-12-15", "role": "이사", "rate": 1.2, "parsed": True}]
    with open(os.path.join(d, "events", "kr", "2026-12-15.json"), "w") as f:
        json.dump(evs, f)
    old_data, run.DATA, run.KEEP_DAYS = (run.DATA, run.KEEP_DAYS), d, NO_PRUNE
    try:
        state, logs = {"requeued": 1, "requeued_holder": 1}, []
        run.requeue_kr(state, run.Store("kr"), logs.append)
        assert [(r["rcept_no"], r["_seen"]) for r in state["retry"]] == [("20261215000418", "2026-12-15T17:10")]
        assert state["requeued_late"] == 1 and len(logs) == 1 and "1건" in logs[0], logs
        run.requeue_kr(state, run.Store("kr"), logs.append)  # once only
        assert len(state["retry"]) == 1 and len(logs) == 1
    finally:
        run.DATA, run.KEEP_DAYS = old_data


# From 12-09 reports are read the day they are filed, and majorstock lists a 대량보유 report about a day later
# (data branch 12-29: filed 12-01, read 12-02 -> 47 of 47 listed; filed 12-28, read 12-28 -> 35 of 41 not yet).
# Unlisted ones were stored with rate 0 / change 0 / no reason and never read again (587, 505 of them since 12-09).
# Stand-in majorstock row, same fields build_major reads (메가스터디's own trade report 20261228000166: 46.16%, +0.29).
MAJOR_ROW = {"rcept_no": "20261228000172", "repror": "메가스터디", "stkrt": "46.16", "stkrt_irds": "0.29",
             "report_tp": "일반", "report_resn": "장내매수"}


def test_major_read_again_until_majorstock_lists_it():
    import dart
    item = {"rcept_no": "20261228000172", "rcept_dt": "20261228", "corp_code": "01234568", "corp_name": "메가엠디",
            "stock_code": "133750", "corp_cls": "K", "flr_nm": "메가스터디", "_k": "major"}
    state = {"backfilled": True, "deep": dart.DEPTH, "seen": {}, "pending": [item]}
    store, major = {}, {}
    _run_dart(state, {}, store, [], major)
    ev = store["20261228000172"]  # shown right away, as before
    assert (ev["rate"], ev["rateChg"], ev["reason"]) == (0.0, 0.0, "") and "_norow" not in ev, ev
    assert [r["rcept_no"] for r in state["retry"]] == ["20261228000172"]
    seen = ev["seen"]
    _run_dart(state, {}, store, [], major)  # still not listed: kept as stored, read again later
    assert store["20261228000172"]["rate"] == 0.0 and len(state["retry"]) == 1
    major["01234568"] = [MAJOR_ROW]
    _run_dart(state, {}, store, [], major)
    ev = store["20261228000172"]
    assert (ev["rate"], ev["rateChg"], ev["reason"], ev["seen"], ev["t"]) == (46.16, 0.29, "장내매수", seen, "major"), ev
    assert state["retry"] == []


def test_requeue_stored_majors_without_rate_once():
    # rate 0 with a change (sold out) or with a reason is what majorstock said: kept
    import dart
    evs = [{"id": "20261228000172", "t": "major", "date": "2026-12-28", "seen": "2026-12-28T17:20", "code": "133750",
            "co": "메가엠디", "corp": "01234568", "cls": "코스닥", "who": "메가스터디", "rate": 0.0, "rateChg": 0.0,
            "reason": "", "new": False},
           {"id": "20261228000173", "t": "major", "date": "2026-12-28", "rate": 0.0, "rateChg": -5.3, "reason": "장내매도"},
           {"id": "20261228000174", "t": "major", "date": "2026-12-28", "rate": 0.0, "rateChg": 0.0, "reason": "보유 주식수 변동"},
           {"id": "20261228000166", "t": "trade", "date": "2026-12-28", "role": "", "rate": 0.0, "rateChg": 0.0}]
    state = {"backfilled": True, "deep": dart.DEPTH, "seen": {}, "pending": []}
    assert dart.requeue_unparsed(state, evs, "requeued_major", dart.no_rate, "major") == 1
    assert dart.requeue_unparsed(state, evs, "requeued_major", dart.no_rate, "major") == 0  # once only
    r = state["retry"][0]
    assert (r["rcept_no"], r["_k"], r["corp_code"], r["corp_cls"], r["_seen"]) == (
        "20261228000172", "major", "01234568", "K", "2026-12-28T17:20")
    store = {}
    _run_dart(state, {}, store, [], {"01234568": [MAJOR_ROW]})
    ev = store["20261228000172"]
    assert (ev["rate"], ev["who"], ev["co"], ev["seen"]) == (46.16, "메가스터디", "메가엠디", "2026-12-28T17:20"), ev
    assert state["retry"] == []


def test_run_requeues_stored_majors_without_rate_once():
    import json
    import tempfile
    import run
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "events", "kr"))
    with open(os.path.join(d, "events", "kr", "2026-12-28.json"), "w") as f:
        json.dump([{"id": "20261228000172", "t": "major", "date": "2026-12-28", "rate": 0.0, "rateChg": 0.0, "reason": ""},
                   {"id": "20261228000173", "t": "major", "date": "2026-12-28", "rate": 7.1, "rateChg": 7.1}], f)
    old_data, run.DATA, run.KEEP_DAYS = (run.DATA, run.KEEP_DAYS), d, NO_PRUNE
    try:
        state, logs = {"requeued": 1, "requeued_holder": 1, "requeued_late": 1}, []
        run.requeue_kr(state, run.Store("kr"), logs.append)
        assert [r["rcept_no"] for r in state["retry"]] == ["20261228000172"] and state["requeued_major"] == 1
        assert len(logs) == 1 and "1건" in logs[0], logs
        run.requeue_kr(state, run.Store("kr"), logs.append)  # once only
        assert len(state["retry"]) == 1 and len(logs) == 1
    finally:
        run.DATA, run.KEEP_DAYS = old_data


# debug/km_20261224000137.xml (신일제약 · 더블유앤파트너스, 약식): after RETRY reads majorstock still had no row for it, only
# the same reporter's same-day 20261224000451 (7.31%, +1.01; a 정정 report, which kind_of does not take). Summary cells,
# attributes trimmed. All 8 debug/km_ originals have them; where majorstock lists the same-day number (대성하이텍 000600,
# SK오션플랜트 000074, 엔키AX 000447) stkrt / stkrt_irds / report_resn = SUM_TMT_RT / SUM_TMT_RT - SUM_BMT_RT / SUM_CHN_RWN.
SHINIL_MAJOR = ('<DOCUMENT-NAME ACODE="00637">주식등의 대량보유상황보고서(약식)</DOCUMENT-NAME>'
                '<TE ALIGN="CENTER" ACODE="SUM_BMT_RT">6.30</TE><TE ALIGN="CENTER" ACODE="SUM_TMT_RT">8.75</TE>'
                '<TE COLSPAN="3" ALIGN="CENTER" ACODE="SUM_CHN_RWN">특별관계자의 장내매수에 따른 보유주식수 변동 보고</TE>')
# debug/km_20261001000566.xml (벡트로보틱스 · 선에셋투자1호조합): a new holding, no earlier report
SUNASSET_MAJOR = ('<TE ALIGN="CENTER" ACODE="SUM_BMT_RT">-</TE><TE ALIGN="CENTER" ACODE="SUM_TMT_RT">16.05</TE>'
                  '<TE COLSPAN="3" ACODE="SUM_CHN_RWN">주식양수도계약 체결에 따른 주식등의 신규 보유</TE>')


def test_major_from_its_own_document():
    import dart
    assert dart.parse_major(SHINIL_MAJOR) == {
        "rate": 8.75, "rateChg": 2.45, "reason": "특별관계자의 장내매수에 따른 보유주식수 변동 보고"}
    assert dart.parse_major(SUNASSET_MAJOR) == {
        "rate": 16.05, "rateChg": 16.05, "reason": "주식양수도계약 체결에 따른 주식등의 신규 보유"}
    assert dart.parse_major("<DOCUMENT>주식등의 대량보유상황보고서</DOCUMENT>") == {}


def test_major_never_listed_reads_its_document_on_the_last_read():
    # earlier reads do not take the document: majorstock lists most a day later (12-29: 47 of 47 read the next day)
    import dart
    item = {"rcept_no": "20261224000137", "rcept_dt": "20261224", "corp_code": "00137058", "corp_name": "신일제약",
            "stock_code": "012790", "corp_cls": "K", "flr_nm": "더블유앤파트너스", "_k": "major"}
    state = {"backfilled": True, "deep": dart.DEPTH, "seen": {}, "pending": [item]}
    docs, store, calls = {"20261224000137": _zip(SHINIL_MAJOR)}, {}, []
    _run_dart(state, docs, store, calls, {})
    assert store["20261224000137"]["rate"] == 0.0 and "document.xml" not in calls and len(state["retry"]) == 1
    _run_dart(state, docs, store, calls, {})
    assert "document.xml" not in calls and len(state["retry"]) == 1
    # read RETRY times and then hourly, first seen 3 days and more ago
    state["retry"][0].update(_rt=dart.RETRY, _seen="2026-12-24T11:28", _at="2026-12-27T11:28")
    _run_dart(state, docs, store, calls, {})
    ev = store["20261224000137"]
    assert (ev["rate"], ev["rateChg"], ev["reason"], ev["who"], ev["seen"], ev["new"]) == (
        8.75, 2.45, "특별관계자의 장내매수에 따른 보유주식수 변동 보고", "더블유앤파트너스", "2026-12-24T11:28", False), ev
    assert calls.count("document.xml") == 1 and state["retry"] == []


def test_run_requeues_never_listed_majors_for_a_last_read_once():
    # 62 stored with no rate on 12-30 had left the retry list after RETRY reads: one last read each, from the document
    import json
    import tempfile
    import dart
    import run
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "events", "kr"))
    with open(os.path.join(d, "events", "kr", "2026-12-24.json"), "w") as f:
        json.dump([{"id": "20261224000137", "t": "major", "date": "2026-12-24", "seen": "2026-12-24T11:28", "corp": "00137058",
                    "co": "신일제약", "code": "012790", "cls": "코스닥", "who": "더블유앤파트너스",
                    "rate": 0.0, "rateChg": 0.0, "reason": ""},
                   {"id": "20261224000138", "t": "major", "date": "2026-12-24", "rate": 7.1, "rateChg": 7.1}], f)
    old_data, run.DATA, run.KEEP_DAYS = (run.DATA, run.KEEP_DAYS), d, NO_PRUNE
    try:
        state, logs = {"requeued": 1, "requeued_holder": 1, "requeued_late": 1, "requeued_major": 1}, []
        run.requeue_kr(state, run.Store("kr"), logs.append)
        assert [(r["rcept_no"], r["_rt"]) for r in state["retry"]] == [("20261224000137", dart.RETRY)], state["retry"]
        assert state["requeued_major_doc"] == 1 and len(logs) == 1 and "1건" in logs[0], logs
        run.requeue_kr(state, run.Store("kr"), logs.append)  # once only
        assert len(state["retry"]) == 1 and len(logs) == 1
        store, calls = {}, []
        _run_dart(state, {"20261224000137": _zip(SHINIL_MAJOR)}, store, calls, {})
        assert store["20261224000137"]["rate"] == 8.75 and calls.count("document.xml") == 1 and state["retry"] == []
    finally:
        run.DATA, run.KEEP_DAYS = old_data


def test_resample_us_saves_form4_once():
    # SEC originals for 단가 0 / 이상치 reports, e.g. 0001225208-26-008537 LMT (filer CIK 936468)
    import tempfile
    import run
    d = tempfile.mkdtemp()
    listing = os.path.join(d, "resample.txt")
    with open(listing, "w", encoding="utf-8") as f:
        f.write("20261126000250 삼성전자\n0001225208-26-008537 936468 LMT\n0002039852-26-000130 1295401 TBBK\n"
                "0001749723-26-000141 1124460\n0001437749-26-030422\n0001214659-26-014382 1753672 TWST\n")
    os.makedirs(os.path.join(d, "debug"))
    open(os.path.join(d, "debug", "us_0002039852-26-000130.txt"), "w").close()
    calls, logs = [], []

    def fetch(cik, acc):
        calls.append((cik, acc))
        return FORM4.encode() if acc == "0001225208-26-008537" else None  # EDGAR 403 -> None
    run.resample_us(d, listing, fetch, logs.append)
    assert [c[0] for c in calls] == ["936468", "1124460", "1753672"], calls
    with open(os.path.join(d, "debug", "us_0001225208-26-008537.txt"), encoding="utf-8") as f:
        assert parse_form4(f.read())["buyQ"] == 10000
    assert not os.path.exists(os.path.join(d, "debug", "us_0001749723-26-000141.txt"))
    assert any("0001749723-26-000141" in x for x in logs), logs

    def down(cik, acc):
        raise TimeoutError()
    run.resample_us(d, listing, down, logs.append)
    assert sum("실패" in x for x in logs) == 1 and "0001749723-26-000141" in logs[-1], logs  # stops at the first error


def _list_dart(rows_by_type, calls):
    """OpenDART list.json stand-in: newest-first pages of 100 from rows_by_type, bounded by bgn_de."""
    import json
    import urllib.parse as up

    def get(url, headers=None, timeout=40, tries=3):
        name, q = url.split("/api/")[1].split("?")
        q = {k: v[0] for k, v in up.parse_qs(q).items()}
        calls.append((name, q))
        if name != "list.json":
            return json.dumps({"status": "013"}).encode()
        rows = [r for r in rows_by_type.get(q["pblntf_ty"], []) if q["bgn_de"] <= r["rcept_dt"] <= q["end_de"]]
        rows.sort(key=lambda r: r["rcept_no"], reverse=True)
        n = int(q["page_no"])
        return json.dumps({"status": "000", "total_page": -(-len(rows) // 100) or 1, "list": rows[(n - 1) * 100:n * 100]}).encode()
    return get


def _collect_listing(state, rows_by_type, day):
    import datetime as dt
    import dart
    from common import KST
    calls, store = [], {}
    old = dart.get, dart.now_kst, os.environ.get("DART_API_KEY"), dart.time.sleep
    dart.get, dart.now_kst = _list_dart(rows_by_type, calls), lambda: dt.datetime(*day, 12, 0, tzinfo=KST)
    dart.time.sleep = lambda s: None
    os.environ["DART_API_KEY"] = "test"
    try:
        dart.collect(state, lambda ev: store.__setitem__(ev["id"], ev), 100, lambda m: None)
    finally:
        dart.get, dart.now_kst, _, dart.time.sleep = old
        os.environ.pop("DART_API_KEY") if old[2] is None else os.environ.__setitem__("DART_API_KEY", old[2])
    return store, calls


def _filing(no, name, ty="Y"):
    return {"rcept_no": no, "rcept_dt": no[:8], "corp_code": "00126380", "corp_name": "가나다", "stock_code": "005930",
            "corp_cls": ty, "flr_nm": "가나다", "report_nm": name}


def test_gap_longer_than_two_days_is_caught_up():
    # 2026-12-03 and 12-04 had no KR filing at all: runs had stopped, and later runs only listed the last 2 days
    import dart
    gone = _filing("20261203000100", "주식등의대량보유상황보고서(일반)")
    today = _filing("20261208000100", "주식등의대량보유상황보고서(일반)")
    state = {"backfilled": True, "deep": dart.DEPTH, "scanned": "2026-12-02", "requeued_buyback": 1,
             "seen": {today["rcept_no"]: "20261208"}, "pending": []}
    store, _ = _collect_listing(state, {"D": [gone, today]}, (2026, 12, 8))
    assert list(store) == [gone["rcept_no"]] and state["scanned"] == "2026-12-08", (store, state)
    _, calls = _collect_listing(state, {"D": [gone, today]}, (2026, 12, 8))
    assert {q["bgn_de"] for n, q in calls if n == "list.json"} == {"20261206"}  # caught up: back to 2 days


def test_scanned_not_moved_when_listing_fails():
    import dart
    state = {"backfilled": True, "deep": dart.DEPTH, "scanned": "2026-12-02", "requeued_buyback": 1, "seen": {}, "pending": []}
    real = dart.scan
    dart.scan = lambda *a, **k: (_ for _ in ()).throw(dart.RateLimited())
    try:
        _collect_listing(state, {}, (2026, 12, 8))
    finally:
        dart.scan = real
    assert state["scanned"] == "2026-12-02"


def test_buyback_reports_are_read():
    import dart
    k = lambda nm: dart.kind_of({"report_nm": nm, "corp_cls": "Y"})
    assert k("주요사항보고서(자기주식취득결정)") == "buyback"
    assert k("주요사항보고서(자기주식처분결정)") is None and k("주요사항보고서(자기주식취득신탁계약체결결정)") is None
    assert k("[기재정정]주요사항보고서(자기주식취득결정)") is None
    # listed before the fix and marked seen without being stored: read once more
    old = _filing("20261120000500", "주요사항보고서(자기주식취득결정)")
    state = {"backfilled": True, "deep": dart.DEPTH, "seen": {old["rcept_no"]: "20261120"}, "pending": []}
    store, _ = _collect_listing(state, {"B": [old]}, (2026, 12, 8))
    assert store[old["rcept_no"]]["t"] == "buyback" and state["requeued_buyback"] == 1
    store, _ = _collect_listing(state, {"B": [old]}, (2026, 12, 8))
    assert store == {}


# 자기주식 취득 결정 표, 원문 그대로 (debug/kb_, 12-27 받음; WIDTH·HEIGHT 속성만 뺌). tsstkAqDecsn에는 이 번호의 행이 없고
# 같은 회사의 다른 번호(정정본으로 보임)만 있었음 -> 정정본 대신 그 보고서 원문의 양식 코드(ACODE·AUNIT)로 읽음
ONTIDE_20261118000345 = """
<TR ACOPY="N" ADELETE="N" HEIGHT="30">
<TD ROWSPAN="2" COLSPAN="2" VALIGN="MIDDLE" AUPDATECONT="N" ENG="1. Number of shares to be acquired (shrs.)">1. 취득예정주식(주)</TD>
<TD ALIGN="CENTER" AUPDATECONT="N" ENG="Common stock">보통주식</TD>
<TE COLSPAN="3" ALIGN="RIGHT" ACODE="ACQ_OSTK">-</TE>
</TR>
<TR ACOPY="N" ADELETE="N" HEIGHT="30">
<TD ALIGN="CENTER" AUPDATECONT="N" ENG="Different classes of stocks">기타주식</TD>
<TE COLSPAN="3" ALIGN="RIGHT" ACODE="ACQ_ESTK">2,087,682</TE>
</TR>
<TR ACOPY="N" ADELETE="N" HEIGHT="30">
<TD ROWSPAN="2" COLSPAN="2" VALIGN="MIDDLE" AUPDATECONT="N" ENG="2. Estimated acquisition amount (KRW)">2. 취득예정금액(원)</TD>
<TD ALIGN="CENTER" AUPDATECONT="N" ENG="Common stock">보통주식</TD>
<TE COLSPAN="3" ALIGN="RIGHT" ACODE="ACQ_OSTK_PRC">-</TE>
</TR>
<TR ACOPY="N" ADELETE="N" HEIGHT="30">
<TD ALIGN="CENTER" AUPDATECONT="N" ENG="Different classes of stocks">기타주식</TD>
<TE COLSPAN="3" ALIGN="RIGHT" ACODE="ACQ_ESTK_PRC">4,280,327,389</TE>
</TR>
<TR ACOPY="N" ADELETE="N" HEIGHT="30">
<TD ROWSPAN="2" COLSPAN="2" VALIGN="MIDDLE" AUPDATECONT="N" ENG="3. Scheduled acquisition period">3. 취득예상기간</TD>
<TD ALIGN="CENTER" AUPDATECONT="N" ENG="Start date">시작일</TD>
<TU COLSPAN="3" ALIGN="CENTER" AUNIT="ACQ_BGN" AUNITVALUE="20261118">2026년 11월 18일</TU>
</TR>
<TR ACOPY="N" ADELETE="N" HEIGHT="30">
<TD ALIGN="CENTER" AUPDATECONT="N" ENG="End date">종료일</TD>
<TU COLSPAN="3" ALIGN="CENTER" AUNIT="ACQ_END" AUNITVALUE="20261118">2026년 11월 18일</TU>
</TR>
<TR ACOPY="N" ADELETE="N" HEIGHT="30">
<TD COLSPAN="3" AUPDATECONT="N" ENG="6. Acquisition method">6. 취득방법</TD>
<TE COLSPAN="3" ACODE="ACQ_MTH" VALIGN="MIDDLE">장외 직접 매수</TE>
</TR>
"""
# 매커스 20261105000118 (API에는 20261105000183만): 보통주식 칸
MAKUS_20261105000118 = ('<TE COLSPAN="3" ALIGN="RIGHT" ACODE="ACQ_OSTK_PRC">9,760,000,000</TE>'
                        '<TE COLSPAN="3" ALIGN="RIGHT" ACODE="ACQ_ESTK_PRC">-</TE>'
                        '<TU COLSPAN="3" ALIGN="CENTER" AUNIT="ACQ_BGN" AUNITVALUE="20261106">2026년 11월 06일</TU>'
                        '<TU COLSPAN="3" ALIGN="CENTER" AUNIT="ACQ_END" AUNITVALUE="20270204">2027년 02월 04일</TU>'
                        '<TE COLSPAN="3" ACODE="ACQ_MTH" VALIGN="MIDDLE">코스닥시장을 통한 장내 직접취득</TE>')


def test_buyback_amount_from_its_own_document():
    import dart
    assert dart.parse_buyback(ONTIDE_20261118000345) == {
        "amt": 4280327389.0, "from": "2026년 11월 18일", "to": "2026년 11월 18일", "how": "장외 직접 매수"}
    assert dart.parse_buyback(MAKUS_20261105000118)["amt"] == 9760000000.0
    assert dart.parse_buyback("<DOCUMENT>자기주식 취득 결정</DOCUMENT>") == {}


def test_buyback_without_api_row_reads_the_document():
    import io
    import zipfile
    import dart
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("doc.xml", MAKUS_20261105000118)

    class D:
        calls = []

        def call(self, name, **p):
            self.calls.append(name)
            if name == "document.xml":
                return buf.getvalue()
            return {"list": [{"rcept_no": "20261105000183", "aqpln_prc_ostk": "9,760,000,000", "aq_mth": "다른 번호"}]}

    item = {"rcept_no": "20261105000118", "rcept_dt": "20261105", "corp_code": "00596677", "corp_name": "매커스",
            "stock_code": "093520", "corp_cls": "K", "flr_nm": "매커스"}
    ev = dart.build_buyback(D(), item, "2026-12-28T04:40")
    assert (ev["amt"], ev["from"], ev["to"], ev["how"]) == (
        9760000000.0, "2026년 11월 06일", "2027년 02월 04일", "코스닥시장을 통한 장내 직접취득"), ev
    assert D.calls == ["tsstkAqDecsn.json", "document.xml"]
    D.calls.clear()  # the API has the row: no document read (케이옥션 무상수증 amt 0 stays 0)
    item = dict(item, rcept_no="20261105000183")
    assert dart.build_buyback(D(), item, "2026-12-28T04:40")["how"] == "다른 번호" and D.calls == ["tsstkAqDecsn.json"]


def test_stored_zero_buybacks_reread_from_debug():
    import json
    import tempfile
    import run
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "events", "kr"))
    os.makedirs(os.path.join(d, "debug"))
    base = {"mk": "kr", "t": "buyback", "date": "2026-11-18", "seen": "2026-12-25T18:50", "cls": "코스피", "amt": 0.0}
    ont = dict(base, id="20261118000345", co="온타이드", who="온타이드", **{"from": "", "to": "", "how": ""})
    gift = dict(base, id="20261118000999", co="케이옥션", who="케이옥션", how="무상수증", **{"from": "2027년 01월 04일", "to": ""})
    with open(os.path.join(d, "events", "kr", "2026-11-18.json"), "w") as f:
        json.dump([ont, gift], f)
    with open(os.path.join(d, "debug", "kb_20261118000345.xml"), "w", encoding="utf-8") as f:
        f.write(ONTIDE_20261118000345)
    old_data, run.DATA, run.KEEP_DAYS = (run.DATA, run.KEEP_DAYS), d, NO_PRUNE
    try:
        store, logs = run.Store("kr"), []
        assert run.reread_kb(d, store, logs.append) == 1
        store.flush()
        assert run.reread_kb(d, run.Store("kr"), logs.append) == 0
    finally:
        run.DATA, run.KEEP_DAYS = old_data
    with open(os.path.join(d, "events", "kr", "2026-11-18.json"), encoding="utf-8") as f:
        got = {e["id"]: e for e in json.load(f)}
    assert got[ont["id"]] == dict(ont, amt=4280327389.0, how="장외 직접 매수", **{"from": "2026년 11월 18일", "to": "2026년 11월 18일"})
    assert got[gift["id"]] == gift


def test_subsidiary_notices_are_not_the_holding_company_own():
    # 2026-10-28 SK스퀘어 20261028800051 '자기주식취득결정' (exchange list, no tsstkAqDecsn record, amt 0) came the same
    # day as SK하이닉스 20261028000014 주요사항보고서 (20조원); 현대지에프홀딩스 800324 = 현대그린푸드 000166 (11-03)
    import dart
    k = lambda nm: dart.kind_of({"report_nm": nm, "corp_cls": "Y"})
    assert k("자기주식취득결정(자회사의 주요경영사항)") is None and k("자기주식취득결정") is None
    assert k("최대주주변경(자회사의 주요경영사항)") is None
    assert k("최대주주변경") == "control" and k("최대주주변경(최대주주 변경을 수반하는 주식담보제공계약 체결)") == "control"


def test_stored_exchange_buybacks_are_dropped():
    import json
    import tempfile
    import run
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "events", "kr"))
    base = {"mk": "kr", "date": "2026-10-28", "seen": "2026-12-25T18:50", "cls": "코스피"}
    sub = dict(base, id="20261028800051", t="buyback", co="SK스퀘어", who="SK스퀘어", amt=0.0, **{"from": "", "to": "", "how": ""})
    own = dict(base, id="20261028000014", t="buyback", co="SK하이닉스", who="SK하이닉스", amt=20007720000000.0, how="장내매수")
    ctl = dict(base, id="20261028800611", t="control", co="금호에이치티", who="금호에이치티")
    with open(os.path.join(d, "events", "kr", "2026-10-28.json"), "w") as f:
        json.dump([own, sub, ctl], f)
    old_data, run.DATA, run.KEEP_DAYS = (run.DATA, run.KEEP_DAYS), d, NO_PRUNE
    try:
        store, logs = run.Store("kr"), []
        assert run.drop_exchange_buybacks(store, logs.append) == 1
        store.flush()
        assert run.drop_exchange_buybacks(run.Store("kr"), logs.append) == 0
    finally:
        run.DATA, run.KEEP_DAYS = old_data
    with open(os.path.join(d, "events", "kr", "2026-10-28.json"), encoding="utf-8") as f:
        assert [e["id"] for e in json.load(f)] == [own["id"], ctl["id"]]
    assert logs == ["KR: 거래소 목록의 자기주식취득결정(자회사 공시) 1건 뺌"], logs


def test_blocked_edgar_reads_are_retried():
    import sec
    urls = []

    class Blocked(sec.Sec):
        up = False

        def get(self, url):
            urls.append(url)
            return FORM4.encode() if self.up and url.endswith(".txt") else None  # 403 -> None
    item = {"acc": "0001225208-26-008537", "cik": "936468", "date": "2026-12-08"}
    state, store = {"pending": [dict(item)]}, {}
    old = sec.Sec, os.environ.get("SEC_USER_AGENT"), sec.time.sleep
    sec.Sec, sec.time.sleep = Blocked, lambda s: None
    os.environ["SEC_USER_AGENT"] = "test"
    try:
        sec.collect(state, lambda ev: store.__setitem__(ev["id"], ev), 5, lambda m: None)
        assert item["acc"] not in state["seen"] and [p["acc"] for p in state["pending"]] == [item["acc"]], state
        assert sum(u.endswith(".txt") for u in urls) == 1  # once per run, not four times in a row
        Blocked.up = True
        sec.collect(state, lambda ev: store.__setitem__(ev["id"], ev), 5, lambda m: None)
    finally:
        sec.Sec, _, sec.time.sleep = old
        os.environ.pop("SEC_USER_AGENT") if old[1] is None else os.environ.__setitem__("SEC_USER_AGENT", old[1])
    assert item["acc"] in store and state["pending"] == []


def test_feed_keeps_rare_kinds():
    # /feed/?t=buyback picked from the 150 newest rows, so a busy day of 소유보고 pushed every 자사주 row out
    import tempfile
    import build
    ev = lambda i, t: {"id": f"202612080{i:05d}", "mk": "kr", "t": t, "date": "2026-12-08", "seen": "", "code": "005930",
                       "co": "가나다", "corp": "1", "cls": "코스피", "who": "김", "buyQ": 1, "buyAmt": 1e8, "sellQ": 0, "sellAmt": 0,
                       "role": "", "rate": 0, "rateChg": 0, "px": [], "other": [], "parsed": True, "amt": 1e9}
    evs = [ev(1, "buyback"), ev(2, "control")] + [ev(i, "trade") for i in range(10, 400)]
    s = build.build_market("kr", evs, tempfile.mkdtemp())
    assert len(s["feed"]) == 150 and all(r["kind"] == "buy" for r in s["feed"])
    assert [r["kind"] for r in s["feedBy"]["buyback"]] == ["buyback"] and len(s["feedBy"]["control"]) == 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
