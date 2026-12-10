import pytest

from valuehunter.facts import CONCEPTS, INSTANT, Fundamentals

BASE = {
    # durations
    "revenue": 1000.0, "gross_profit": 400.0, "operating_income": 150.0, "net_income": 100.0,
    "ocf": 140.0, "capex": 30.0, "sbc": 10.0, "d_and_a": 25.0, "interest_expense": 10.0,
    "diluted_shares_avg": 100.0,
    # instants (at fiscal year end)
    "cash": 80.0, "total_assets": 1200.0, "total_liabilities": 500.0, "current_assets": 400.0,
    "current_liabilities": 200.0, "equity": 700.0, "retained_earnings": 300.0, "debt_total": 200.0,
    "goodwill": 50.0, "intangibles": 30.0, "shares_outstanding": 100.0,
}


def make_company(years: dict[int, dict] | None = None, n_years: int = 3, **overrides) -> Fundamentals:
    """A company whose every year equals BASE plus per-year overrides; fiscal years end Dec 31."""
    years = years or {}
    f = Fundamentals(cik=1, name="Test Co")
    first = 2025 - n_years + 1
    for y in range(first, 2026):
        vals = {**BASE, **overrides, **years.get(y, {})}
        for key, val in vals.items():
            if val is None:
                continue
            kind = CONCEPTS[key][0]
            start = None if kind == INSTANT else f"{y}-01-01"
            f.series.setdefault(key, {})[(start, f"{y}-12-31")] = float(val)
    return f


@pytest.fixture
def company():
    return make_company
