from datetime import date, datetime

import pytest

from valuehunter.market import FOMC, insights, session_date, snapshot


class Resp:
    def __init__(self, status=200, text=""):
        self.status_code, self.text = status, text


def fred_get(values):
    def get(url, headers):
        sid = url.split("id=")[1]
        if sid not in values:
            return Resp(500)
        rows = "".join(f"2026-12-0{i + 1},{v}\n" for i, v in enumerate(values[sid]))
        return Resp(text=f"observation_date,{sid}\n{rows}")
    return get


class FakeFinnhub:
    def __init__(self, moves, earnings=None):
        self.moves, self.cal = moves, earnings or {}

    def quote(self, sym):
        m = self.moves.get(sym)
        return None if m is None else {"price": 100 * (1 + m), "prev": 100.0, "change_pct": m}

    def earnings(self, start, end):
        return self.cal


class DeadFinnhub:
    def quote(self, sym):
        return None

    def earnings(self, start, end):
        return {}


def holding(t, beta=None, **kw):
    trend = {"beta": beta, "ret_12m": kw.pop("ret_12m", 0.1)}
    return dict({"ticker": t, "signals": {"trend": trend, "insiders": kw.pop("insiders", {}),
                                          "accounts": kw.pop("accounts", {})},
                 "valuation": kw.pop("valuation", {}), "metrics": {"market_cap": kw.pop("mcap", 5e9)}}, **kw)


REVIEW = {"portfolio": {"positions": [holding("HLD", beta=1.5)]}, "opportunities": [holding("IDE")]}
QUIET = {"SPY": 0.002, "QQQ": 0.003, "IWM": 0.001, "DIA": 0.002, "RSP": 0.001}
RATES = {"DGS2": [4.0, 4.0], "DGS10": [4.5, 4.52], "VIXCLS": [15, 15], "DCOILWTICO": [70, 70],
         "DTWEXBGS": [120, 120.1]}


def test_session_date_is_the_last_completed_trading_day():
    assert session_date(date(2026, 12, 12)) == date(2026, 12, 11)              # Saturday -> Friday
    assert session_date(date(2026, 12, 14)) == date(2026, 12, 11)              # Monday morning -> Friday
    assert session_date(date(2026, 12, 15)) == date(2026, 12, 14)              # Tuesday morning -> Monday
    assert session_date(date(2026, 12, 15), now=datetime(2026, 12, 15, 22, 0)) == date(2026, 12, 15)


def test_attribution_splits_a_move_into_market_and_own_parts():
    snap = snapshot(REVIEW, FakeFinnhub({"SPY": -0.02, "HLD": -0.04, "IDE": -0.01}), fred_get(RATES),
                    date(2026, 12, 11))
    s = {x["ticker"]: x for x in snap["stocks"]}
    assert s["HLD"]["held"] and s["HLD"]["market_part"] == pytest.approx(-0.03)
    assert s["HLD"]["own_part"] == pytest.approx(-0.01)
    assert s["IDE"]["market_part"] == pytest.approx(-0.02) and s["IDE"]["beta_known"] is False
    assert snap["rates"]["10y"] == 4.52 and snap["rates"]["10y_change"] == pytest.approx(0.02)
    assert snap["rates"]["curve"] == pytest.approx(0.52)


def test_every_source_failing_still_gives_a_snapshot_that_says_what_is_missing():
    snap = snapshot(REVIEW, DeadFinnhub(), fred_get({}), date(2026, 12, 12))
    assert snap["session_date"] == "2026-12-11" and snap["indices"] == {}
    assert "Finnhub quotes" in snap["missing"] and any("FRED" in m for m in snap["missing"])


def test_fomc_dates_are_in_order_and_ahead():
    assert FOMC == sorted(FOMC, key=lambda x: x["date"]) and len(FOMC) >= 7
    snap = snapshot(REVIEW, FakeFinnhub(QUIET), fred_get(RATES), date(2026, 12, 11))
    assert snap["calendar"]["fomc"][0]["date"] >= "2026-12-11"


def texts(snap, review=REVIEW, today=date(2026, 6, 10)):
    return " | ".join(i["text"] for i in insights(snap, review, today))


def snap_with(**over):
    s = snapshot(REVIEW, FakeFinnhub(QUIET), fred_get(RATES), date(2026, 12, 11))
    for k, v in over.items():
        s[k].update(v) if isinstance(v, dict) else s.__setitem__(k, v)
    return s


def test_quiet_day_has_no_market_insights():
    assert texts(snap_with()) == ""


def test_breadth_small_caps_rates_and_dollar_triggers():
    assert "few giants" in texts(snap_with(indices={"SPY": 0.01, "RSP": 0.004}))
    assert "few giants" not in texts(snap_with(indices={"SPY": 0.01, "RSP": 0.006}))
    assert "Small companies" in texts(snap_with(indices={"IWM": 0.015, "SPY": 0.002}))
    assert "Small companies" not in texts(snap_with(indices={"IWM": 0.011, "SPY": 0.002}))
    assert "10-year" in texts(snap_with(rates={"10y_change": 0.12}))
    assert "10-year" not in texts(snap_with(rates={"10y_change": 0.08}))
    assert "Short-term rates are above" in texts(snap_with(rates={"curve": -0.2}))
    assert "dollar" in texts(snap_with(dollar={"change_pct": 0.008}))
    assert "dollar" not in texts(snap_with(dollar={"change_pct": 0.005}))


def test_company_insights():
    review = {"portfolio": {"positions": [
        holding("GRO", valuation={"implied_growth": 0.25, "growth": 0.10}),
        holding("INS", insiders={"cluster_buy": True, "buyers": 3, "buy_value": 400000}),
        holding("ACC", accounts={"accruals": 0.15, "dilution": 0.08}),
        holding("TAX", ret_12m=-0.35, mcap=8e8, earnings={"date": "2026-12-15", "days": 4}),
        holding("OK", valuation={"implied_growth": 0.12, "growth": 0.10}, accounts={"accruals": 0.05,
                                                                                    "dilution": 0.01})]},
        "opportunities": []}
    s = snap_with()
    dec = insights(s, review, date(2026, 12, 11))
    by = {i["text"].split(" ")[0]: i for i in dec}
    text = " | ".join(i["text"] for i in dec)
    assert "GRO" in text and "INS" in text and "ACC" in text and "tax-loss" in text.lower()
    assert all("OK" not in i["tickers"] for i in dec)
    assert any("TAX" in i["tickers"] and "results" in i["text"].lower() for i in dec)
    assert all(i["why"] for i in dec)
    june = " | ".join(i["text"] for i in insights(s, review, date(2026, 6, 10)))
    assert "tax-loss" not in june.lower()


def test_snapshot_carries_market_and_holding_news_when_the_client_has_it():
    class NewsFinnhub(FakeFinnhub):
        def market_news(self, limit=20):
            return [{"headline": "h", "source": "s", "url": "https://x", "datetime": 1, "summary": ""}]

        def company_news(self, ticker, start, end, limit=5):
            return [{"headline": ticker, "source": "s", "url": "https://y", "datetime": 1, "summary": ""}]
    snap = snapshot(REVIEW, NewsFinnhub(QUIET), fred_get(RATES), date(2026, 12, 11))
    assert snap["news"][0]["headline"] == "h"
    assert set(snap["company_news"]) == {"HLD"}                 # holdings only, not ideas
    assert "news" not in snapshot(REVIEW, FakeFinnhub(QUIET), fred_get(RATES), date(2026, 12, 11))


def test_session_date_comes_from_the_last_trade_when_known():
    class Timed(FakeFinnhub):
        def quote(self, sym):
            q = super().quote(sym)
            if q and sym == "SPY":
                q["time"] = int(datetime(2026, 12, 11, 21, 0).timestamp() - datetime(1970, 1, 1).timestamp())
            return q
    # Monday 14 Dec as a holiday: Tuesday's run must still say Friday's session
    snap = snapshot(REVIEW, Timed(QUIET), fred_get(RATES), date(2026, 12, 15))
    assert snap["session_date"] == "2026-12-11"
