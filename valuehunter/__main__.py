"""Command line.

  python -m valuehunter review --holdings portfolio/holdings.csv [--screen]
  python -m valuehunter screen
  python -m valuehunter value TICKER --price 12.30
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import report, screen
from .config import PROFILES, profile
from .facts import extract
from .metrics import snapshot
from .portfolio import load, norm_ticker
from .prices import default_chain
from .sec import SecClient
from .daily import finalize
from .enrich import enrich
from .sectors import kind as sector_kind
from .valuation import value
from .verdict import judge

SOURCES = ["SEC EDGAR XBRL company facts and frames (data.sec.gov)"]


def _write(out: str, data: dict) -> None:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, default=str))
    print(f"wrote {path}", file=sys.stderr)


def market_cmd(a) -> int:
    from datetime import datetime, timezone

    from .market import snapshot
    from .marketdata import Finnhub
    path = Path(a.review)
    review = json.loads(path.read_text()) if path.exists() else {}
    now = datetime.now(timezone.utc)
    snap = snapshot(review, Finnhub(), None, now.date(), now=now.replace(tzinfo=None))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(snap, indent=1))
    pct = lambda x: "n/a" if x is None else f"{x * 100:+.2f}%"
    print(f"session {snap['session_date']}: " + ", ".join(f"{k} {pct(v)}" for k, v in snap["indices"].items()))
    print("sectors: " + ", ".join(f"{k} {pct(v)}" for k, v in sorted(snap["sectors"].items(), key=lambda kv: kv[1])))
    r = snap["rates"]
    print(f"10-year {r['10y']} ({r['10y_change']:+.2f}), curve {r['curve']}" if r.get("10y_change") is not None
          else "rates: n/a")
    for s in snap["stocks"]:
        print(f"  {s['ticker']:6} {'held' if s['held'] else 'idea':4} {pct(s['change_pct'])} = market "
              f"{pct(s['market_part'])} + own {pct(s['own_part'])}")
    for i in snap["insights"]:
        print("insight:", i["text"])
    if snap["missing"]:
        print("missing:", "; ".join(snap["missing"]))
    print(f"wrote {a.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="valuehunter", description="Value-investing portfolio review")
    ap.add_argument("--profile", default="aggressive", choices=sorted(PROFILES))
    ap.add_argument("--cache", default=".cache/sec")
    ap.add_argument("--prices", default="portfolio/prices.csv", help="optional ticker,price[,date] file")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("review", help="verdicts for every holding (and optionally a market screen)")
    r.add_argument("--holdings", default="portfolio/holdings.csv")
    r.add_argument("--screen", action="store_true", help="also screen the market for opportunities")
    r.add_argument("--out", default="out/review.json")
    r.add_argument("--top", type=int, default=25)
    r.add_argument("--shortlist", type=int, default=60)
    r.add_argument("--signals", action="store_true",
                   help="add filings, insider trades, accounting flags and price trends (slower)")
    r.add_argument("--state", help="folder with history.json and research.json: adds what changed, "
                                   "the plan and the track record")

    d = sub.add_parser("daily", help="the full daily run: holdings, screen, signals, plan, changes, track record")
    d.add_argument("--holdings", default="portfolio/holdings.csv")
    d.add_argument("--out", default="out/review.json")
    d.add_argument("--state", default="state")
    d.add_argument("--top", type=int, default=25)
    d.add_argument("--shortlist", type=int, default=120)

    s = sub.add_parser("screen", help="market screen only")
    s.add_argument("--out", default="out/review.json")
    s.add_argument("--top", type=int, default=25)
    s.add_argument("--shortlist", type=int, default=60)
    s.add_argument("--include-otc", action="store_true")

    v = sub.add_parser("value", help="quick valuation of one ticker")
    v.add_argument("ticker")
    v.add_argument("--price", type=float)

    m = sub.add_parser("market", help="the day in the market: moves, rates, attribution, calendar, insights")
    m.add_argument("--review", default="out/review.json")
    m.add_argument("--out", default="out/market.json")

    a = ap.parse_args(argv)
    if a.cmd == "market":
        return market_cmd(a)
    p = profile(a.profile)
    sec = SecClient(a.cache)
    chain = default_chain(a.prices)
    notes: list[str] = []

    if a.cmd == "value":
        t = norm_ticker(a.ticker)
        co = sec.companies().get(t)
        if not co:
            print(f"{t}: not in SEC's list of listed companies", file=sys.stderr)
            return 1
        price = a.price or (q.price if (q := chain.quotes([t]).get(t)) else None)
        if price is None:
            print("No price: pass --price or set up a price feed (see README).", file=sys.stderr)
            return 1
        f = extract(sec.companyfacts(co["cik"]))
        sic = sec.submissions(co["cik"]).get("sic")
        sic = int(sic) if sic else None
        snap = snapshot(f, price, sic=sic)
        k = sector_kind(sic, f.investment_company)
        val = value(f, snap, p, kind=k, sic=sic)
        verdict = judge(snap, val, 0.0, p, sic=sic, kind=k)
        print(json.dumps({"ticker": t, "name": co["name"], "price": price, "verdict": verdict.to_dict(),
                          "valuation": val.to_dict(),
                          "metrics": {k: getattr(snap, k) for k in report.METRIC_KEYS}}, indent=1, default=str))
        return 0

    portfolio = None
    held: set[str] = set()
    if a.cmd == "daily":
        a.screen = a.signals = True
    if a.cmd in ("review", "daily"):
        holdings, cash = load(a.holdings)
        held = {h.ticker for h in holdings}
        quotes = chain.quotes([h.ticker for h in holdings if not h.price])
        portfolio = report.review_holdings(holdings, cash, quotes, sec, p)

    scr = None
    bulk = None
    if a.cmd == "screen" or getattr(a, "screen", False):
        bulk = chain.bulk()
        if not bulk:
            notes.append("Market screen skipped: no bulk price feed. Save a Tiingo API key (see README).")
        else:
            scr = screen.run(sec, bulk, p, shortlist=a.shortlist, top=a.top, exclude=held,
                             include_otc=getattr(a, "include_otc", False),
                             log=lambda m: print(m, file=sys.stderr))
            SOURCES.append("Tiingo IEX prices")
    out = report.build(portfolio, scr, p, SOURCES, notes)
    if getattr(a, "signals", False):
        tiingo = next((src for src in chain.providers if getattr(src, "name", "") == "tiingo"), None)
        from .marketdata import Finnhub
        enrich(out, sec, tiingo, log=lambda m: print(m, file=sys.stderr), finnhub=Finnhub())
        SOURCES.append("SEC EDGAR filings and Form 4 insider trades (www.sec.gov)")
        SOURCES.append("Finnhub earnings calendar (finnhub.io)")
    if getattr(a, "state", None):
        finalize(out, a.state, p, prices={t: q.price for t, q in (bulk or {}).items()})
    _write(a.out, out)
    print(report.text_summary(out))
    for n in notes:
        print("note:", n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
