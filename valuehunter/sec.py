"""Small SEC EDGAR client: company list, companyfacts, submissions and frames, cached on disk.

SEC asks automated clients to identify themselves and to stay under 10 requests a second.
Set SEC_USER_AGENT to "<your app> <your contact email>"; a generic one is used otherwise.
"""
from __future__ import annotations

import gzip
import json
import os
import time
from pathlib import Path
from typing import Callable

import requests

DEFAULT_UA = "valuehunter/0.1 personal-research research@example.com"
BASE_DATA = "https://data.sec.gov"
BASE_WWW = "https://www.sec.gov"

Fetch = Callable[[str], dict]


class SecError(RuntimeError):
    pass


class SecClient:
    def __init__(self, cache_dir: str | Path = ".cache/sec", user_agent: str | None = None,
                 fetch: Fetch | None = None, min_interval: float = 0.125):
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.ua = user_agent or os.environ.get("SEC_USER_AGENT") or DEFAULT_UA
        self._fetch = fetch or self._http_get
        self._min_interval = min_interval
        self._last = 0.0
        self._session: requests.Session | None = None

    # ---- transport -------------------------------------------------------
    def _http_get(self, url: str) -> dict:
        if self._session is None:
            self._session = requests.Session()
            self._session.headers.update({"User-Agent": self.ua, "Accept-Encoding": "gzip, deflate"})
        delay = 1.0
        for attempt in range(5):
            wait = self._min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            r = self._session.get(url, timeout=60)
            if r.status_code == 404:
                raise SecError(f"not found: {url}")
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(delay)
                delay *= 2
                continue
            r.raise_for_status()
            return r.json()
        raise SecError(f"SEC kept refusing {url} (rate limited or down)")

    def _cached(self, name: str, url: str, max_age_h: float) -> dict:
        path = self.cache / f"{name}.json.gz"
        if path.exists() and (time.time() - path.stat().st_mtime) < max_age_h * 3600:
            with gzip.open(path, "rt") as fh:
                return json.load(fh)
        data = self._fetch(url)
        tmp = path.with_suffix(".tmp")
        with gzip.open(tmp, "wt") as fh:
            json.dump(data, fh)
        tmp.replace(path)
        return data

    # ---- endpoints -------------------------------------------------------
    def companies(self) -> dict[str, dict]:
        """ticker -> {cik, name, exchange} for every SEC-registered listed company."""
        raw = self._cached("company_tickers_exchange", f"{BASE_WWW}/files/company_tickers_exchange.json", 24 * 7)
        fields = raw["fields"]
        out: dict[str, dict] = {}
        for row in raw["data"]:
            rec = dict(zip(fields, row))
            t = str(rec.get("ticker") or "").upper()
            if t and t not in out:
                out[t] = {"cik": int(rec["cik"]), "name": rec.get("name", ""), "exchange": rec.get("exchange") or ""}
        return out

    def companyfacts(self, cik: int) -> dict:
        return self._cached(f"facts_{cik:010d}", f"{BASE_DATA}/api/xbrl/companyfacts/CIK{cik:010d}.json", 24)

    def submissions(self, cik: int) -> dict:
        """Company profile: SIC code, industry, exchanges. Filing lists are dropped to save space."""
        path_name = f"subm_{cik:010d}"
        data = self._cached(path_name, f"{BASE_DATA}/submissions/CIK{cik:010d}.json", 24 * 7)
        return {k: data.get(k) for k in ("cik", "name", "sic", "sicDescription", "tickers", "exchanges", "fiscalYearEnd")}

    def filings(self, cik: int, max_age_h: float = 12) -> list[dict]:
        """Recent filings, newest first: form, filing date, accession number, main document and 8-K items."""
        data = self._cached(f"filings_{cik:010d}", f"{BASE_DATA}/submissions/CIK{cik:010d}.json", max_age_h)
        rec = (data.get("filings") or {}).get("recent") or {}
        keys = ("form", "filingDate", "accessionNumber", "primaryDocument", "items")
        n = len(rec.get("form") or [])
        return [{k: (rec.get(k) or [None] * n)[i] for k in keys} for i in range(n)]

    def text(self, url: str, name: str) -> str:
        """A filing document as text, cached for good (filed documents don't change)."""
        path = self.cache / "docs" / f"{name}.gz"
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                return fh.read()
        body = self._fetch_text(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            fh.write(body)
        return body

    def _fetch_text(self, url: str) -> str:
        if self._session is None:
            self._session = requests.Session()
            self._session.headers.update({"User-Agent": self.ua, "Accept-Encoding": "gzip, deflate"})
        delay = 1.0
        for _ in range(5):
            wait = self._min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            r = self._session.get(url, timeout=60)
            if r.status_code == 404:
                raise SecError(f"not found: {url}")
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(delay)
                delay *= 2
                continue
            r.raise_for_status()
            return r.text
        raise SecError(f"SEC kept refusing {url} (rate limited or down)")

    def frame(self, concept: str, unit: str, period: str, taxonomy: str = "us-gaap") -> list[dict]:
        """One concept for every company for one period, e.g. ("OperatingIncomeLoss", "USD", "CY2025")."""
        try:
            data = self._cached(f"frame_{taxonomy}_{concept}_{unit}_{period}",
                                f"{BASE_DATA}/api/xbrl/frames/{taxonomy}/{concept}/{unit}/{period}.json", 24)
        except SecError:
            return []
        return data.get("data", [])
