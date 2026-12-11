"""Share prices. Providers are tried in order; the first that knows a ticker wins.

- CsvPrices: a file you control (ticker,price[,date]); also how prices from the
  Interactive Brokers connector are handed in.
- TiingoPrices / FmpPrices: free-tier APIs. The key comes from TIINGO_API_KEY / FMP_API_KEY,
  or, in a Claude cloud session where the key was saved as a network secret, the proxy adds it.
"""
from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Iterable, Protocol

import requests

from .portfolio import norm_ticker

Get = Callable[[str, dict], "requests.Response"]


@dataclass
class Quote:
    price: float
    date: str
    source: str


class Provider(Protocol):
    name: str

    def quotes(self, tickers: Iterable[str]) -> dict[str, Quote]: ...


def _default_get(url: str, headers: dict) -> requests.Response:
    return requests.get(url, headers=headers, timeout=30)


class _Failed:
    """Stands in for a response when the request itself failed: callers already treat non-200 as no data."""
    status_code = 599

    def json(self):
        return []


def _safe(get: Get) -> Get:
    def call(url: str, headers: dict):
        try:
            r = get(url, headers)
            r.json()  # a body that is not JSON counts as a failure too
            return r
        except (requests.RequestException, ValueError):
            return _Failed()
    return call


def tiingo_symbol(t: str) -> str:
    return norm_ticker(t).lower()


class CsvPrices:
    name = "file"

    def __init__(self, path: str | Path):
        self.rows: dict[str, Quote] = {}
        with open(path, newline="") as fh:
            for row in csv.DictReader(fh):
                row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                t = norm_ticker(row.get("ticker") or row.get("symbol") or "")
                try:
                    px = float((row.get("price") or "").replace(",", "").replace("$", ""))
                except ValueError:
                    continue                      # "n/a" or a blank: no price for that row
                if t and px > 0:
                    self.rows[t] = Quote(px, row.get("date") or date.today().isoformat(), self.name)

    def quotes(self, tickers):
        return {t: self.rows[t] for t in tickers if t in self.rows}


class TiingoPrices:
    name = "tiingo"
    base = "https://api.tiingo.com"

    def __init__(self, key: str | None = None, get: Get | None = None):
        self.key = key or os.environ.get("TIINGO_API_KEY")
        self.get = _safe(get or _default_get)

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.key:
            h["Authorization"] = f"Token {self.key}"
        return h

    def bulk(self) -> dict[str, Quote]:
        """Latest IEX price for every ticker in one request."""
        r = self.get(f"{self.base}/iex/", self._headers())
        if r.status_code != 200:
            return {}
        out = {}
        for row in r.json():
            px = row.get("tngoLast") or row.get("last") or row.get("prevClose")
            when = str(row.get("timestamp") or "")[:10]
            if px and when:
                out[norm_ticker(str(row["ticker"]))] = Quote(float(px), when, self.name)
        if not out:
            return out
        # the feed also lists delisted and foreign tickers with months-old prices: keep the last week only
        newest = date.fromisoformat(max(q.date for q in out.values()))
        cutoff = (newest - timedelta(days=7)).isoformat()
        return {t: q for t, q in out.items() if q.date >= cutoff}

    def quotes(self, tickers):
        out = {}
        for t in tickers:
            r = self.get(f"{self.base}/tiingo/daily/{tiingo_symbol(t)}/prices", self._headers())
            if r.status_code == 200 and (rows := r.json()):
                row = rows[-1]
                px = row.get("adjClose") if row.get("close") is None else row["close"]
                if px:
                    out[t] = Quote(float(px), str(row.get("date", ""))[:10], self.name)
        return out

    def history(self, ticker: str, days: int = 400, cache_dir: str | Path = ".cache/tiingo") -> list[tuple[str, float]]:
        """Daily adjusted closes, oldest first, cached for the day (the free plan allows ~50 requests an hour)."""
        import gzip
        import json
        today = date.today().isoformat()
        path = Path(cache_dir) / f"{tiingo_symbol(ticker)}_{today}.json.gz"
        if path.exists():
            with gzip.open(path, "rt") as fh:
                return [tuple(x) for x in json.load(fh)]
        start = (date.today() - timedelta(days=days)).isoformat()
        r = self.get(f"{self.base}/tiingo/daily/{tiingo_symbol(ticker)}/prices?startDate={start}", self._headers())
        if r.status_code != 200:
            return []
        rows = [(str(x["date"])[:10], float(x.get("adjClose") or x.get("close")))
                for x in r.json() if (x.get("adjClose") or x.get("close"))]
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt") as fh:
            json.dump(rows, fh)
        return rows


class FmpPrices:
    name = "fmp"
    base = "https://financialmodelingprep.com/stable"

    def __init__(self, key: str | None = None, get: Get | None = None):
        self.key = key or os.environ.get("FMP_API_KEY")
        self.get = _safe(get or _default_get)

    def quotes(self, tickers):
        out = {}
        headers = {"apikey": self.key} if self.key else {}
        for t in tickers:
            r = self.get(f"{self.base}/quote?symbol={norm_ticker(t)}", headers)
            if r.status_code == 200 and (rows := r.json()):
                row = rows[0]
                if row.get("price"):
                    out[t] = Quote(float(row["price"]), date.today().isoformat(), self.name)
        return out


class Chain:
    name = "chain"

    def __init__(self, providers: list):
        self.providers = providers

    def quotes(self, tickers):
        want, out = [norm_ticker(t) for t in tickers], {}
        for p in self.providers:
            missing = [t for t in want if t not in out]
            if not missing:
                break
            try:
                out.update(p.quotes(missing))
            except requests.RequestException:
                continue
        return out

    def bulk(self) -> dict[str, Quote]:
        for p in self.providers:
            if hasattr(p, "bulk"):
                try:
                    if got := p.bulk():
                        return got
                except requests.RequestException:
                    continue
        return {}


def default_chain(price_file: str | Path | None = None, sources: Iterable[str] = ("tiingo", "fmp")) -> Chain:
    providers: list = []
    if price_file and Path(price_file).exists():
        providers.append(CsvPrices(price_file))
    for s in sources:
        providers.append({"tiingo": TiingoPrices, "fmp": FmpPrices}[s]())
    return Chain(providers)
