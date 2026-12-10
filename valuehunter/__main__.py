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
from .valuation import value
from .verdict import judge

SOURCES = ["SEC EDGAR XBRL company facts and frames (data.sec.gov)"]


def _write(out: str, data: dict) -> None:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, default=str))
    print(f"wrote {path}", file=sys.stderr)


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

    s = sub.add_parser("screen", help="market screen only")
    s.add_argument("--out", default="out/review.json")
    s.add_argument("--top", type=int, default=25)
    s.add_argument("--shortlist", type=int, default=60)
    s.add_argument("--include-otc", action="store_true")

    v = sub.add_parser("value", help="quick valuation of one ticker")
    v.add_argument("ticker")
    v.add_argument("--price", type=float)

    a = ap.parse_args(argv)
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
        snap = snapshot(f, price)
        val = value(f, snap, p)
        sic = sec.submissions(co["cik"]).get("sic")
        verdict = judge(snap, val, 0.0, p, sic=int(sic) if sic else None)
        print(json.dumps({"ticker": t, "name": co["name"], "price": price, "verdict": verdict.to_dict(),
                          "valuation": val.to_dict(),
                          "metrics": {k: getattr(snap, k) for k in report.METRIC_KEYS}}, indent=1, default=str))
        return 0

    portfolio = None
    held: set[str] = set()
    if a.cmd == "review":
        holdings, cash = load(a.holdings)
        held = {h.ticker for h in holdings}
        quotes = chain.quotes([h.ticker for h in holdings if not h.price])
        portfolio = report.review_holdings(holdings, cash, quotes, sec, p)

    scr = None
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
    _write(a.out, out)
    print(report.text_summary(out))
    for n in notes:
        print("note:", n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
