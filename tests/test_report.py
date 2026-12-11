import requests

from valuehunter.config import PROFILES
from valuehunter.portfolio import Holding
from valuehunter.report import review_holdings

P = PROFILES["aggressive"]


class FakeSec:
    def __init__(self, facts):
        self.facts = facts

    def companies(self):
        return {t: {"cik": i, "name": t} for i, t in enumerate(self.facts, 1)}

    def companyfacts(self, cik):
        f = list(self.facts.values())[cik - 1]
        if isinstance(f, Exception):
            raise f
        return f

    def submissions(self, cik):
        return {"sic": "3577", "sicDescription": "Computers"}


def holding(t):
    return Holding(ticker=t, shares=10, cost=10.0, price=12.0)


def test_one_ticker_failing_does_not_stop_the_review():
    sec = FakeSec({"BAD": requests.ConnectionError("read timed out"),
                   "OK": {"cik": 2, "entityName": "OK Co", "facts": {}}})
    out = review_holdings([holding("BAD"), holding("OK")], 0.0, {}, sec, P)
    by = {p["ticker"]: p for p in out["positions"]}
    assert by["BAD"]["action"] == "REVIEW"
    assert "Could not analyse" in by["BAD"]["reasons"][0]
    assert by["OK"]["action"] == "REVIEW"


def test_foreign_currency_reporter_is_marked_review_with_the_reason():
    cf = {"cik": 1, "entityName": "Yuan Co", "facts": {"us-gaap": {"Revenues": {"units": {"CNY": [
        {"val": 7e9, "start": "2025-01-01", "end": "2025-12-31", "form": "10-K", "filed": "2026-03-01"}]}}}}}
    out = review_holdings([holding("YUAN")], 0.0, {}, FakeSec({"YUAN": cf}), P)
    pos = out["positions"][0]
    assert pos["action"] == "REVIEW" and "CNY" in pos["reasons"][0]
