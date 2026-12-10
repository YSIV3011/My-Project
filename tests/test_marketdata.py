from datetime import date

from valuehunter.marketdata import Finnhub, flag_earnings, fred


class Resp:
    def __init__(self, status=200, data=None, text=""):
        self.status_code, self._data, self.text = status, data, text

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


def fake(routes):
    calls = []

    def get(url, headers):
        calls.append((url, headers))
        for key, resp in routes.items():
            if key in url:
                return resp
        return Resp(404)
    get.calls = calls
    return get


def test_quote_parses_price_and_change():
    g = fake({"/quote?symbol=SPY": Resp(data={"c": 606.0, "pc": 600.0, "dp": 1.0})})
    q = Finnhub(get=g).quote("SPY")
    assert q == {"price": 606.0, "prev": 600.0, "change_pct": 0.01}
    assert g.calls[0][1]["X-Finnhub-Token"] == "proxy-injected"


def test_unknown_symbol_and_rate_limit_return_none():
    assert Finnhub(get=fake({"/quote": Resp(data={"c": 0, "pc": 0})})).quote("ZZZZ") is None
    assert Finnhub(get=fake({"/quote": Resp(429)})).quote("SPY") is None
    assert Finnhub(get=fake({"/calendar/earnings": Resp(500)})).earnings(date(2026, 12, 10), date(2026, 12, 24)) == {}
    assert Finnhub(get=fake({})).market_news() == []


def test_earnings_calendar_and_news():
    cal = {"earningsCalendar": [{"symbol": "AAA", "date": "2026-12-13", "hour": "amc"},
                                {"symbol": "BBB", "date": "2026-12-20", "hour": "bmo"}]}
    news = [{"headline": "Fed holds", "source": "Reuters", "url": "u", "datetime": 1765360800, "summary": "s",
             "category": "top news", "image": ""}] * 30
    f = Finnhub(get=fake({"/calendar/earnings": Resp(data=cal), "/news?category=general": Resp(data=news),
                          "/company-news": Resp(data=news[:2])}))
    e = f.earnings(date(2026, 12, 10), date(2026, 12, 24))
    assert e["AAA"] == {"date": "2026-12-13", "hour": "amc"}
    m = f.market_news(limit=20)
    assert len(m) == 20 and set(m[0]) == {"headline", "source", "url", "datetime", "summary"}
    assert len(f.company_news("AAA", date(2026, 12, 1), date(2026, 12, 10))) == 2


def test_fred_skips_missing_values():
    csv = "observation_date,DGS10\n2026-12-08,4.90\n2026-12-09,.\n2026-12-10,4.92\n"
    assert fred("DGS10", get=fake({"fredgraph.csv?id=DGS10": Resp(text=csv)})) == [("2026-12-08", 4.90),
                                                                                    ("2026-12-10", 4.92)]
    assert fred("DGS10", get=fake({})) == []


def test_results_due_within_two_weeks_are_flagged():
    items = [{"ticker": "AAA", "evidence_against": []}, {"ticker": "BBB"}, {"ticker": "CCC"}]
    cal = {"AAA": {"date": "2026-12-13", "hour": "amc"}, "BBB": {"date": "2026-12-30", "hour": ""}}
    flag_earnings(items, cal, date(2026, 12, 10))
    assert items[0]["earnings"] == {"date": "2026-12-13", "days": 3}
    assert "Reports results in 3 days: the price can jump either way" in items[0]["evidence_against"]
    assert "earnings" not in items[1] and "earnings" not in items[2]


def test_a_malformed_earnings_date_is_skipped_not_fatal():
    items = [{"ticker": "AAA"}, {"ticker": "BBB"}]
    flag_earnings(items, {"AAA": {"date": "2026-13-45"}, "BBB": {"date": "2026-12-12"}}, date(2026, 12, 10))
    assert "earnings" not in items[0] and items[1]["earnings"]["days"] == 2


def test_quote_keeps_the_time_of_the_last_trade():
    g = fake({"/quote?symbol=SPY": Resp(data={"c": 606.0, "pc": 600.0, "t": 1765486800})})
    assert Finnhub(get=g).quote("SPY")["time"] == 1765486800
