"""Glue between the claude.ai app and the engine.

  python -m valuehunter.sync holdings <db_list output file> [--out portfolio/holdings.csv]
      Turn the app's saved holdings (collection "holdings") into the engine's CSV.
  python -m valuehunter.sync annotate out/review.json notes.json
      Add Claude's research notes ({"TICKER": ["note", ...]}) to a review before publishing.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
from datetime import date
from pathlib import Path


def read_docs(path: str | Path) -> list[dict]:
    """Accepts JSON lines or a JSON array; each item is a document or {"id", "data", ...}."""
    text = Path(path).read_text().strip()
    items = json.loads(text) if text.startswith("[") else [json.loads(l) for l in text.splitlines() if l.strip().startswith("{")]
    out = []
    for it in items:
        doc = it.get("data", it) if isinstance(it, dict) else None
        if isinstance(doc, dict) and doc.get("ticker"):
            out.append(doc)
    return out


def write_holdings(docs: list[dict], out: str | Path) -> int:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ticker", "shares", "cost", "thesis"])
        for d in sorted(docs, key=lambda d: d["ticker"]):
            w.writerow([d["ticker"], d.get("shares", ""), "" if d.get("cost") is None else d["cost"], d.get("thesis", "")])
    return len(docs)


def last_holdings(review_path: str | Path, out: str | Path) -> int:
    """Holdings from a previous review (share counts, cost, cash), without prices, so the engine
    prices them fresh. The fallback when the broker can't be read: trades since then are missed."""
    review = json.loads(Path(review_path).read_text())
    port = review.get("portfolio") or {}
    rows = [p for p in port.get("positions") or [] if p.get("ticker") and p.get("shares")]
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ticker", "shares", "cost", "account"])
        for p in rows:
            w.writerow([p["ticker"], p["shares"], "" if p.get("cost") is None else p["cost"], p.get("account") or ""])
        if port.get("cash"):
            w.writerow(["CASH", round(float(port["cash"]), 2), "", ""])
    return len(rows)


def annotate(review_path: str | Path, notes_path: str | Path) -> int:
    """Attach research to each stock. A ticker maps to a list of notes, or to
    {"verdict": "ok" | "caution" | "set_aside", "notes": [...]}. An opportunity set aside
    (its figures no longer describe the business: a spin-off, a lost contract, a pending deal)
    moves from `opportunities` to `set_aside`; a holding only gets the verdict, never removed."""
    review = json.loads(Path(review_path).read_text())
    raw = {k.upper(): v for k, v in json.loads(Path(notes_path).read_text()).items()}
    n = 0

    def apply(item):
        nonlocal n
        entry = raw.get(item["ticker"])
        if entry is None:
            return None
        if isinstance(entry, dict):
            notes, verdict = entry.get("notes", []), entry.get("verdict")
        else:
            notes, verdict = entry, None
        for note in notes:
            item.setdefault("research", []).append(note)
            n += 1
        if verdict:
            item["research_verdict"] = verdict
        return verdict

    for item in (review.get("portfolio") or {}).get("positions", []):
        apply(item)
    if review.get("opportunities") is not None:
        keep = []
        for item in review["opportunities"]:
            (review.setdefault("set_aside", []) if apply(item) == "set_aside" else keep).append(item)
        review["opportunities"] = keep
    Path(review_path).write_text(json.dumps(review, indent=1, default=str))
    return n


def archive(review_path: str | Path, history_dir: str | Path = "out/history") -> Path:
    dst = Path(history_dir) / f"review-{date.today().isoformat()}.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(review_path, dst)
    return dst


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="valuehunter.sync")
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("holdings")
    h.add_argument("docs")
    h.add_argument("--out", default="portfolio/holdings.csv")
    lh = sub.add_parser("last-holdings", help="holdings from a previous review, to be priced fresh")
    lh.add_argument("review")
    lh.add_argument("--out", default="portfolio/holdings.csv")
    a = sub.add_parser("annotate")
    a.add_argument("review")
    a.add_argument("notes")
    q = sub.add_parser("research", help="record today's news check in the ledger and refresh the review")
    q.add_argument("review")
    q.add_argument("notes")
    q.add_argument("--state", default="state")
    q.add_argument("--profile", default="aggressive")
    r = sub.add_parser("archive")
    r.add_argument("review", nargs="?", default="out/review.json")
    args = ap.parse_args(argv)
    if args.cmd == "holdings":
        print(f"wrote {write_holdings(read_docs(args.docs), args.out)} holdings to {args.out}")
    elif args.cmd == "last-holdings":
        print(f"wrote {last_holdings(args.review, args.out)} holdings (plus cash) to {args.out}; prices will be fetched")
    elif args.cmd == "annotate":
        print(f"added {annotate(args.review, args.notes)} notes")
    elif args.cmd == "research":
        from .config import profile
        from .daily import finalize, load_json, update_ledger
        state = Path(args.state)
        ledger = update_ledger(load_json(state / "research.json", {}), json.loads(Path(args.notes).read_text()),
                               date.today().isoformat())
        state.mkdir(parents=True, exist_ok=True)
        (state / "research.json").write_text(json.dumps(ledger, indent=1))
        review = json.loads(Path(args.review).read_text())
        finalize(review, state, profile(args.profile))
        Path(args.review).write_text(json.dumps(review, indent=1, default=str))
        left = review.get("research_queue") or []
        print(f"ledger has {len(ledger)} stocks; still to check: {', '.join(left) if left else 'none'}")
    else:
        print(f"saved {archive(args.review)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
