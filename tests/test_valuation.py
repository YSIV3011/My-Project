import pytest

from valuehunter.config import PROFILES
from valuehunter.metrics import snapshot
from valuehunter.valuation import VALUATION_KEYS, dcf_value, terminal_return, solve, value, value_driver

P = PROFILES["aggressive"]


def test_dcf_flat_cash_flow_equals_perpetuity():
    assert dcf_value(100, g=0.0, r=0.10, tg=0.0) == pytest.approx(1000)


def test_dcf_growth_raises_value():
    assert dcf_value(100, g=0.08, r=0.10, tg=0.025) > dcf_value(100, g=0.0, r=0.10, tg=0.025)


def test_epv_uses_average_margin_times_current_revenue(company):
    f = company(years={2023: {"operating_income": 100}, 2024: {"operating_income": 150},
                       2025: {"operating_income": 200}})
    v = value(f, snapshot(f, price=10.0), P)
    nopat = 0.15 * 1000 * (1 - P.tax_rate)
    assert v.epv == pytest.approx((nopat / P.discount_rate + 80 - 200) / 100)
    low_nopat = 0.10 * 1000 * (1 - P.tax_rate)
    assert v.epv_low == pytest.approx((low_nopat / P.discount_rate + 80 - 200) / 100)


def test_range_is_ordered_and_margin_of_safety(company):
    f = company()
    v = value(f, snapshot(f, price=10.0), P)
    assert v.bear <= v.base <= v.bull
    assert v.margin_of_safety == pytest.approx((v.base - 10) / v.base)
    assert v.upside == pytest.approx(v.base / 10 - 1)
    assert v.downside == pytest.approx(max(0.0, 1 - v.bear / 10))


def test_growth_is_clamped(company):
    f = company(years={2023: {"revenue": 100}, 2025: {"revenue": 1000}})
    v = value(f, snapshot(f, price=10.0), P)
    assert v.growth == pytest.approx((P.growth_cap + P.growth_base) / 2)   # capped, then halfway to the typical rate


def test_loss_maker_is_valued_on_assets_less_its_cash_burn(company):
    from valuehunter.valuation import owner_earnings
    f = company(operating_income=-50, net_income=-60, ocf=-20)
    s = snapshot(f, price=3.0)
    v = value(f, s, P)
    burn = -owner_earnings(f, s, P)
    assert burn > 0
    assert v.method == "assets"
    assert v.base == pytest.approx((700 - 50 - 30 - 2 * burn) / 100)   # two years of burn off tangible book
    assert v.bear == pytest.approx(0.0)  # NCAV is negative here


def test_no_value_when_nothing_positive(company):
    f = company(operating_income=-50, net_income=-60, ocf=-20, equity=-10, goodwill=0, intangibles=0)
    v = value(f, snapshot(f, price=3.0), P)
    assert v.base is None
    assert v.margin_of_safety is None


def test_high_return_business_is_valued_on_cash_flow_growth(company):
    # ROIC far above the 10% hurdle: growth adds value, so base = discounted cash flow
    f = company(equity=200, debt_total=0, goodwill=0, intangibles=0)
    v = value(f, snapshot(f, price=10.0), P)
    assert v.base == pytest.approx(v.vd_base)


def test_low_return_business_gets_no_credit_for_growth(company):
    # ROIC below the hurdle: base = the lower of the two methods
    f = company(equity=3000, operating_income=150)
    v = value(f, snapshot(f, price=10.0), P)
    assert v.base == pytest.approx(min(v.epv, v.vd_base))


def test_impairments_are_added_back_when_normalising_margins(company):
    f = company(years={2024: {"operating_income": -100}})
    f.series["impairments"] = {("2024-01-01", "2024-12-31"): 250.0}
    v = value(f, snapshot(f, price=10.0), P)
    # 2024 margin becomes (-100 + 250) / 1000 = 15%, same as the other years
    assert v.epv_low == pytest.approx(v.epv)


def test_owner_earnings_blend_cash_and_earnings_views(company):
    # one-off cash drain in 2025 (ocf 20) while operating profit is steady
    f = company(years={2025: {"ocf": 20}})
    s = snapshot(f, price=10.0)
    v = value(f, s, P)
    cash_view = (110 - 10 + 20 - 30 - 10) / 2          # 2024 and 2025 owner earnings
    earn_view = 150 * (1 - P.tax_rate) - (30 - 25)  # NOPAT - growth capex (operating profit is already after stock pay)
    from valuehunter.valuation import owner_earnings
    assert owner_earnings(f, s, P) == pytest.approx((cash_view + earn_view) / 2)


def test_turnaround_bull_case_reaches_tangible_book(company):
    # thin earnings, big tangible assets: bull case = assets earn their keep again
    f = company(operating_income=30, net_income=20, ocf=40, capex=35, equity=3000, goodwill=0, intangibles=0)
    v = value(f, snapshot(f, price=10.0), P)
    assert v.bull == pytest.approx(30.0)
    assert any("turnaround" in n for n in v.notes)


def test_base_value_never_below_net_current_assets(company):
    f = company(operating_income=5, net_income=2, current_assets=2000, total_liabilities=500)
    v = value(f, snapshot(f, price=10.0), P)
    assert v.base >= (2000 - 500) / 100


def test_values_scaled_to_parent_share_of_profit(company):
    whole = company()
    part = company()
    part.series["profit_loss"] = {("2025-01-01", "2025-12-31"): 200.0}   # parent keeps half
    v1 = value(whole, snapshot(whole, price=10.0), P)
    v2 = value(part, snapshot(part, price=10.0), P)
    assert v2.epv == pytest.approx(v1.epv / 2)
    assert any("minority" in n for n in v2.notes)


def test_value_driver_flat_profit_is_a_perpetuity():
    assert value_driver(100, g=0.0, ronic=0.10, r=0.10, tg=0.0) == pytest.approx(1000)


def test_growth_only_adds_value_when_new_investment_beats_the_hurdle():
    flat = value_driver(100, 0.0, 0.10, 0.10, 0.025)
    assert value_driver(100, 0.08, 0.30, 0.10, 0.025) > flat * 1.2      # high return: growth is worth a lot
    assert value_driver(100, 0.08, 0.10, 0.10, 0.025) == pytest.approx(flat, rel=0.06)   # at the hurdle: ~nothing
    assert value_driver(100, 0.08, 0.05, 0.10, 0.025) < flat           # below the hurdle: growth destroys value


def test_solve_finds_root_and_reports_out_of_range():
    assert solve(lambda x: x * x, 4.0, 0.0, 10.0) == pytest.approx(2.0)
    assert solve(lambda x: x, 20.0, 0.0, 10.0) is None


def test_implied_return_equals_hurdle_when_price_equals_growth_value(company):
    f = company(equity=200, debt_total=0, goodwill=0, intangibles=0)
    v0 = value(f, snapshot(f, price=10.0), P)
    v = value(f, snapshot(f, price=v0.vd_base), P)
    assert v.implied_return == pytest.approx(P.discount_rate, abs=1e-4)
    assert v.implied_growth == pytest.approx(v.growth, abs=1e-4)
    cheap = value(f, snapshot(f, price=v0.vd_base / 2), P)
    assert cheap.implied_return > P.discount_rate and cheap.implied_growth < v.growth


def test_heavy_growth_spending_is_not_treated_as_upkeep(company):
    # revenue +25% a year, capex 6x depreciation: free cash flow near zero, profit healthy
    years = {2023: {"revenue": 640, "operating_income": 96}, 2024: {"revenue": 800, "operating_income": 120},
             2025: {"revenue": 1000, "operating_income": 150}}
    f = company(years=years, capex=150, d_and_a=25, ocf=160, equity=300, debt_total=0, goodwill=0, intangibles=0)
    v = value(f, snapshot(f, price=10.0), P)
    assert v.base == pytest.approx(v.vd_base)
    assert any("Spending heavily to grow" in n for n in v.notes)


def test_weak_cash_conversion_pulls_estimate_toward_cash_value(company):
    # flat business whose profit never turns into cash
    f = company(ocf=40, capex=30, equity=300, debt_total=0, goodwill=0, intangibles=0)
    v = value(f, snapshot(f, price=10.0), P)
    assert v.base < v.vd_base
    assert any("Cash generation lags" in n for n in v.notes)


def test_financials_are_valued_on_book_and_return_on_equity(company):
    f = company(net_income=140, equity=1000)          # ROE 14%
    v = value(f, snapshot(f, price=10.0), P, kind="book")
    assert v.method == "book"
    g = v.growth
    assert v.base == pytest.approx(10.0 * (0.14 - g) / (P.discount_rate - g))
    assert v.bear < v.base < v.bull
    assert v.implied_return == pytest.approx(g + 10.0 * (0.14 - g) / 10.0)


def test_dividend_withholding_is_taken_off_the_expected_return(company):
    from dataclasses import replace
    plain = company(equity=200, debt_total=0, goodwill=0, intangibles=0)
    payer = company(equity=200, debt_total=0, goodwill=0, intangibles=0, dividends=50)
    s = snapshot(payer, price=10.0)
    v0, v = value(plain, snapshot(plain, price=10.0), P), value(payer, s, P)
    assert v.dividend_yield == pytest.approx(50 / s.market_cap)
    assert v.implied_return == pytest.approx(v0.implied_return - P.dividend_withholding * v.dividend_yield)
    assert v.base == pytest.approx(v0.base)  # per-share values stay pre-tax
    assert any("withholding" in n for n in v.notes)
    untaxed = value(payer, s, replace(P, dividend_withholding=0.0))
    assert untaxed.implied_return == pytest.approx(v0.implied_return)


def test_listed_partnerships_are_recognised_by_name():
    from valuehunter.facts import is_partnership
    assert is_partnership("Westlake Chemical Partners LP")
    assert is_partnership("Black Stone Minerals, L.P.")
    assert is_partnership("Example Pipeline Limited Partnership")
    assert not is_partnership("PJT Partners Inc.")
    assert not is_partnership("Help Group")


def test_one_off_special_dividend_is_not_counted_as_regular(company):
    from valuehunter.valuation import regular_dividends
    f = company(n_years=4, equity=200, debt_total=0, goodwill=0, intangibles=0, dividends=10,
                years={2025: {"dividends": 60}})
    assert regular_dividends(f) == (10.0, True)
    s = snapshot(f, price=10.0)
    v = value(f, s, P)
    assert v.dividend_yield == pytest.approx(10 / s.market_cap)
    assert v.special_dividend is True and any("one-off" in n for n in v.notes)
    steady = company(n_years=4, dividends=10)
    assert regular_dividends(steady) == (10.0, False)


def test_rising_research_spending_counts_as_investment(company):
    years = {y: {"rd": 100 + 25 * i} for i, y in enumerate(range(2021, 2026))}
    with_rd = company(n_years=5, years=years)
    plain = company(n_years=5)
    v = value(with_rd, snapshot(with_rd, price=10.0), P)
    v0 = value(plain, snapshot(plain, price=10.0), P)
    assert v.rd_adjusted is True and v0.rd_adjusted is False
    assert v.base >= v0.base
    assert any("Research spending treated as investment" in n for n in v.notes)


def test_terminal_value_keeps_half_the_return_above_the_hurdle():
    # with no growth the first 10 years don't depend on the return, so only the terminal differs:
    # a 30% return against a 10% hurdle keeps half its 20-point edge forever, i.e. 20%
    assert terminal_return(0.30, r=0.10, keep=0.5) == pytest.approx(0.20)
    assert value_driver(100, g=0.0, ronic=0.30, r=0.10, tg=0.025, keep=1.0) > value_driver(
        100, g=0.0, ronic=0.30, r=0.10, tg=0.025)


def test_terminal_return_below_the_hurdle_is_not_raised():
    assert terminal_return(0.06, r=0.10, keep=0.5) == 0.06


def test_past_growth_moves_halfway_toward_the_typical_company(company):
    f = company(years={2023: {"revenue": 826.4}, 2024: {"revenue": 909.1}})   # about 10% a year
    v = value(f, snapshot(f, price=10.0), P)
    assert v.growth == pytest.approx(P.growth_base + 0.5 * (0.10 - P.growth_base), abs=0.002)
    assert v.past_growth == pytest.approx(0.10, abs=0.002)


def test_shrinking_company_is_also_pulled_toward_the_typical_rate(company):
    f = company(years={2023: {"revenue": 1100}, 2024: {"revenue": 1000}})
    v = value(f, snapshot(f, price=10.0), P)
    assert v.past_growth < 0 and v.past_growth < v.growth < P.growth_base


def test_old_no_fade_value_is_shown_beside_the_faded_one(company):
    f = company(years={2023: {"revenue": 826.4}, 2024: {"revenue": 909.1}})
    v = value(f, snapshot(f, price=10.0), P)
    assert v.no_fade_growth == pytest.approx(v.past_growth)
    assert v.no_fade_base is not None and v.no_fade_base >= v.base
    assert "no_fade_base" in v.to_dict() and "past_growth" in VALUATION_KEYS


def test_cyclical_at_a_peak_is_valued_on_average_sales_and_never_above_earnings_power(company):
    peak = company(n_years=5, years={2021: {"revenue": 500}, 2022: {"revenue": 600}, 2023: {"revenue": 700},
                                     2024: {"revenue": 800}})
    s = snapshot(peak, price=10.0, sic=3312)                       # steel works
    v = value(peak, s, P, sic=3312)
    plain = value(peak, snapshot(peak, price=10.0, sic=3577), P, sic=3577)
    assert v.epv < plain.epv                                     # average sales, not this year's peak
    assert v.base <= v.epv + 1e-9
    assert any("cycl" in n.lower() for n in v.notes)


def test_fade_note_says_both_values_in_plain_words(company):
    f = company(years={2023: {"revenue": 826.4}, 2024: {"revenue": 909.1}})
    v = value(f, snapshot(f, price=10.0), P)
    note = next(n for n in v.notes if n.startswith("Growth fade"))
    assert "10.0% a year" in note and f"${v.no_fade_base:,.2f}" in note
