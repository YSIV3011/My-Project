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


def test_books_buy_monthly_and_hold_each_pick_for_twelve_months():
    from valuehunter.daily import track_books
    h: dict = {}
    magic = [{"ticker": f"M{i}", "price": 10.0} for i in range(1, 8)]
    d1 = review([dict(idea(t), rank_score=s) for t, s in
                 [("A", 90), ("B", 80), ("C", 70), ("D", 60), ("E", 50), ("F", 40), ("G", 30)]], spy=500)
    d1["plan"] = {"watch": [{"ticker": "B"}], "held_back": [{"ticker": "C"}]}
    d1["magic_formula"] = magic
    track_books(h, d1, "2026-12-10", prices={})
    assert set(h["books"]["ours"]) == {"A", "D", "E", "F", "G"}
    assert set(h["books"]["magic"]) == {"M1", "M2", "M3", "M4", "M5"}
    assert h["books"]["ours"]["A"]["first_price"] == 10.0 and h["books"]["ours"]["A"]["first_spy"] == 500

    d2 = review([dict(idea("H", price=10.0), rank_score=99)], spy=510)        # same month: no new buys
    d2["plan"], d2["magic_formula"] = {}, [{"ticker": "M9", "price": 10.0}]
    track_books(h, d2, "2026-12-11", prices={"G": 12.0, "M1": 11.0})
    ours = h["books"]["ours"]
    assert "H" not in ours and "M9" not in h["books"]["magic"]
    assert ours["G"]["status"] == "active" and ours["G"]["last_price"] == 12.0 and ours["G"]["last_spy"] == 510
    assert h["books"]["magic"]["M1"]["last_price"] == 11.0

    d3 = review([dict(idea("H", price=10.0), rank_score=99)], spy=520)        # a new month: buy again
    d3["plan"], d3["magic_formula"] = {}, magic
    track_books(h, d3, "2027-01-05", prices={})
    assert ours["H"]["first_date"] == "2027-01-05"
    assert {"M6", "M7"} <= set(h["books"]["magic"])                         # held names are not bought twice

    d4 = review([], spy=600)
    d4["plan"], d4["magic_formula"] = {}, []
    track_books(h, d4, "2027-12-11", prices={"A": 13.0})
    assert ours["A"]["status"] == "closed" and ours["A"]["last_price"] == 13.0   # sold after twelve months
    assert ours["H"]["status"] == "active"
    sc = scorecard(h)
    assert sc["books"]["ours"]["picks"] == 6 and sc["books"]["magic"]["picks"] == 7


def test_method_log_is_dated_and_sourced():
    from datetime import date
    from valuehunter.method_log import METHOD_LOG
    assert len(METHOD_LOG) >= 7
    for e in METHOD_LOG:
        assert set(e) == {"date", "change", "why", "source"} and all(e.values())
        date.fromisoformat(e["date"])
    text = " ".join(e["change"].lower() for e in METHOD_LOG)
    for word in ("sector", "trend", "special dividend", "uncertainty", "research", "published methods", "withholding"):
        assert word in text


def test_finalize_publishes_the_method_log(tmp_path):
    r = review([idea("AAA")])
    finalize(r, tmp_path, P, today="2026-12-10")
    assert r["method_log"] and r["method_log"][0]["date"]


def test_finalize_writes_one_line_and_what_would_change_for_every_stock(tmp_path):
    falling = dict(idea("FAL"), signals={"trend": {"ma50": 11.0, "ma200": 14.0, "downtrend": True, "turned": False}})
    r = review([idea("AAA"), falling], positions=[{"ticker": "HLD", "price": 100, "action": "HOLD", "weight": 0.1,
                                                    "valuation": {"base": 120, "margin_of_safety": 1 / 6}}])
    finalize(r, tmp_path, P, today="2026-12-10")
    by = {i["ticker"]: i for i in r["opportunities"] + r["portfolio"]["positions"]}
    assert by["FAL"]["one_line"].startswith("Watch:") and by["FAL"]["gate"]["kind"] == "watch"
    assert by["AAA"]["one_line"].startswith("Buy candidate:") and by["AAA"]["would_change"]
    assert by["HLD"]["one_line"].startswith("Hold:")


def test_a_day_without_a_screen_neither_drops_nor_resets_ideas():
    from valuehunter.daily import track_books
    h = {}
    for day, px, screened in (("2026-12-01", 10.0, True), ("2026-12-02", 6.0, True),
                              ("2026-12-03", 6.0, False), ("2026-12-04", 6.1, True)):
        r = review([idea("AAA", price=px)])
        if not screened:
            r["opportunities"] = None
        ch = changes(r, h, day)
        if not screened:
            assert not [c for c in ch if c["kind"] in ("dropped_idea", "new_idea")]
        if day == "2026-12-04":
            assert not [c for c in ch if c["kind"] == "new_idea"]
        record(h, r, day)
        track_books(h, r, day)
    rec = h["ideas"]["AAA"]
    assert rec["first_date"] == "2026-12-01" and rec["first_price"] == 10.0
    assert h["books"]["ours"]["AAA"]["first_price"] == 10.0


def test_an_idea_flagged_again_keeps_its_earlier_loss_in_the_track_record():
    h = {}
    record(h, review([idea("AAA", price=10.0)]), "2026-12-01")
    record(h, review([idea("AAA", price=7.0)]), "2026-12-02")
    record(h, review([]), "2026-12-03")                       # dropped
    record(h, review([idea("AAA", price=6.0)]), "2026-12-04")  # flagged again
    record(h, review([idea("AAA", price=6.6)]), "2026-12-05")
    rows = sorted((r["from"], r["return"]) for r in scorecard(h)["rows"] if r["ticker"] == "AAA")
    assert rows == [("2026-12-01", pytest.approx(-0.3)), ("2026-12-04", pytest.approx(0.1))]


def test_a_corrupt_history_file_starts_fresh_instead_of_crashing(tmp_path):
    (tmp_path / "history.json").write_text("null")
    finalize(review([idea("AAA")]), tmp_path, PROFILES["aggressive"], today="2026-12-10")
    (tmp_path / "history.json").write_text("{not json")
    finalize(review([idea("AAA")]), tmp_path, PROFILES["aggressive"], today="2026-12-11")


def _held(t="HELD", price=12.6, band="medium"):
    return {"ticker": t, "price": price, "weight": 0.15, "value": 150, "action": "SELL", "reasons": ["old"],
            "warnings": ["Red flag from filings"], "sic": 3577, "sector": "Information Technology",
            "uncertainty": {"band": band},
            "valuation": {"base": 10.0, "bear": 9.0, "bull": 20.0, "margin_of_safety": -0.26, "upside": -0.206,
                          "downside": 0.286, "reward_risk": None, "expected_upside": 0.0, "implied_return": 0.07},
            "metrics": {"fscore": 6, "altman_z": 3.5, "owner_earnings": 100.0, "market_cap": 50e9}}


def test_holdings_are_judged_again_once_their_uncertainty_is_known(tmp_path):
    r = review([], positions=[_held(band="medium")])            # 26% above value: under medium's 35%
    finalize(r, tmp_path, PROFILES["aggressive"], today="2026-12-10")
    pos = r["portfolio"]["positions"][0]
    assert pos["action"] == "TRIM"
    assert "Red flag from filings" in pos["warnings"]


def test_moves_need_the_same_proposal_on_two_reviews(tmp_path):
    P_ = PROFILES["aggressive"]
    r1 = review([], positions=[_held(band="low")])
    finalize(r1, tmp_path, P_, today="2026-12-10")                # first review ever: no gate
    assert [m["ticker"] for m in r1["plan"]["moves"]] == ["HELD"]
    r2 = review([], positions=[_held(band="low")])
    finalize(r2, tmp_path, P_, today="2026-12-11")                # same proposal again: confirmed
    assert [m["ticker"] for m in r2["plan"]["moves"]] == ["HELD"]
    r3 = review([], positions=[_held(band="low", price=9.0)])     # the call changed: nothing to do
    r3["portfolio"]["positions"][0]["action"] = "HOLD"
    finalize(r3, tmp_path, P_, today="2026-12-12")
    r4 = review([], positions=[_held(band="low")])                # sell proposed again after a gap: wait
    finalize(r4, tmp_path, P_, today="2026-12-13")
    assert r4["plan"]["moves"] == [] and [m["ticker"] for m in r4["plan"]["pending"]] == ["HELD"]


def test_a_holding_that_fell_20pct_since_its_news_check_is_rechecked_before_adding():
    from valuehunter.plan import make_plan
    h = {"days": {"2026-12-08": {"positions": {"DROP": {"price": 20.0}}, "ideas": {}}}}
    pos = {**_held("DROP", price=15.0), "action": "ADD", "weight": 0.05,
           "valuation": {**_held()["valuation"], "base": 30.0, "margin_of_safety": 0.5, "expected_upside": 0.8}}
    r = review([], positions=[pos])
    led = {"DROP": {"verdict": "ok", "notes": [], "checked": "2026-12-08"}}
    apply_ledger(r, led, "2026-12-10", h)
    p = r["portfolio"]["positions"][0]
    assert p["research_due"] is True and p["fell_since_check"] == pytest.approx(-0.25)
    plan = make_plan(r["portfolio"], [], PROFILES["aggressive"])
    assert not plan["moves"]
    assert any(x["ticker"] == "DROP" and "25%" in x["reason"] for x in plan["held_back"])


def test_history_from_before_the_two_review_rule_makes_every_move_wait_once(tmp_path):
    import json
    (tmp_path / "history.json").write_text(json.dumps({"days": {"2026-12-10": {"positions": {}, "ideas": {}}}}))
    r = review([], positions=[_held(band="low")])
    finalize(r, tmp_path, PROFILES["aggressive"], today="2026-12-11")
    assert r["plan"]["moves"] == [] and [m["ticker"] for m in r["plan"]["pending"]] == ["HELD"]
