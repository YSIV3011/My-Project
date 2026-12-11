"""Day-to-day continuity. The cloud machine is wiped between runs, so two small files carry the memory,
kept next to the app's data (published with it, read back at the start of the next run):

  history.json   every review's prices, verdicts and estimates; every idea ever flagged, when and at what
                 price, and when it was dropped and why (a model portfolio: buy when flagged, sell when dropped)
  research.json  the news-check ledger: per stock, the verdict and dated notes, and when it was last checked

finalize() applies the ledger, builds the plan, works out what changed since the last review and scores
every past idea against the S&P 500 over the same days."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from .config import Profile
from .explain import one_line, would_change
from .method_log import METHOD_LOG
from .plan import conviction, discount_hold, make_plan, trend_hold
from .sectors import kind as sector_kind
from .verdict import judge

RECHECK_DAYS = 7          # re-check news on a stock at least this often
FALL_RECHECK = -0.20      # a stock this far below its price at the last news check is checked again
BIG_MOVE = 0.07           # a price move worth mentioning between reviews


def load_json(path: str | Path, default):
    """A missing, empty or damaged file gives the default: losing a day's memory beats losing the review."""
    p = Path(path)
    if not (p.exists() and p.stat().st_size):
        return default
    try:
        data = json.loads(p.read_text())
    except ValueError:
        return default
    return data if isinstance(data, type(default)) else default


EPISODE_KEYS = ("first_date", "first_price", "first_spy", "last_date", "last_price", "last_spy",
                "dropped_date", "drop_reason")


def _reopen(rec: dict, fresh: dict) -> dict:
    """An idea flagged again after it was dropped: keep the closed round trip, then start a new one."""
    past = rec.get("past", []) + [{k: rec[k] for k in EPISODE_KEYS if k in rec}]
    return {**fresh, "past": past}


def _episodes(rec: dict):
    yield from rec.get("past", [])
    yield rec


def update_ledger(ledger: dict, notes: dict, today: str) -> dict:
    """Merge today's research (ticker -> list of notes, or {"verdict", "notes"}) into the ledger."""
    for t, entry in notes.items():
        t = t.upper()
        if isinstance(entry, dict):
            texts, verdict = entry.get("notes", []), entry.get("verdict")
        else:
            texts, verdict = entry, None
        rec = ledger.setdefault(t, {"verdict": None, "notes": [], "checked": None, "verdict_history": []})
        if verdict and verdict != rec.get("verdict"):
            rec["verdict_history"].append({"date": today, "verdict": verdict})
            rec["verdict"] = verdict
        known = {n["text"] for n in rec["notes"]}
        rec["notes"] = [{"date": today, "text": x} for x in texts if x not in known] + rec["notes"]
        rec["notes"] = rec["notes"][:12]
        rec["checked"] = today
    return ledger


def _price_on(history: dict | None, day: str, ticker: str) -> float | None:
    """The stock's price at the review on `day` (or the latest review before it)."""
    days = sorted(d for d in (history or {}).get("days", {}) if d <= day)
    for d in reversed(days):
        rec = history["days"][d]
        x = (rec.get("positions") or {}).get(ticker) or (rec.get("ideas") or {}).get(ticker)
        if x and x.get("price"):
            return x["price"]
    return None


def apply_ledger(review: dict, ledger: dict, today: str, history: dict | None = None) -> None:
    """Carry each stock's latest research into today's review; ideas set aside move to their own list.
    A stock that fell 20% or more since its last news check is due again: the story may have broken."""
    def apply(item):
        rec = ledger.get(item["ticker"])
        if not rec:
            item["research_due"] = True
            return None
        item["research"] = [f"{n['date']}: {n['text']}" for n in rec["notes"][:4]]
        item["research_verdict"] = rec.get("verdict")
        item["research_checked"] = rec.get("checked")
        age = (date.fromisoformat(today) - date.fromisoformat(rec["checked"])).days if rec.get("checked") else 999
        item["research_due"] = age >= RECHECK_DAYS
        then = _price_on(history, rec["checked"], item["ticker"]) if rec.get("checked") else None
        item.pop("fell_since_check", None)
        if then and item.get("price") and item["price"] / then - 1 <= FALL_RECHECK:
            item["fell_since_check"] = round(item["price"] / then - 1, 4)
            item["research_due"] = True
        return rec.get("verdict")

    for pos in (review.get("portfolio") or {}).get("positions") or []:
        apply(pos)
    opps = review.get("opportunities")
    if opps is not None:
        keep, aside = [], [x for x in review.get("set_aside") or [] if x["ticker"] not in {o["ticker"] for o in opps}]
        for o in opps:
            (aside if apply(o) == "set_aside" else keep).append(o)
        review["opportunities"], review["set_aside"] = keep, aside


def rerank(review: dict) -> None:
    """Conviction depends on the news check, so rank again once the ledger is applied."""
    for item in ((review.get("portfolio") or {}).get("positions") or []) + (review.get("opportunities") or []):
        if item.get("valuation") is not None:
            item["conviction"], item["conviction_why"] = conviction(item)
    opps = review.get("opportunities") or []
    for o in opps:
        o["rank_score"] = round(o.get("score", 0) * o.get("conviction", 1.0), 1)
    opps.sort(key=lambda o: o["rank_score"], reverse=True)


def research_queue(review: dict) -> list[str]:
    """Stocks whose news check is missing or stale, or that moved or filed something since the last review."""
    out = []
    for item in ((review.get("portfolio") or {}).get("positions") or []) + (review.get("opportunities") or []):
        if item.get("valuation") is None:
            continue
        if item.get("research_due") or item.get("changed"):
            out.append(item["ticker"])
    return out


def changes(review: dict, history: dict, today: str) -> list[dict]:
    days = sorted(d for d in history.get("days", {}) if d < today)
    if not days:
        return [{"kind": "first", "text": "First review: from tomorrow this panel shows what changed."}]
    prev = history["days"][days[-1]]
    out = []
    screened = review.get("opportunities") is not None
    ideas_now = {o["ticker"]: o for o in review.get("opportunities") or []}
    # compare ideas with the last day that had a screen; a day without one says nothing about ideas
    ideas_prev = next((history["days"][d]["ideas"] for d in reversed(days)
                       if history["days"][d].get("ideas") is not None), {}) if screened else {}
    for t, o in (ideas_now.items() if screened else ()):
        if t not in ideas_prev:
            o["changed"] = True
            out.append({"kind": "new_idea", "ticker": t,
                        "text": f"New idea: {t} ({o.get('name', '')}) trades {o['mos']:.0%} below its estimated value"})
    aside = {x["ticker"] for x in review.get("set_aside") or []}
    for t, rec in (ideas_prev.items() if screened else ()):
        if t in ideas_now:
            continue
        why = "set aside after the news check" if t in aside else "no longer passes the checks (price, value or risk moved)"
        out.append({"kind": "dropped_idea", "ticker": t, "text": f"Dropped idea: {t}, {why}"})
    pos_prev = prev.get("positions", {})
    for p in (review.get("portfolio") or {}).get("positions") or []:
        t, was = p["ticker"], pos_prev.get(p["ticker"])
        if was is None:
            out.append({"kind": "new_holding", "ticker": t, "text": f"New holding: {t}"})
            continue
        if was.get("action") != p.get("action"):
            p["changed"] = True
            out.append({"kind": "verdict", "ticker": t,
                        "text": f"{t}: verdict changed from {was.get('action')} to {p.get('action')}"})
    for item in list((review.get("portfolio") or {}).get("positions") or []) + list(ideas_now.values()):
        t = item["ticker"]
        was = pos_prev.get(t) or ideas_prev.get(t)
        if was and was.get("price") and item.get("price"):
            move = item["price"] / was["price"] - 1
            if abs(move) >= BIG_MOVE:
                item["changed"] = True
                out.append({"kind": "move", "ticker": t,
                            "text": f"{t} {'rose' if move > 0 else 'fell'} {abs(move):.0%} since {days[-1]}"})
        for e in (item.get("signals") or {}).get("events") or []:
            if e["date"] > days[-1] and e["severity"] in ("red", "notable"):
                item["changed"] = True
                out.append({"kind": "filing", "ticker": t, "url": e["url"],
                            "text": f"{t} filed: {e['text']} ({e['form']}, {e['date']})"})
    gone = set(pos_prev) - {p["ticker"] for p in (review.get("portfolio") or {}).get("positions") or []}
    for t in sorted(gone):
        out.append({"kind": "sold", "ticker": t, "text": f"No longer held: {t}"})
    return out


def record(history: dict, review: dict, today: str) -> dict:
    """Add today's snapshot and update the idea log."""
    bench = (review.get("benchmark") or {}).get("price")
    day = {"spy": bench, "positions": {}, "ideas": {}}
    for p in (review.get("portfolio") or {}).get("positions") or []:
        v = p.get("valuation") or {}
        day["positions"][p["ticker"]] = {"price": p.get("price"), "action": p.get("action"), "base": v.get("base"),
                                         "weight": p.get("weight")}
    for o in review.get("opportunities") or []:
        day["ideas"][o["ticker"]] = {"price": o.get("price"), "base": o["valuation"].get("base"),
                                     "score": o.get("rank_score", o.get("score")), "verdict": o.get("research_verdict")}
    day["proposed"] = (review.get("plan") or {}).get("proposed") or {}
    history.setdefault("days", {})[today] = day
    if review.get("opportunities") is None:   # no screen today (no price feed): ideas carry over untouched
        day["ideas"] = None
        return history
    log = history.setdefault("ideas", {})
    for t, d in day["ideas"].items():
        rec = log.get(t)
        if rec is None or rec.get("status") == "dropped":
            fresh = {"name": next((o.get("name") for o in review["opportunities"] if o["ticker"] == t), ""),
                     "first_date": today, "first_price": d["price"], "first_spy": bench, "status": "active"}
            rec = log[t] = fresh if rec is None else _reopen(rec, fresh)
        rec.update(last_date=today, last_price=d["price"], last_spy=bench)
    for t in [t for t, rec in log.items() if rec.get("first_date") == today and t not in day["ideas"]]:
        if log[t].get("past"):                       # flagged again and set aside the same day: back to closed
            log[t] = {**log[t]["past"][-1], "name": log[t].get("name", ""), "status": "dropped",
                      "past": log[t]["past"][:-1]}
        else:
            del log[t]                               # flagged and set aside on the same day: never an idea
    for t, rec in log.items():
        if rec.get("status") == "active" and t not in day["ideas"]:
            aside = any(x["ticker"] == t for x in review.get("set_aside") or [])
            rec.update(status="dropped", dropped_date=today, drop_reason="set aside" if aside else "stopped passing")
    return history


BOOK_SIZE = 5
HOLD_DAYS = 365           # each book pick is held a year, as Greenblatt's method does


def _book_update(book: dict, buys: dict[str, float], seen: dict[str, float], spy, today: str) -> None:
    """Price every pick still held (from `seen`, today's prices), sell those held a year, then buy `buys`."""
    for t, rec in book.items():
        if rec.get("status") != "active":
            continue
        px = seen.get(t)
        if px:
            rec.update(last_price=px)
        rec.update(last_date=today, last_spy=spy or rec.get("last_spy"))
        if (date.fromisoformat(today) - date.fromisoformat(rec["first_date"])).days >= HOLD_DAYS:
            rec.update(status="closed", dropped_date=today, drop_reason="held twelve months")
    for t, price in buys.items():
        rec = book.get(t)
        if rec is not None and rec.get("status") == "active":
            continue
        fresh = {"first_date": today, "first_price": price, "first_spy": spy, "status": "active",
                 "last_date": today, "last_price": price, "last_spy": spy}
        book[t] = fresh if rec is None else _reopen(rec, fresh)


def track_books(history: dict, review: dict, today: str, prices: dict | None = None) -> None:
    """Two paper books, bought on the first review of each month and each pick held twelve months:
    our top 5 that pass the plan's gates, and the top 5 of Greenblatt's Magic Formula ranked across the
    whole market. `prices` (ticker -> price, the whole market) keeps every held pick priced daily."""
    if review.get("opportunities") is None:   # no screen today: the books stand as they were
        return
    prices = prices or {}
    spy = (review.get("benchmark") or {}).get("price")
    plan = review.get("plan") or {}
    blocked = {x["ticker"] for x in (plan.get("watch") or []) + (plan.get("held_back") or [])}
    books = history.setdefault("books", {"ours": {}, "magic": {}})
    month = today[:7]
    if history.get("books_bought") == today:      # a re-run on the buying day (after the news check): redo it
        for book in books.values():
            for t in [t for t, r in book.items() if r.get("first_date") == today]:
                if book[t].get("past"):
                    book[t] = {**book[t]["past"][-1], "status": "closed", "past": book[t]["past"][:-1]}
                else:
                    del book[t]
        history.pop("books_month", None)
    buy = history.get("books_month") != month
    for name, ranked in (
            ("ours", sorted((o for o in review["opportunities"] if o.get("price") and o["ticker"] not in blocked),
                            key=lambda o: o.get("rank_score", o.get("score", 0)), reverse=True)),
            ("magic", [m for m in review.get("magic_formula") or [] if m.get("price")])):
        book = books.setdefault(name, {})
        held = {t for t, r in book.items() if r.get("status") == "active"}
        buys = dict([(o["ticker"], o["price"]) for o in ranked if o["ticker"] not in held][:BOOK_SIZE]) if buy else {}
        _book_update(book, buys, {**{o["ticker"]: o["price"] for o in ranked}, **prices}, spy, today)
    if buy:
        history["books_month"], history["books_bought"] = month, today


def _book_summary(book: dict) -> dict:
    eps = [e for r in book.values() for e in _episodes(r)]
    rets = [r["last_price"] / r["first_price"] - 1 for r in eps if r.get("first_price") and r.get("last_price")]
    spys = [r["last_spy"] / r["first_spy"] - 1 for r in eps if r.get("first_spy") and r.get("last_spy")]
    return {"picks": len(rets), "avg_return": round(sum(rets) / len(rets), 4) if rets else None,
            "avg_spy": round(sum(spys) / len(spys), 4) if spys else None}


def scorecard(history: dict) -> dict | None:
    """Every idea scored from the day it was flagged to today (or to the day it was dropped),
    against the S&P 500 (SPY) over the same days."""
    rows = []
    episodes = [(t, rec.get("name", ""), e) for t, rec in (history.get("ideas") or {}).items()
                for e in _episodes(rec)]
    for t, name, r in episodes:
        if not (r.get("first_price") and r.get("last_price")):
            continue
        ret = r["last_price"] / r["first_price"] - 1
        spy = (r["last_spy"] / r["first_spy"] - 1) if r.get("first_spy") and r.get("last_spy") else None
        rows.append({"ticker": t, "name": name, "from": r["first_date"], "to": r["last_date"],
                     "status": r.get("status", "dropped"), "return": round(ret, 4),
                     "spy": None if spy is None else round(spy, 4), "beat": None if spy is None else ret > spy})
    books = {k: _book_summary(b) for k, b in (history.get("books") or {}).items() if b}
    if not rows and not books:
        return None
    n = len(rows)
    scored = [x for x in rows if x["spy"] is not None]
    rows.sort(key=lambda x: x["return"], reverse=True)
    first = min([x["from"] for x in rows] + [e["first_date"] for b in (history.get("books") or {}).values()
                                              for r in b.values() for e in _episodes(r) if e.get("first_date")])
    return {"since": first, "ideas": n, "avg_return": round(sum(x["return"] for x in rows) / n, 4) if n else None,
            "books": books,
            "avg_spy": round(sum(x["spy"] for x in scored) / len(scored), 4) if scored else None,
            "hit_rate": round(sum(1 for x in scored if x["beat"]) / len(scored), 4) if scored else None,
            "rows": rows}


def rejudge(review: dict, p: Profile) -> None:
    """Holdings are first judged before their price history is read. Once the uncertainty rating is known,
    judge again, so the sell threshold fits how sure the estimate is."""
    for pos in (review.get("portfolio") or {}).get("positions") or []:
        v, band = pos.get("valuation") or {}, (pos.get("uncertainty") or {}).get("band")
        if pos.get("action") == "REVIEW" or v.get("base") is None or not band or not pos.get("price"):
            continue
        s = SimpleNamespace(**{**(pos.get("metrics") or {}), "price": pos["price"]})
        val = SimpleNamespace(**{"growth_investing": False, "implied_return": None, "ronic": None, **v, "notes": []})
        verdict = judge(s, val, pos.get("weight") or 0.0, p, sic=pos.get("sic"), kind=sector_kind(pos.get("sic")),
                        band=band)
        old = pos.get("warnings") or []
        pos.update(action=verdict.action, reasons=verdict.reasons,
                   warnings=verdict.warnings + [w for w in old if w not in verdict.warnings])


def _last_proposals(history: dict, today: str) -> dict | None:
    """Yesterday's proposed moves; None only for the very first review."""
    days = sorted(d for d in history.get("days", {}) if d < today)
    # an earlier review without proposals (from before this rule) confirms nothing: every move waits once
    return history["days"][days[-1]].get("proposed", {}) if days else None


def explain_all(review: dict, p: Profile) -> None:
    """Mark which stocks the plan's gates held back, then give every stock its plain sentence."""
    plan = review.get("plan") or {}
    gates = {x["ticker"]: {"kind": "held_back", "reason": x.get("reason")} for x in plan.get("held_back") or []}
    gates.update({x["ticker"]: {"kind": "watch", "reason": x.get("reason")} for x in plan.get("watch") or []})
    items = [(x, "position") for x in (review.get("portfolio") or {}).get("positions") or []]
    items += [(x, "idea") for x in review.get("opportunities") or []]
    for item, kind in items:
        item.pop("gate", None)
        if item.get("ticker") in gates:
            item["gate"] = gates[item["ticker"]]
        elif kind == "idea":                 # not news-checked yet, so the plan never gated it: apply the same tests
            short, hold = discount_hold(item), trend_hold(item)
            if short or hold:
                item["gate"] = {"kind": "held_back" if short else "watch", "reason": short or hold}
        item["one_line"] = one_line(item, kind, p)
        item["would_change"] = would_change(item, kind, p)


def finalize(review: dict, state_dir: str | Path, p: Profile, today: str | None = None,
             prices: dict | None = None) -> dict:
    today = today or date.today().isoformat()
    state = Path(state_dir)
    history = load_json(state / "history.json", {})
    ledger = load_json(state / "research.json", {})
    apply_ledger(review, ledger, today, history)
    rerank(review)
    rejudge(review, p)
    review["changes"] = changes(review, history, today)
    review["plan"] = make_plan(review.get("portfolio"), review.get("opportunities"), p,
                               confirm=_last_proposals(history, today))
    if review["plan"]:   # the headline loss is the realistic stress loss, not just the models' bad cases
        review["portfolio"]["bear_case_loss"] = review["plan"]["before"]["bear_case_loss"]
    explain_all(review, p)
    record(history, review, today)
    track_books(history, review, today, prices)
    review["scorecard"] = scorecard(history)
    review["method_log"] = METHOD_LOG
    review["research_queue"] = research_queue(review)
    review["review_date"] = today
    state.mkdir(parents=True, exist_ok=True)
    (state / "history.json").write_text(json.dumps(history, indent=1))
    return review
