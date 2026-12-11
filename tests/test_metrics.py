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


def test_effective_capex_falls_back_when_capex_missing_or_implausible():
    from valuehunter.metrics import effective_capex
    assert effective_capex(0, 10, -50) == 50          # car-rental style: fleet buys under investing
    assert effective_capex(None, 100, None) == 80     # no investing data: 80% of depreciation
    assert effective_capex(30, 25, -100) == 30        # plausible capex is kept
    assert effective_capex(None, 100, -600, 500) == 100   # buying a company is not capex


def test_snapshot_uses_effective_capex(company):
    f = company(capex=0)
    f.series["investing_cf"] = {("2025-01-01", "2025-12-31"): -90.0}
    s = snapshot(f, price=20.0)
    assert s.capex == 90
    assert s.capex_estimated


def test_parent_share_of_consolidated_profit(company):
    f = company()
    f.series["profit_loss"] = {("2025-01-01", "2025-12-31"): 400.0}   # parent keeps 100 of 400
    assert snapshot(f, price=20.0).parent_share == pytest.approx(0.25)
    assert snapshot(company(), price=20.0).parent_share == 1.0


def test_research_spending_is_capitalised_over_five_years(company):
    from valuehunter.metrics import rd_capital
    flat = rd_capital(company(n_years=6, rd=100))
    assert flat["asset"] == pytest.approx(300) and flat["amortization"] == pytest.approx(100)
    rising = rd_capital(company(n_years=5, years={2021: {"rd": 60}, 2022: {"rd": 70}, 2023: {"rd": 80},
                                                     2024: {"rd": 90}, 2025: {"rd": 100}}))
    assert rising["amortization"] == pytest.approx((60 + 70 + 80 + 90) / 5)
    assert rising["latest"] == pytest.approx(100)


def test_small_research_budgets_are_left_alone(company):
    from valuehunter.metrics import rd_capital
    assert rd_capital(company(n_years=5, rd=5)) is None          # 0.5% of revenue
    assert rd_capital(company(n_years=1, rd=100)) is None        # one year isn't a history


def test_non_manufacturers_get_altmans_z_double_prime(company):
    from valuehunter.verdict import z_zone
    s = snapshot(company(), price=20.0, sic=4911)               # an electric utility
    ta = 1200
    expected = 6.56 * 200 / ta + 3.26 * 300 / ta + 6.72 * 150 / ta + 1.05 * 700 / 500
    assert s.altman_model == "Z''" and s.altman_z == pytest.approx(expected)
    m = snapshot(company(), price=20.0, sic=3577)
    assert m.altman_model == "Z"
    assert z_zone(1.5, "Z''") == "grey" and z_zone(1.5, "Z") == "distress"
    assert z_zone(1.0, "Z''") == "distress" and z_zone(2.7, "Z''") == "safe"
