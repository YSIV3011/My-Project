"""Free market data: Finnhub (quotes, earnings calendar, news) and FRED (rates, oil, the dollar, VIX).

The Finnhub key never appears here: the cloud environment's proxy adds it to requests for finnhub.io.
Every call returns None or an empty result on any error, so a missing source never stops the review.
"""
from __future__ import annotations

import csv
import io
from datetime import date

from .prices import Get, _default_get

FINNHUB = "https://finnhub.io/api/v1"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
EARNINGS_WINDOW = 14


def _json(get: Get, url: str, headers: dict):
    try:
        r = get(url, headers)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def _story(x: dict) -> dict:
    return {k: x.get(k) for k in ("headline", "source", "url", "datetime", "summary")}


class Finnhub:
    def __init__(self, get: Get | None = None):
        self.get = get or _default_get
        self.headers = {"X-Finnhub-Token": "proxy-injected"}

    def _call(self, path: str):
        return _json(self.get, f"{FINNHUB}{path}", self.headers)

    def quote(self, sym: str) -> dict | None:
        """Last price, previous close and the day's change as a fraction (0.01 = up 1%)."""
        d = self._call(f"/quote?symbol={sym}")
        if not isinstance(d, dict) or not d.get("c") or not d.get("pc"):
            return None
        q = {"price": d["c"], "prev": d["pc"], "change_pct": round(d["c"] / d["pc"] - 1, 6)}
        if isinstance(d.get("t"), (int, float)) and d["t"] > 0:
            q["time"] = int(d["t"])                    # when the last price was set (unix seconds)
        return q

    def earnings(self, start: date, end: date) -> dict[str, dict]:
        d = self._call(f"/calendar/earnings?from={start.isoformat()}&to={end.isoformat()}")
        rows = (d or {}).get("earningsCalendar") if isinstance(d, dict) else None
        return {x["symbol"]: {"date": x.get("date"), "hour": x.get("hour") or ""}
                for x in rows or [] if x.get("symbol") and x.get("date")}

    def company_news(self, ticker: str, start: date, end: date, limit: int = 5) -> list[dict]:
        d = self._call(f"/company-news?symbol={ticker}&from={start.isoformat()}&to={end.isoformat()}")
        return [_story(x) for x in d[:limit]] if isinstance(d, list) else []

    def market_news(self, limit: int = 20) -> list[dict]:
        d = self._call("/news?category=general")
        return [_story(x) for x in d[:limit]] if isinstance(d, list) else []


def fred(series: str, get: Get | None = None) -> list[tuple[str, float]]:
    """A FRED series as (date, value) pairs, oldest first; days with no value ('.') are skipped."""
    try:
        r = (get or _default_get)(FRED + series, {})
        if r.status_code != 200:
            return []
        rows = list(csv.reader(io.StringIO(r.text)))[1:]
    except Exception:
        return []
    out = []
    for row in rows:
        try:
            out.append((row[0], float(row[1])))
        except (ValueError, IndexError):
            continue
    return out


def flag_earnings(items: list[dict], calendar: dict[str, dict], today: date, within: int = EARNINGS_WINDOW) -> None:
    """Mark stocks that report results soon: the price can jump either way on the day."""
    for it in items:
        e = calendar.get(it.get("ticker"))
        if not e:
            continue
        try:
            days = (date.fromisoformat(e["date"]) - today).days
        except (TypeError, ValueError):
            continue                                  # a bad date from the feed never stops the review
        if 0 <= days <= within:
            it["earnings"] = {"date": e["date"], "days": days}
            line = f"Reports results in {days} days: the price can jump either way"
            target = it.setdefault("evidence_against", [])
            if line not in target:
                target.append(line)
