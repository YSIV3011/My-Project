import pytest

from valuehunter.config import PROFILES
from valuehunter.metrics import snapshot
from valuehunter.valuation import dcf_value, value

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
    assert v.growth == pytest.approx(P.growth_cap)


def test_loss_maker_is_valued_on_assets(company):
    f = company(operating_income=-50, net_income=-60, ocf=-20)
    v = value(f, snapshot(f, price=3.0), P)
    assert v.method == "assets"
    assert v.base == pytest.approx((700 - 50 - 30) / 100)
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
    assert v.base == pytest.approx(v.dcf_base)


def test_low_return_business_gets_no_credit_for_growth(company):
    # ROIC below the hurdle: base = the lower of the two methods
    f = company(equity=3000, operating_income=150)
    v = value(f, snapshot(f, price=10.0), P)
    assert v.base == pytest.approx(min(v.epv, v.dcf_base))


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
    earn_view = 150 * (1 - P.tax_rate) - (30 - 25) - 10  # NOPAT - growth capex - stock pay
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
