import pytest

from valuehunter.config import PROFILES
from valuehunter.plan import conviction, make_plan, suggested_weight, target_weight

P = PROFILES["aggressive"]


def item(base=20.0, bear=14.0, bull=26.0, price=10.0, **kw):
    v = {"base": base, "bear": bear, "bull": bull, "downside": max(0, 1 - bear / price), "upside": base / price - 1,
         "expected_upside": (0.25 * bear + 0.5 * base + 0.25 * bull) / price - 1, "implied_return": 0.18}
    return {"ticker": kw.pop("ticker", "X"), "price": price, "valuation": v, "metrics": {"fscore": 6, "altman_z": 3.5},
            **kw}


def test_size_comes_from_the_bear_case_and_conviction():
    assert suggested_weight(item(bear=14), P) == pytest.approx(P.max_position)        # no downside: full cap
    swingy = {"trend": {"volatility": 0.40}}                                            # stress 1.5 x 40% = 60%
    w = suggested_weight(item(bear=7, signals=swingy), P)
    assert w == pytest.approx(round(P.position_risk / 0.60 * 200) / 200)
    assert suggested_weight(item(bear=7, signals=swingy, research_verdict="caution"), P) < w
    assert suggested_weight(item(research_verdict="set_aside"), P) == 0
    assert suggested_weight(item(base=8, bear=6, bull=9), P) == 0                       # expensive: no buy


def test_conviction_rewards_insider_buying_and_punishes_red_flags():
    hi, _ = conviction(item(signals={"insider_cluster_buy": True}, metrics={"fscore": 8}))
    lo, why = conviction(item(signals={"red_flags": ["restatement"]}, metrics={"fscore": 2, "altman_z": 1.2}))
    assert hi > 1.0 > lo and any("red flag" in w for w in why)


def test_targets_for_each_verdict():
    assert target_weight({"action": "SELL", "weight": 0.2}, P) == 0
    assert target_weight({"action": "TRIM", "weight": 0.5, "price": 12, "valuation": {"base": 10}}, P) == 0.1
    assert target_weight({"action": "TRIM", "weight": 0.3, "price": 8, "valuation": {"base": 10}}, P) == 0.2
    assert target_weight({"action": "HOLD", "weight": 0.1}, P) == 0.1


def test_plan_funds_buys_from_sales_and_reports_before_after():
    pf = {"total_value": 10000, "cash_weight": 0.02, "positions": [
        {**item(base=8, bear=5, bull=9, price=10, ticker="OLD"), "action": "SELL", "weight": 0.5, "reasons": ["peaked"]},
        {**item(ticker="KEEP"), "action": "HOLD", "weight": 0.18, "reasons": ["fine"]}]}
    pf["positions"][0]["valuation"]["implied_return"] = 0.05
    opps = [item(ticker=f"N{i}", why=["cheap"], research_verdict="ok") for i in range(3)]
    opps.append(item(ticker="UNCHECKED", why=["cheap"]))
    plan = make_plan(pf, opps, P)
    sells = [m for m in plan["moves"] if m["move"] == "sell"]
    buys = [m for m in plan["moves"] if m["move"] == "buy"]
    assert sells[0]["ticker"] == "OLD" and sells[0]["amount"] == pytest.approx(-5000)
    assert len(buys) == 3 and sum(b["to"] for b in buys) <= 0.5 + 1e-9
    assert "UNCHECKED" not in {b["ticker"] for b in buys}
    assert plan["after"]["expected_return"] > plan["before"]["expected_return"]
    assert plan["after"]["largest_position"] <= P.max_position


def test_plan_note_reflects_the_owners_tax_position():
    from dataclasses import replace
    pf = {"total_value": 100000, "cash_weight": 0.02, "positions": [
        {**item(ticker="BIG"), "action": "HOLD", "weight": 0.98, "value": 98000, "reasons": ["fine"]}]}
    note = make_plan(pf, [], P)["note"]
    assert "no US tax" in note and "30%" in note and "estate tax" in note
    small = {**pf, "positions": [{**pf["positions"][0], "value": 20000}]}
    assert "estate tax" not in make_plan(small, [], P)["note"]
    assert "Mind taxes" in make_plan(small, [], replace(P, taxed_on_gains=True))["note"]


def test_sector_cap_blocks_buys_but_never_forces_sales():
    pf = {"total_value": 10000, "cash_weight": 0.5, "positions": [
        {**item(ticker="A"), "action": "HOLD", "weight": 0.20, "sector": "Information Technology", "reasons": ["ok"]},
        {**item(ticker="B"), "action": "HOLD", "weight": 0.20, "sector": "Information Technology", "reasons": ["ok"]}]}
    opps = [item(ticker="IT1", why=["cheap"], research_verdict="ok", sector="Information Technology"),
            item(ticker="EN1", why=["cheap"], research_verdict="ok", sector="Energy")]
    plan = make_plan(pf, opps, P)
    buys = {m["ticker"] for m in plan["moves"] if m["move"] == "buy"}
    assert "IT1" not in buys and "EN1" in buys
    assert any(h["ticker"] == "IT1" and "sector" in h["reason"] for h in plan["held_back"])
    assert not [m for m in plan["moves"] if m["move"] in ("sell", "trim")]


def test_plan_puts_falling_ideas_on_the_watch_list():
    pf = {"total_value": 10000, "cash_weight": 0.5, "positions": []}
    falling = item(ticker="FALL", why=["cheap"], research_verdict="ok",
                   signals={"trend": {"downtrend": True, "turned": False, "ma50": 9.5, "ma200": 12.0}})
    plan = make_plan(pf, [falling], P)
    assert not [m for m in plan["moves"] if m["move"] == "buy"]
    assert plan["watch"][0]["ticker"] == "FALL" and "200-day" in plan["watch"][0]["reason"]


def test_plan_holds_back_ideas_below_their_required_discount():
    pf = {"total_value": 10000, "cash_weight": 0.5, "positions": []}
    idea = item(ticker="UNC", why=["cheap"], research_verdict="ok", mos=0.32,
                uncertainty={"band": "high", "required": 0.40, "why": []})
    plan = make_plan(pf, [idea], P)
    assert not [m for m in plan["moves"] if m["move"] == "buy"]
    assert plan["held_back"][0]["ticker"] == "UNC" and "40%" in plan["held_back"][0]["reason"]


def test_a_new_idea_is_never_sized_above_the_position_cap():
    strong = item(bear=10, research_verdict="ok", signals={"insider_cluster_buy": True})
    strong["metrics"]["fscore"] = 9
    assert conviction(strong)[0] > 1
    assert suggested_weight(strong, P) <= P.max_position


def test_review_holdings_stay_out_of_the_plan_totals_and_cash_is_never_invented():
    pos = {**item(ticker="FUND"), "action": "REVIEW", "weight": 0.99, "value": 990}
    pf = {"total_value": 1000, "cash_weight": 0.01, "positions": [pos]}
    plan = make_plan(pf, [], P)
    assert plan["before"]["bear_case_loss"] == 0
    assert plan["after"]["cash"] == pytest.approx(0.01)


def test_stress_downside_is_the_worst_of_model_volatility_and_small_company_floor():
    from valuehunter.plan import stress_downside
    small = item(bear=9, market_cap=1e9, signals={"trend": {"volatility": 0.30}})
    assert stress_downside(small, P) == pytest.approx(0.45)                # 1.5 x 30% volatility
    calm_small = item(bear=9, market_cap=1e9)
    assert stress_downside(calm_small, P) == pytest.approx(0.35)          # small-company floor
    big = item(bear=9, market_cap=50e9)
    assert stress_downside(big, P) == pytest.approx(0.10)                 # the model's own bad case
    wild = item(bear=9, market_cap=1e9, signals={"trend": {"volatility": 0.90}})
    assert stress_downside(wild, P) == pytest.approx(0.80)                # capped


def test_size_uses_stress_and_small_companies_are_capped_at_12pct():
    small = item(bear=14, market_cap=1e9, research_verdict="ok")         # model sees no downside at all
    assert suggested_weight(small, P) <= 0.12
    big = item(bear=14, market_cap=50e9, research_verdict="ok")
    assert suggested_weight(big, P) == pytest.approx(P.max_position)


def test_plan_keeps_the_portfolio_stress_loss_within_the_limit():
    ideas = [item(ticker=f"I{i}", bear=14, market_cap=5e8, research_verdict="ok", sector=f"S{i}",
                  signals={"trend": {"volatility": 0.5}}) for i in range(8)]
    pf = {"total_value": 1000, "cash_weight": 1.0, "positions": []}
    plan = make_plan(pf, ideas, P)
    assert plan["after"]["bear_case_loss"] <= P.max_loss + 1e-9
    assert plan["after"]["model_loss"] <= plan["after"]["bear_case_loss"]


def test_small_company_held_above_12pct_is_trimmed():
    from valuehunter.verdict import judge
    from types import SimpleNamespace as NS
    s = NS(price=10.0, fscore=6, altman_z=3.5, altman_model="Z", net_debt_ebitda=1.0, owner_earnings=100.0,
           fcf_yield=0.08, roic=0.15, market_cap=1e9)
    v = NS(method="earnings", base=14.0, bear=8.0, bull=18.0, margin_of_safety=0.29, upside=0.4, downside=0.2,
           reward_risk=2.0, notes=[])
    assert judge(s, v, 0.15, P).action == "TRIM"


def test_trim_for_price_goes_to_a_fixed_target_not_half_each_time():
    pos = {**item(base=10, bear=8, bull=20, price=12), "action": "TRIM", "weight": 0.30, "market_cap": 50e9}
    assert target_weight(pos, P) == pytest.approx(0.10)       # half the position cap
    pos["weight"] = 0.08
    assert target_weight(pos, P) == pytest.approx(0.08)       # already below the target: no further trims


def test_moves_wait_for_a_second_review_in_a_row():
    pos = {**item(ticker="OLD", base=10, bear=8, bull=20, price=12), "action": "SELL", "weight": 0.5, "value": 500}
    idea = item(ticker="NEW", market_cap=50e9, research_verdict="ok")
    pf = {"total_value": 1000, "cash_weight": 0.5, "positions": [pos]}
    first = make_plan(pf, [dict(idea)], P, confirm={})
    assert first["moves"] == []
    assert {x["ticker"] for x in first["pending"]} == {"OLD", "NEW"}
    assert first["proposed"] == {"OLD": "reduce", "NEW": "increase"}
    second = make_plan(pf, [dict(idea)], P, confirm=first["proposed"])
    assert {m["ticker"] for m in second["moves"]} == {"OLD", "NEW"} and second["pending"] == []


def test_aggressive_profile_lets_one_stock_risk_up_to_a_tenth_of_the_portfolio():
    from valuehunter.config import PROFILES
    assert PROFILES["aggressive"].position_risk == 0.10
    assert PROFILES["aggressive"].max_loss == 0.35 and PROFILES["aggressive"].max_position == 0.20
