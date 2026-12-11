from datetime import date

from valuehunter.enrich import enrich


class BrokenSec:
    def companies(self):
        return {}

    def filings(self, cik):
        raise ValueError("garbled index")

    def companyfacts(self, cik):
        raise ValueError("garbled facts")


def test_one_stock_failing_its_signals_does_not_stop_the_rest():
    review = {"profile": {"name": "aggressive"}, "portfolio": {"positions": [
        {"ticker": "AAA", "cik": 1, "valuation": {"base": 10}, "warnings": []}]},
        "opportunities": None}
    enrich(review, BrokenSec(), None, today=date(2026, 12, 11), log=lambda *a: None)
    pos = review["portfolio"]["positions"][0]
    assert "signals" not in pos
    assert any("signals" in w.lower() for w in pos["warnings"])
