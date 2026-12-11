from types import SimpleNamespace as NS

import pytest

from valuehunter.portfolio import load
from valuehunter.prices import Chain, CsvPrices, FmpPrices, Quote, TiingoPrices


def resp(status, payload):
    return NS(status_code=status, json=lambda: payload)


def test_tiingo_quotes_use_latest_close_and_token_header():
    seen = {}

    def get(url, headers):
        seen["url"], seen["headers"] = url, headers
        return resp(200, [{"date": "2026-12-08T00:00:00Z", "close": 41.5}])

    q = TiingoPrices(key="k", get=get).quotes(["BRK-B"])
    assert q["BRK-B"].price == 41.5 and q["BRK-B"].date == "2026-12-08"
    assert seen["url"].endswith("/tiingo/daily/brk-b/prices")
    assert seen["headers"]["Authorization"] == "Token k"


def test_tiingo_without_key_sends_no_auth_header():
    seen = {}
    TiingoPrices(key=None, get=lambda u, h: seen.update(h) or resp(401, {})).quotes(["X"])
    assert "Authorization" not in seen


def test_tiingo_bulk_maps_all_tickers():
    get = lambda u, h: resp(200, [{"ticker": "abc", "tngoLast": 5.0, "timestamp": "2026-12-09T20:00:00Z"},
                                  {"ticker": "brk-b", "last": None, "prevClose": 400.0, "timestamp": "2026-12-08T20:00:00Z"}])
    b = TiingoPrices(key="k", get=get).bulk()
    assert b["ABC"].price == 5.0 and b["BRK-B"].price == 400.0


def test_fmp_quote():
    q = FmpPrices(key="k", get=lambda u, h: resp(200, [{"symbol": "X", "price": 12.25}])).quotes(["X"])
    assert q["X"].price == 12.25


def test_chain_fills_gaps_from_later_providers(tmp_path):
    p = tmp_path / "p.csv"
    p.write_text("ticker,price,date\nAAA,10,2026-12-01\n")
    later = NS(name="api", quotes=lambda ts: {t: Quote(99.0, "2026-12-09", "api") for t in ts})
    q = Chain([CsvPrices(p), later]).quotes(["aaa", "bbb"])
    assert q["AAA"].price == 10.0 and q["AAA"].source == "file"
    assert q["BBB"].price == 99.0


def test_load_generic_csv_merges_lots_and_reads_cash(tmp_path):
    p = tmp_path / "h.csv"
    p.write_text("Symbol,Quantity,Avg Price,Account\nabc,10,5,IRA\nABC,30,9,Taxable\nCASH,1500,,\nXYZ,2,,\n")
    holdings, cash = load(p)
    by = {h.ticker: h for h in holdings}
    assert cash == 1500
    assert by["ABC"].shares == 40
    assert by["ABC"].cost == pytest.approx((50 + 270) / 40)
    assert by["XYZ"].cost is None


def test_load_broker_style_with_total_cost_and_mark_price(tmp_path):
    p = tmp_path / "ib.csv"
    p.write_text('Financial Instrument,Position,Cost Basis,Mark Price\n"ACME","1,000","$12,500.00",14.1\n')
    (h,), cash = load(p)
    assert h.ticker == "ACME" and h.shares == 1000 and h.cost == 12.5 and h.price == 14.1


def test_load_rejects_unknown_layout(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("foo,bar\n1,2\n")
    with pytest.raises(ValueError):
        load(p)


def test_tickers_are_normalised_to_dash_form(tmp_path):
    p = tmp_path / "h.csv"
    p.write_text("symbol,qty\nbrk.b,1\nBF/B,2\n")
    holdings, _ = load(p)
    assert [h.ticker for h in holdings] == ["BRK-B", "BF-B"]


def test_tiingo_bulk_drops_stale_quotes():
    get = lambda u, h: resp(200, [{"ticker": "new", "last": 5.0, "timestamp": "2026-12-10T20:00:00Z"},
                                  {"ticker": "old", "last": 9.0, "timestamp": "2026-09-30T20:00:00Z"}])
    b = TiingoPrices(key="k", get=get).bulk()
    assert "NEW" in b and "OLD" not in b


def test_price_feed_network_errors_mean_no_price_not_a_crash(tmp_path):
    import requests

    def get(url, headers):
        raise requests.ConnectionError("down")

    t = TiingoPrices(key="k", get=get)
    assert t.quotes(["AAA"]) == {}
    assert t.bulk() == {}
    assert t.history("AAA", cache_dir=tmp_path) == []
    assert FmpPrices(key="k", get=get).quotes(["AAA"]) == {}


def test_a_bad_price_in_the_prices_file_is_skipped(tmp_path):
    f = tmp_path / "prices.csv"
    f.write_text("ticker,price\nAAA,n/a\nBBB,$1,234.50\n")
    q = CsvPrices(f).quotes(["AAA", "BBB"])
    assert "AAA" not in q
