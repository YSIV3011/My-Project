from datetime import date

import pytest

from valuehunter.config import PROFILES
from valuehunter.prices import Quote
from valuehunter.screen import periods, rank, stage1

P = PROFILES["aggressive"]


def test_periods_pick_last_full_year_and_reported_quarters():
    y, quarters = periods(date(2026, 12, 10))
    assert y == 2025
    assert quarters == ["CY2026Q3I", "CY2026Q2I"]
    y, quarters = periods(date(2026, 2, 1))
    assert y == 2024
    assert quarters[0] == "CY2025Q3I"


def row(**kw):
    base = dict(ticker="AAA", cik=1, name="A", exchange="NYSE", shares=100e6, revenue=500e6, ebit=60e6,
                ocf=70e6, capex=10e6, sbc=2e6, cash=50e6, debt=20e6, equity=300e6, current_assets=200e6,
                liabilities=150e6)
    return {**base, **kw}


def q(px):
    return Quote(px, "2026-12-09", "test")


def test_stage1_keeps_cheap_companies_in_size_range():
    rows = [row(ticker="CHEAP", cik=1), row(ticker="DEAR", cik=2), row(ticker="HUGE", cik=3, shares=10e9),
            row(ticker="OTCX", cik=4, exchange="OTC")]
    prices = {"CHEAP": q(4.0), "DEAR": q(30.0), "HUGE": q(4.0), "OTCX": q(4.0)}
    out = stage1(rows, prices, P)
    assert [c["ticker"] for c in out] == ["CHEAP"]
    c = out[0]
    assert c["market_cap"] == 400e6
    assert c["ev_ebit"] == (400e6 + 20e6 - 50e6) / 60e6
    assert round(c["oe_yield"], 4) == round(58e6 / 400e6, 4)


def test_stage1_lets_net_nets_through_even_with_losses():
    r = row(ticker="NETNET", ebit=-5e6, ocf=-1e6, current_assets=500e6, liabilities=100e6)
    out = stage1([r], {"NETNET": q(2.0)}, P)  # mcap 200M < NCAV 400M
    assert out and out[0]["net_net"]


def test_stage1_orders_by_cheapness():
    rows = [row(ticker="A", cik=1), row(ticker="B", cik=2)]
    out = stage1(rows, {"A": q(5.0), "B": q(3.0)}, P)
    assert [c["ticker"] for c in out] == ["B", "A"]


def test_rank_scores_and_explains():
    cands = [
        {"ticker": "X", "mos": 0.5, "oe_yield": 0.12, "fscore": 8, "roic": 0.2, "altman_z": 4.0, "market_cap": 200e6},
        {"ticker": "Y", "mos": 0.3, "oe_yield": 0.05, "fscore": 4, "roic": 0.05, "altman_z": 2.0, "market_cap": 8e9},
    ]
    ranked = rank(cands, P)
    assert [c["ticker"] for c in ranked] == ["X", "Y"]
    assert 0 < ranked[1]["score"] < ranked[0]["score"] <= 100
    assert set(ranked[0]["score_parts"]) == {"value", "quality", "safety", "size"}


def test_portfolio_bear_case_loss_is_weighted():
    from valuehunter.report import bear_case_loss
    positions = [{"weight": 0.5, "valuation": {"downside": 0.4}}, {"weight": 0.3, "valuation": {"downside": 0.1}},
                 {"weight": 0.1, "valuation": None}]
    assert bear_case_loss(positions) == pytest.approx(0.5 * 0.4 + 0.3 * 0.1)


def test_stage2_skips_funds_without_industry_code(company):
    from valuehunter.screen import stage2
    cand = {"ticker": "FUND", "cik": 9, "name": "Fund", "exchange": "NYSE", "price": 2.0, "price_date": "2026-12-10"}
    out = stage2([cand], P, facts_for=lambda cik: company(), sic_for=lambda cik: (None, ""))
    assert out == []
    out = stage2([cand], P, facts_for=lambda cik: company(), sic_for=lambda cik: (3577, "Computers"))
    assert [o["ticker"] for o in out] == ["FUND"]
    assert out[0]["sector"] == "Information Technology"


def test_stage2_skips_a_company_whose_data_breaks_or_is_untrustworthy(company):
    from valuehunter.screen import stage2
    cand = {"ticker": "OK", "cik": 1, "name": "Ok", "exchange": "NYSE", "price": 2.0, "price_date": "2026-12-10"}
    bad = {**cand, "ticker": "BAD", "cik": 2}
    odd = {**cand, "ticker": "ODD", "cik": 3}

    def facts_for(cik):
        if cik == 2:
            raise ValueError("garbled filing")
        f = company()
        if cik == 3:
            f.currency = "EUR"
        return f

    out = stage2([bad, odd, cand], P, facts_for=facts_for, sic_for=lambda cik: (3577, "Computers"))
    assert [o["ticker"] for o in out] == ["OK"]


def test_magic_formula_ranks_the_whole_market_on_greenblatts_definitions():
    from valuehunter.screen import magic_formula
    rows = [row(ticker="BEST", cik=1, ebit=100e6, current_liabilities=50e6, ppe_net=100e6),
            row(ticker="MID", cik=2, ebit=60e6, current_liabilities=50e6, ppe_net=300e6),
            row(ticker="BANK", cik=3, current_assets=None, current_liabilities=None, ppe_net=10e6),
            row(ticker="TINY", cik=4, shares=1e6, current_liabilities=50e6, ppe_net=100e6),
            row(ticker="OTCX", cik=5, exchange="OTC", current_liabilities=50e6, ppe_net=100e6)]
    prices = {t: q(4.0) for t in ("BEST", "MID", "BANK", "TINY", "OTCX")}
    out = magic_formula(rows, prices)
    assert [x["ticker"] for x in out] == ["BEST", "MID"]
    best = out[0]
    # return on capital: EBIT / (current assets - cash - current liabilities + net fixed assets)
    assert best["roc"] == pytest.approx(100e6 / (200e6 - 50e6 - 50e6 + 100e6))
    assert best["ey"] == pytest.approx(100e6 / (400e6 + 20e6 - 50e6))
