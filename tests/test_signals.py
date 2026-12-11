from datetime import date

import pytest

from valuehunter.signals import (accounting_flags, filing_events, form4_url, insider_summary, parse_form4,
                                 trend)

FORM4 = """<?xml version="1.0"?><ownershipDocument>
<aff10b5One>0</aff10b5One>
<reportingOwner><reportingOwnerId><rptOwnerName>Doe Jane</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>0</isDirector><isOfficer>1</isOfficer><officerTitle>CEO</officerTitle>
</reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable>
<nonDerivativeTransaction><transactionDate><value>2026-11-05</value></transactionDate>
<transactionCoding><transactionCode>P</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>10000</value></transactionShares>
<transactionPricePerShare><value>12.5</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction>
<nonDerivativeTransaction><transactionDate><value>2026-11-06</value></transactionDate>
<transactionCoding><transactionCode>M</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>500</value></transactionShares>
<transactionPricePerShare><value>1</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction>
</nonDerivativeTable></ownershipDocument>"""


def test_form4_keeps_open_market_trades_only():
    t = parse_form4(FORM4)
    assert len(t) == 1 and t[0]["code"] == "P" and t[0]["value"] == 125000 and t[0]["title"] == "CEO"
    assert parse_form4("not xml") == []


def test_insider_summary_spots_cluster_buying():
    trades = [{"code": "P", "value": 30000, "name": "A", "date": "2026-11-01", "plan": False},
              {"code": "P", "value": 40000, "name": "B", "date": "2026-11-02", "plan": False},
              {"code": "S", "value": 90000, "name": "C", "date": "2026-11-03", "plan": True}]
    s = insider_summary(trades)
    assert s["cluster_buy"] and s["buyers"] == 2 and s["planned_sell_value"] == 90000 and not s["big_buy"]


def test_form4_url_points_at_raw_xml():
    f = {"accessionNumber": "0001-26-000001", "primaryDocument": "xslF345X05/wk-form4_1.xml"}
    assert form4_url(320193, f) == "https://www.sec.gov/Archives/edgar/data/320193/000126000001/wk-form4_1.xml"


def test_filing_events_translate_items_and_forms():
    filings = [{"form": "8-K", "filingDate": "2026-12-01", "accessionNumber": "1-1", "primaryDocument": "a.htm",
                "items": "4.02,9.01"},
               {"form": "SC 13D", "filingDate": "2026-11-20", "accessionNumber": "1-2", "primaryDocument": "b.htm"},
               {"form": "8-K", "filingDate": "2026-01-01", "accessionNumber": "1-3", "primaryDocument": "c.htm",
                "items": "4.01"}]
    ev = filing_events(1, filings, date(2026, 12, 10))
    assert [e["severity"] for e in ev] == ["red", "notable"]
    assert "restatement" in ev[0]["text"] and ev[0]["url"].endswith("/11/a.htm")


def test_accounting_flags_catch_accruals_and_dilution(company):
    f = company(years={2024: {"diluted_shares_avg": 100}, 2025: {"diluted_shares_avg": 120, "ocf": -50}})
    a = accounting_flags(f)
    assert a["dilution"] == pytest.approx(0.2)
    assert a["accruals"] > 0.10 and len(a["flags"]) >= 2


def test_trend_measures_momentum_drawdown_and_knife():
    days = [f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(300)]
    up = [(d, 100 * 1.001 ** i) for i, d in enumerate(days)]
    t = trend(up)
    assert t["ret_12m"] > 0.2 and t["max_drawdown"] == pytest.approx(0.0) and not t["falling_knife"]
    crash = up[:-70] + [(d, up[-71][1] * 0.993 ** (i + 1)) for i, (d, _) in enumerate(up[-70:])]
    k = trend(crash)
    assert k["falling_knife"] and k["max_drawdown"] < -0.3
    assert trend(up[:30]) is None
    assert trend(up, bench=up)["beta"] == pytest.approx(1.0)


def test_trend_flags_downtrend_and_turn():
    from valuehunter.signals import trend
    falling = [(f"d{i:03d}", 100 - i * 0.2) for i in range(260)]
    t = trend(falling)
    assert t["downtrend"] is True and t["turned"] is False
    rebound = falling[:-20] + [(f"r{i:03d}", 60 + i * 1.5) for i in range(20)]
    assert trend(rebound)["turned"] is True


def test_short_history_has_no_trend_gate():
    from valuehunter.signals import trend
    t = trend([(f"d{i:03d}", 10.0 + i * 0.01) for i in range(120)])
    assert t["ma200"] is None and t["downtrend"] is None and t["ma50"] is not None


def test_a_short_bounce_is_not_a_turn():
    from valuehunter.signals import trend
    falling = [(f"d{i:03d}", 100 - i * 0.2) for i in range(260)]
    bounce = falling[:-8] + [(f"b{i}", 50 + i * 0.9) for i in range(8)]   # back above the 50-day, not the 200-day
    t = trend(bounce)
    assert t["downtrend"] is True and t["turned"] is False
