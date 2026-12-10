import pytest

from valuehunter.metrics import altman_z, piotroski, snapshot


def test_snapshot_core_figures(company):
    s = snapshot(company(), price=20.0)
    assert s.market_cap == 2000
    assert s.ev == 2000 + 200 - 80
    assert s.fcf == 110
    assert s.owner_earnings == 100
    assert s.ev_ebit == pytest.approx(2120 / 150)
    assert s.fcf_yield == pytest.approx(100 / 2000)
    assert s.pb == pytest.approx(2000 / 700)
    assert s.tangible_equity == 700 - 50 - 30
    assert s.ncav == 400 - 500
    assert s.roic == pytest.approx(150 * 0.79 / (700 + 200 - 80))
    assert s.interest_coverage == pytest.approx(15)
    assert s.net_debt_ebitda == pytest.approx(120 / 175)


def test_altman_z_formula(company):
    s = snapshot(company(), price=20.0)
    expected = 1.2 * 200 / 1200 + 1.4 * 300 / 1200 + 3.3 * 150 / 1200 + 0.6 * 2000 / 500 + 1000 / 1200
    assert altman_z(s) == pytest.approx(expected)


def test_piotroski_perfect_improver(company):
    f = company(years={
        2024: {"net_income": 80, "ocf": 120, "debt_total": 300, "current_assets": 380,
               "gross_profit": 380, "revenue": 950, "diluted_shares_avg": 105},
        2025: {"net_income": 100, "ocf": 140, "debt_total": 200, "current_assets": 400,
               "gross_profit": 420, "revenue": 1000, "diluted_shares_avg": 100},
    })
    score, detail = piotroski(f)
    assert score == 9, detail


def test_piotroski_deteriorating(company):
    f = company(years={
        2024: {"net_income": 100, "ocf": 140, "debt_total": 100, "current_assets": 450,
               "gross_profit": 420, "revenue": 1100, "diluted_shares_avg": 90},
        2025: {"net_income": -20, "ocf": -10, "debt_total": 400, "current_assets": 300,
               "gross_profit": 300, "revenue": 900, "diluted_shares_avg": 120},
    })
    score, _ = piotroski(f)
    assert score <= 1


def test_piotroski_none_with_one_year(company):
    assert piotroski(company(n_years=1))[0] is None


def test_snapshot_handles_missing_liabilities_total(company):
    f = company(total_liabilities=None)
    f.series["equity_incl_nci"] = {(None, "2025-12-31"): 700.0}
    s = snapshot(f, price=20.0)
    assert s.total_liabilities == 1200 - 700
