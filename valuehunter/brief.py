"""The written market brief (out/brief.json) and the check it must pass before it is published.

Claude writes the brief from the market snapshot and sourced news; this check makes sure every driver
names a source, every holding is covered, and the shape matches what the app reads.

    python -m valuehunter.brief check out/brief.json out/market.json
"""
from __future__ import annotations

import json
import sys

EDITIONS = ("morning", "preopen")
SHAPE = {"drivers": ("title", "what", "why_it_matters", "source"),
         "your_stocks": ("ticker", "what_happened", "changes_call", "note"),
         "insights": ("text", "why", "tickers"),
         "watch": ("when", "what", "why")}


def check(doc: dict, market: dict | None = None) -> list[str]:
    """Problems with the brief; an empty list means it is fit to publish."""
    problems = []
    for k in ("date", "headline"):
        if not isinstance(doc.get(k), str) or not doc[k].strip():
            problems.append(f"missing {k}")
    if doc.get("edition") not in EDITIONS:
        problems.append(f"edition must be one of {', '.join(EDITIONS)}, not {doc.get('edition')!r}")
    summary = doc.get("summary")
    if not isinstance(summary, list) or not summary or not all(isinstance(s, str) and s for s in summary):
        problems.append("summary must be a non-empty list of sentences")
    for part, keys in SHAPE.items():
        rows = doc.get(part)
        if not isinstance(rows, list):
            problems.append(f"{part} must be a list")
            continue
        for i, row in enumerate(rows):
            gone = [k for k in keys if k not in (row or {})]
            if gone:
                problems.append(f"{part}[{i}] is missing {', '.join(gone)}")
    for i, d in enumerate(doc.get("drivers") or []):
        src = (d or {}).get("source") or {}
        if not src.get("name") or not str(src.get("url", "")).startswith("https://"):
            problems.append(f"drivers[{i}] needs a source with a name and an https link")
    for i, s in enumerate(doc.get("your_stocks") or []):
        if "changes_call" in (s or {}) and not isinstance(s["changes_call"], bool):
            problems.append(f"your_stocks[{i}].changes_call must be true or false")
    if market:
        covered = {(s or {}).get("ticker") for s in doc.get("your_stocks") or []}
        for s in market.get("stocks") or []:
            if s.get("held") and s["ticker"] not in covered:
                problems.append(f"your_stocks has nothing on {s['ticker']}, which you hold")
    return problems


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 2 or argv[0] != "check":
        print("usage: python -m valuehunter.brief check out/brief.json [out/market.json]", file=sys.stderr)
        return 2
    doc = json.loads(open(argv[1]).read())
    market = json.loads(open(argv[2]).read()) if len(argv) > 2 else None
    problems = check(doc, market)
    for p in problems:
        print("problem:", p)
    print("brief ok" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
