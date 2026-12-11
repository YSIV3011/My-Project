"""Attach the primary-source signals to every holding and idea, and re-rank ideas by the evidence."""
from __future__ import annotations

import sys
from datetime import date, timedelta

from .facts import extract
from .config import profile
from .plan import conviction
from .uncertainty import uncertainty
from .marketdata import EARNINGS_WINDOW, flag_earnings
from .methods import apply as apply_methods
from .sec import SecClient, SecError
from .signals import accounting_flags, filing_events, insiders, trend


def _money(x: float) -> str:
    return f"${x / 1e6:,.1f}M" if abs(x) >= 1e6 else f"${x / 1e3:,.0f}k"


def signals_for(sec: SecClient, cik: int, history: list, bench: list, today: date) -> dict:
    out: dict = {"events": [], "insiders": None, "accounts": None, "trend": None, "red_flags": []}
    try:
        filings = sec.filings(cik)
        out["events"] = filing_events(cik, filings, today)
        out["insiders"] = insiders(sec, cik, filings, today)
    except SecError as e:
        print(f"  filings for CIK {cik}: {e}", file=sys.stderr)
    try:
        out["accounts"] = accounting_flags(extract(sec.companyfacts(cik)))
    except SecError:
        pass
    out["trend"] = trend(history, bench) if history else None
    out["red_flags"] = ([f"{e['date']}: {e['text']}" for e in out["events"] if e["severity"] == "red"]
                        + list((out["accounts"] or {}).get("flags") or []))
    ins = out["insiders"] or {}
    out["insider_cluster_buy"] = bool(ins.get("cluster_buy"))
    out["falling_knife"] = bool((out["trend"] or {}).get("falling_knife"))
    return out


def _lines(sig: dict) -> tuple[list[str], list[str]]:
    """Plain-language evidence for and against."""
    good, bad = [], []
    ins = sig.get("insiders") or {}
    if ins.get("buy_value"):
        who = f"{ins['buyers']} insider{'s' if ins['buyers'] > 1 else ''}"
        good.append(f"{who} bought {_money(ins['buy_value'])} of stock on the open market in the last 6 months")
    unplanned = (ins.get("sell_value") or 0) - (ins.get("planned_sell_value") or 0)
    if unplanned >= 1e6 and not ins.get("buy_value"):
        bad.append(f"Insiders sold {_money(unplanned)} outside pre-set trading plans in the last 6 months")
    t = sig.get("trend") or {}
    if t.get("falling_knife"):
        bad.append(f"Price still falling hard ({t['ret_3m']:.0%} in 3 months): wait for it to steady, or buy in stages")
    elif t.get("momentum_12_1") is not None and t["momentum_12_1"] > 0.15:
        good.append(f"Price trend is up ({t['momentum_12_1']:.0%} over the past year, last month excluded)")
    for e in sig.get("events") or []:
        if e["severity"] == "notable":
            bad.append(f"{e['date']}: {e['text'][0].upper()}{e['text'][1:]} ({e['form']})")
    bad.extend(sig.get("red_flags") or [])
    return good, bad[:6]


def enrich(review: dict, sec: SecClient, tiingo, today: date | None = None, log=print, finnhub=None) -> None:
    today = today or date.today()
    prof = profile((review.get("profile") or {}).get("name") or "aggressive")
    companies = sec.companies()
    bench = tiingo.history("SPY") if tiingo else []
    if bench:
        review["benchmark"] = {"ticker": "SPY", "price": bench[-1][1], "date": bench[-1][0]}
    items = [(x, "position") for x in ((review.get("portfolio") or {}).get("positions") or [])]
    items += [(x, "idea") for x in (review.get("opportunities") or [])]
    log(f"signals: filings, insiders, accounts and price trend for {len(items)} stocks")
    for item, kind in items:
        cik = item.get("cik") or (companies.get(item["ticker"]) or {}).get("cik")
        if not cik or item.get("valuation") is None:
            continue
        try:
            hist = tiingo.history(item["ticker"]) if tiingo else []
            sig = signals_for(sec, cik, hist, bench, today)
        except Exception as e:  # one stock's bad filing data must not stop the rest
            target = item.setdefault("warnings" if kind == "position" else "risks", [])
            target.append(f"Filing, insider and price-trend signals unavailable today ({type(e).__name__})")
            continue
        t = sig.get("trend") or {}
        item["chart"] = t.pop("weekly", None)
        item["signals"] = sig
        good, bad = _lines(sig)
        item["evidence_for"], item["evidence_against"] = good, bad
        target = item.setdefault("warnings" if kind == "position" else "risks", [])
        for f in sig["red_flags"]:
            if f not in target:
                target.append(f)
        mcap = item.get("market_cap") or (item.get("metrics") or {}).get("market_cap")
        item["uncertainty"] = uncertainty(item.get("valuation") or {}, sig.get("trend"), mcap, prof)
        item["conviction"], item["conviction_why"] = conviction(item)
    apply_methods([x for x, _ in items if x.get("valuation") is not None or x.get("mos") is not None])
    if finnhub:
        cal = finnhub.earnings(today, today + timedelta(days=EARNINGS_WINDOW))
        flag_earnings([x for x, _ in items], cal, today)
        log(f"earnings calendar: {sum(1 for x, _ in items if x.get('earnings'))} stocks report within two weeks")
    opps = review.get("opportunities")
    if opps:
        for o in opps:
            o["rank_score"] = round(o["score"] * o.get("conviction", 1.0), 1)
        opps.sort(key=lambda o: o.get("rank_score", 0), reverse=True)
