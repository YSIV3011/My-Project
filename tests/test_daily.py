import pytest

from valuehunter.config import PROFILES
from valuehunter.daily import apply_ledger, changes, finalize, record, research_queue, scorecard, update_ledger

P = PROFILES["aggressive"]


def idea(t, price=10.0, base=20.0):
    return {"ticker": t, "name": t + " Inc", "price": price, "mos": 1 - price / base, "score": 50,
            "valuation": {"base": base, "bear": 8.0, "bull": 25.0, "downside": 0.2, "upside": base / price - 1,
                          "expected_upside": 0.8, "implied_return": 0.2}, "metrics": {}}


def review(ideas, positions=(), spy=500.0):
    return {"opportunities": [dict(i) for i in ideas], "benchmark": {"price": spy},
            "portfolio": {"total_value": 1000, "cash_weight": 0.1, "positions": [dict(p) for p in positions]}}


def test_ledger_keeps_dated_notes_and_verdict_history():
    led = update_ledger({}, {"aaa": {"verdict": "caution", "notes": ["guidance cut"]}}, "2026-12-10")
    led = update_ledger(led, {"AAA": {"verdict": "ok", "notes": ["guidance cut", "insider buying"]}}, "2026-12-11")
    rec = led["AAA"]
    assert rec["verdict"] == "ok" and [n["text"] for n in rec["notes"]] == ["insider buying", "guidance cut"]
    assert [h["verdict"] for h in rec["verdict_history"]] == ["caution", "ok"] and rec["checked"] == "2026-12-11"


def test_apply_ledger_sets_aside_and_flags_stale_research():
    r = review([idea("AAA"), idea("BBB"), idea("CCC")])
    led = {"AAA": {"verdict": "set_aside", "notes": [{"date": "2026-12-01", "text": "spin-off"}], "checked": "2026-12-01"},
           "BBB": {"verdict": "ok", "notes": [], "checked": "2026-12-09"}}
    apply_ledger(r, led, "2026-12-10")
    assert [o["ticker"] for o in r["opportunities"]] == ["BBB", "CCC"] and r["set_aside"][0]["ticker"] == "AAA"
    assert research_queue(r) == ["CCC"]                   # BBB checked yesterday, CCC never


def test_changes_and_scorecard_over_two_days():
    h: dict = {}
    d1 = review([idea("AAA"), idea("BBB")], positions=[{"ticker": "HLD", "price": 100, "action": "HOLD",
                                                         "valuation": {"base": 120}}], spy=500)
    assert changes(d1, h, "2026-12-10")[0]["kind"] == "first"
    record(h, d1, "2026-12-10")
    d2 = review([idea("AAA", price=12), idea("CCC")], positions=[{"ticker": "HLD", "price": 90, "action": "TRIM",
                                                                   "valuation": {"base": 95}}], spy=510)
    kinds = {(c["kind"], c.get("ticker")) for c in changes(d2, h, "2026-12-11")}
    assert {("new_idea", "CCC"), ("dropped_idea", "BBB"), ("verdict", "HLD"), ("move", "AAA"), ("move", "HLD")} <= kinds
    record(h, d2, "2026-12-11")
    sc = scorecard(h)
    by = {r["ticker"]: r for r in sc["rows"]}
    assert by["AAA"]["return"] == pytest.approx(0.2) and by["AAA"]["spy"] == pytest.approx(0.02) and by["AAA"]["beat"]
    assert by["BBB"]["status"] == "dropped" and sc["ideas"] == 3


def test_idea_set_aside_on_its_first_day_never_enters_the_track_record(tmp_path):
    r = review([idea("AAA")])
    finalize(r, tmp_path, P, today="2026-12-10")
    (tmp_path / "research.json").write_text('{"AAA": {"verdict": "set_aside", "notes": [], "checked": "2026-12-10"}}')
    r2 = review([idea("AAA")])
    finalize(r2, tmp_path, P, today="2026-12-10")
    assert r2["scorecard"] is None and r2["set_aside"][0]["ticker"] == "AAA"
