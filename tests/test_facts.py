from valuehunter.facts import Fundamentals, extract


def fact(val, end, start=None, form="10-K", filed=None, fy=None, fp="FY"):
    f = {"val": val, "end": end, "form": form, "filed": filed or end, "fp": fp, "accn": "x"}
    if start:
        f["start"] = start
    if fy:
        f["fy"] = fy
    return f


def company(us_gaap, dei=None):
    facts = {"us-gaap": {k: {"units": {u: v}} for k, (u, v) in us_gaap.items()}}
    if dei:
        facts["dei"] = {k: {"units": {u: v}} for k, (u, v) in dei.items()}
    return {"cik": 1, "entityName": "Test Co", "facts": facts}


def test_annual_history_picks_full_year_durations_and_latest_filing():
    cf = company({
        "Revenues": ("USD", [
            fact(100, "2023-12-31", "2023-01-01", filed="2024-02-01"),
            fact(105, "2023-12-31", "2023-01-01", filed="2025-02-01"),  # restated later
            fact(30, "2024-03-31", "2024-01-01", form="10-Q", fp="Q1"),
            fact(120, "2024-12-31", "2024-01-01", filed="2025-02-01"),
        ]),
    })
    f = extract(cf)
    assert f.annual("revenue") == [("2023-12-31", 105), ("2024-12-31", 120)]


def test_ttm_adds_latest_ytd_and_removes_prior_year_ytd():
    cf = company({
        "Revenues": ("USD", [
            fact(100, "2023-12-31", "2023-01-01"),
            fact(50, "2023-06-30", "2023-01-01", form="10-Q", fp="Q2"),
            fact(120, "2024-12-31", "2024-01-01"),
            fact(70, "2025-06-30", "2025-01-01", form="10-Q", fp="Q2"),
            fact(55, "2024-06-30", "2024-01-01", form="10-Q", fp="Q2"),
        ]),
    })
    f = extract(cf)
    assert f.ttm("revenue") == 120 + 70 - 55
    assert f.ttm_end("revenue") == "2025-06-30"


def test_ttm_falls_back_to_latest_annual_without_comparable_ytd():
    cf = company({"Revenues": ("USD", [fact(120, "2024-12-31", "2024-01-01")])})
    assert extract(cf).ttm("revenue") == 120


def test_concept_fallback_order_and_latest_instant():
    cf = company({
        "RevenueFromContractWithCustomerExcludingAssessedTax": ("USD", [fact(200, "2024-12-31", "2024-01-01")]),
        "Revenues": ("USD", [fact(1, "2024-12-31", "2024-01-01")]),
        "AssetsCurrent": ("USD", [fact(10, "2024-12-31"), fact(12, "2025-03-31", form="10-Q")]),
    })
    f = extract(cf)
    assert f.ttm("revenue") == 200
    assert f.latest("current_assets") == 12
    assert f.instant_at("current_assets", "2024-12-31") == 10


def test_fallback_used_when_preferred_concept_is_stale():
    cf = company({
        "Revenues": ("USD", [fact(1, "2015-12-31", "2015-01-01")]),
        "RevenueFromContractWithCustomerExcludingAssessedTax": ("USD", [fact(300, "2024-12-31", "2024-01-01")]),
    })
    assert extract(cf).ttm("revenue") == 300


def test_shares_prefer_cover_page_count():
    cf = company(
        {"CommonStockSharesOutstanding": ("shares", [fact(90, "2024-12-31")])},
        dei={"EntityCommonStockSharesOutstanding": ("shares", [fact(95, "2025-02-10")])},
    )
    assert extract(cf).shares() == 95


def test_total_debt_sums_parts_when_total_missing():
    cf = company({
        "LongTermDebtNoncurrent": ("USD", [fact(80, "2024-12-31")]),
        "LongTermDebtCurrent": ("USD", [fact(20, "2024-12-31")]),
        "ShortTermBorrowings": ("USD", [fact(5, "2024-12-31")]),
    })
    assert extract(cf).total_debt() == 105


def test_missing_values_are_none():
    f = extract(company({}))
    assert f.ttm("revenue") is None
    assert f.latest("cash") is None
    assert f.total_debt() == 0
    assert isinstance(f, Fundamentals)


def test_ttm_ignores_figures_far_older_than_latest_balance_sheet():
    cf = company({
        "InterestExpense": ("USD", [fact(9, "2022-12-31", "2022-01-01")]),
        "Assets": ("USD", [fact(500, "2025-06-30", form="10-Q")]),
    })
    f = extract(cf)
    assert f.ttm("interest_expense") is None
    assert f.annual("interest_expense") == [("2022-12-31", 9)]


def test_reverse_split_uses_the_latest_period_not_a_sum_across_the_split():
    cf = company(
        {"WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", [
            fact(100e6, "2025-12-31", "2025-01-01", filed="2026-02-20"),          # before a 1:10 reverse split
            fact(10e6, "2026-09-30", "2026-01-01", form="10-Q", fp="Q3"),
            fact(10e6, "2025-09-30", "2025-01-01", form="10-Q", fp="Q3", filed="2026-11-05"),
        ])},
        dei={"EntityCommonStockSharesOutstanding": ("shares", [fact(10e6, "2026-11-01")])},
    )
    f = extract(cf)
    assert f.shares() == 10e6 and f.data_problem is None


def test_reverse_split_after_the_last_report_is_flagged_not_priced_on_the_old_count():
    cf = company(
        {"WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", [
            fact(100e6, "2026-09-30", "2026-07-01", form="10-Q", fp="Q3"),
        ])},
        dei={"EntityCommonStockSharesOutstanding": ("shares", [fact(10e6, "2026-11-01")])},
    )
    f = extract(cf)
    assert f.shares() is None
    assert "share count" in f.data_problem


def test_latest_diluted_average_backs_up_a_one_class_cover_page_only_when_current():
    cf = company(
        {"WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", [
            fact(100e6, "2026-09-30", "2026-07-01", form="10-Q", fp="Q3"),
        ])},
        dei={"EntityCommonStockSharesOutstanding": ("shares", [fact(100e6, "2026-11-01")])},
    )
    f = extract(cf)
    assert f.shares() == 100e6 and f.data_problem is None


def test_dual_class_cover_page_counts_are_added_up():
    cf = company(
        {"WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", [
            fact(100e6, "2026-09-30", "2026-07-01", form="10-Q", fp="Q3"),
        ])},
        dei={"EntityCommonStockSharesOutstanding": ("shares", [
            fact(40e6, "2026-11-01"), fact(60e6, "2026-11-01"),
        ])},
    )
    f = extract(cf)
    assert f.shares() == 100e6 and f.data_problem is None


def test_figures_in_a_foreign_currency_are_not_read_as_dollars():
    cf = company({"Revenues": ("CNY", [fact(7e9, "2025-12-31", "2025-01-01")])})
    f = extract(cf)
    assert f.ttm("revenue") is None
    assert "CNY" in f.data_problem
