"""Re-run the growth-fade test behind the 11 Dec 2026 method change.

For every US company in SEC XBRL frames: past 5-year sales growth (years t..t+5) against the next 5 years
(t+5..t+10), and how far each forecasting rule missed. Survivors only (a company must report in all three
years), which flatters the no-fade rule. Usage: python scripts/fade_backtest.py
"""
from __future__ import annotations

import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from valuehunter.config import PROFILES  # noqa: E402
from valuehunter.sec import SecClient  # noqa: E402

CONCEPTS = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
            "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet"]


def sales(c: SecClient, year: int) -> dict[int, float]:
    out: dict[int, float] = {}
    for con in CONCEPTS:
        for r in c.frame(con, "USD", f"CY{year}"):
            if r["cik"] not in out and r.get("val", 0) > 0:
                out[r["cik"]] = r["val"]
    return out


def main() -> None:
    p, c = PROFILES["aggressive"], SecClient()
    last = 2024
    rev = {y: sales(c, y) for y in range(2009, last + 1)}
    cagr = lambda a, b: (b / a) ** 0.2 - 1   # noqa: E731
    rows = []
    for t in range(2009, last - 9):
        a, m, b = rev[t], rev[t + 5], rev[t + 10]
        for k in a:
            if k in m and k in b and a[k] >= 50e6 and m[k] >= 50e6:
                past, fut = cagr(a[k], m[k]), cagr(m[k], b[k])
                if -0.5 < past < 1 and -0.5 < fut < 1:
                    rows.append((m[k], past, fut))
    clamp = lambda g: min(max(g, p.growth_floor), p.growth_cap)   # noqa: E731
    rules = {"old: past growth continues": lambda g: clamp(g),
             "new: typical + half the lead": lambda g: p.growth_base + p.growth_keep * (clamp(g) - p.growth_base),
             "flat long-run rate": lambda g: p.terminal_growth}
    for label, sub in [("all", rows), ("past growth >= 10%", [r for r in rows if r[1] >= 0.10]),
                       ("$10B+ sales", [r for r in rows if r[0] >= 1e10])]:
        print(f"{label}: {len(sub)} cases, median next-5-year growth {st.median(r[2] for r in sub):.1%}")
        for name, rule in rules.items():
            err = [rule(r[1]) - r[2] for r in sub]
            print(f"  {name:30} typical miss {st.median(map(abs, err)):.1%}  average bias {st.mean(err):+.1%}")


if __name__ == "__main__":
    main()
