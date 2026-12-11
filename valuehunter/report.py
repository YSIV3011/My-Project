"""Assemble the review: one entry per holding plus the opportunity list, as JSON the dashboard reads.

Schema (version 1):
{
  "schema": 1, "generated_at": ISO time, "profile": {...thresholds},
  "portfolio": {"total_value", "cash", "cash_weight", "counts": {action: n},
                "positions": [{ticker, name, shares, cost, price, price_date, price_source, value, weight,
                               gain, action, reasons, warnings, industry, period_end,
                               valuation: {method, bear, base, bull, margin_of_safety, upside, downside, ...},
                               metrics: {ev_ebit, fcf_yield, pe, pb, roic, fscore, altman_z, ...}}]},
  "opportunities": [...see screen.stage2...] | null,
  "screen_stats": {...} | null,
  "sources": [str], "notes": [str]
}
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone

from .config import Profile
from .facts import extract
from .metrics import snapshot
from .portfolio import Holding
from .sec import SecClient, SecError
from .sectors import broad, kind as sector_kind
from .valuation import VALUATION_KEYS, value
from .verdict import judge

ORDER = {"SELL": 0, "TRIM": 1, "REVIEW": 2, "ADD": 3, "HOLD": 4}
METRIC_KEYS = ("ev_ebit", "fcf_yield", "earnings_yield", "pe", "pb", "ptb", "roic", "op_margin",
               "interest_coverage", "net_debt_ebitda", "current_ratio", "debt_to_equity", "fscore",
               "fscore_detail", "altman_z", "altman_model", "market_cap", "revenue", "ebit", "owner_earnings", "cash", "debt",
               "incremental_roic")


def bear_case_loss(positions: list[dict]) -> float:
    """Portfolio loss if every valued holding fell to its bear-case value (cash and unvalued holdings flat)."""
    total = 0.0
    for p in positions:
        v = p.get("valuation") or {}
        if p.get("action") != "REVIEW" and p.get("weight") and v.get("downside") is not None:
            total += p["weight"] * v["downside"]
    return total


def review_holdings(holdings: list[Holding], cash: float, quotes: dict, sec: SecClient, p: Profile) -> dict:
    companies = sec.companies()
    rows = []
    for h in holdings:
        q = quotes.get(h.ticker)
        price = h.price or (q.price if q else None)
        rows.append({"h": h, "price": price,
                     "price_date": (q.date if q and not h.price else ""),
                     "price_source": "holdings file" if h.price else (q.source if q else "")})
    total = cash + sum(r["h"].shares * r["price"] for r in rows if r["price"])
    positions = []
    for r in rows:
        h, price = r["h"], r["price"]
        mv = h.shares * price if price else None
        pos = {"ticker": h.ticker, "name": "", "shares": h.shares, "cost": h.cost, "price": price,
               "price_date": r["price_date"], "price_source": r["price_source"], "value": mv,
               "weight": (mv / total) if mv and total else None,
               "gain": (price / h.cost - 1) if price and h.cost else None,
               "account": h.account, "thesis": h.thesis, "warnings": [], "reasons": []}
        co = companies.get(h.ticker)
        if price is None:
            pos.update(action="REVIEW", reasons=["No price: add a price column to the holdings file or set up a price feed."])
        elif co is None:
            pos.update(action="REVIEW", reasons=["Not in SEC company filings: probably a fund/ETF, a foreign listing "
                                                 "or an OTC stock. Not analysed."])
        else:
            pos["name"] = co["name"]
            try:
                _analyse(pos, co, sec, p)
            except Exception as e:  # one company's bad data or a network error must not stop the review
                pos.update(action="REVIEW", reasons=[f"Could not analyse today ({type(e).__name__}: {e}). "
                                                     "The next run will try again."])
        positions.append(pos)
    positions.sort(key=lambda x: (ORDER.get(x["action"], 9), -(x["weight"] or 0)))
    counts: dict[str, int] = {}
    for x in positions:
        counts[x["action"]] = counts.get(x["action"], 0) + 1
    return {"total_value": total, "cash": cash, "cash_weight": cash / total if total else None,
            "bear_case_loss": bear_case_loss(positions),
            "counts": counts, "positions": positions}


def _analyse(pos: dict, co: dict, sec: SecClient, p: Profile) -> None:
    price = pos["price"]
    try:
        f = extract(sec.companyfacts(co["cik"]))
        sub = sec.submissions(co["cik"])
    except SecError as e:
        if "not found" not in str(e):
            raise
        pos.update(action="REVIEW", reasons=["No financial statements in SEC data: probably a fund, ETF or "
                                             "trust. Not analysed."])
        return
    if f.data_problem:
        pos.update(action="REVIEW", reasons=[f.data_problem])
        return
    sic = int(sub["sic"]) if sub.get("sic") else None
    k = sector_kind(sic, f.investment_company)
    s = snapshot(f, price, sic=sic)
    v = value(f, s, p, kind=k, sic=sic)
    verdict = judge(s, v, pos["weight"] or 0.0, p, sic=sic, kind=k)
    pos.update(sic=sic, sector=broad(sic),
               action=verdict.action, reasons=verdict.reasons, warnings=verdict.warnings,
               notes=v.notes, industry=sub.get("sicDescription") or "", period_end=s.period_end,
               balance_date=s.balance_date,
               valuation={k: getattr(v, k) for k in VALUATION_KEYS},
               metrics={k: getattr(s, k) for k in METRIC_KEYS})
    if p.exclude_partnerships and f.partnership:
        pos["warnings"].append("Listed partnership: as a non-US owner, 10% of the whole sale amount is "
                               "withheld when you sell, payouts are taxed at up to 37%, and a US tax "
                               "return may be needed")


def build(portfolio: dict | None, screen: dict | None, p: Profile, sources: list[str], notes: list[str]) -> dict:
    prof = asdict(p)
    return {
        "schema": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "profile": prof,
        "portfolio": portfolio,
        "opportunities": None if screen is None else screen["opportunities"],
        "magic_formula": None if screen is None else screen.get("magic_formula"),
        "screen_stats": None if screen is None else {k: screen[k] for k in ("universe", "priced", "stage1")},
        "sources": sources,
        "notes": notes,
    }


def text_summary(review: dict) -> str:
    lines = []
    pf = review.get("portfolio")
    if pf:
        lines.append(f"Portfolio ${pf['total_value']:,.0f}  (cash {pf['cash_weight'] or 0:.0%})  "
                     + "  ".join(f"{k} {v}" for k, v in sorted(pf["counts"].items(), key=lambda kv: ORDER.get(kv[0], 9))))
        for x in pf["positions"]:
            w = f"{x['weight']:.0%}" if x["weight"] is not None else "  -"
            lines.append(f"  {x['action']:<6} {x['ticker']:<7} {w:>4}  {x['reasons'][0] if x['reasons'] else ''}")
            for warn in x["warnings"][:2]:
                lines.append(f"{'':17}! {warn}")
    for i, o in enumerate(review.get("opportunities") or [], 1):
        if i == 1:
            lines.append("Opportunities")
        conv = f"  conviction {o['conviction']:.2f}" if o.get("conviction") is not None else ""
        lines.append(f"  {i:>2}. {o['ticker']:<7} score {o.get('rank_score', o['score']):>5}  mos {o['mos']:.0%}"
                     f"{conv}  {o['name'][:40]}")
    plan = review.get("plan")
    if plan:
        b, a = plan["before"], plan["after"]
        lines.append(f"Plan: expected return {b['expected_return']:.1%} -> {a['expected_return']:.1%} a year, "
                     f"bear-case loss {b['bear_case_loss']:.0%} -> {a['bear_case_loss']:.0%}, "
                     f"largest position {b['largest_position']:.0%} -> {a['largest_position']:.0%}")
        for m in plan["moves"]:
            lines.append(f"  {m['move']:<5} {m['ticker']:<6} {m['from']:.0%} -> {m['to']:.0%}  (${m['amount']:,.0f})")
    for c in review.get("changes") or []:
        lines.append(f"  change: {c['text']}")
    q = review.get("research_queue")
    if q:
        lines.append("Needs a news check: " + ", ".join(q))
    return "\n".join(lines)
