"""Find new opportunities across every US-listed company.

Stage 1 uses SEC "frames" (one request returns one figure for every company) and one bulk
price request to compute cheapness for the whole market. Stage 2 runs the full valuation
on the cheapest few dozen, using each company's complete filing history.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Callable

from .config import Profile
from .facts import Fundamentals, extract
from .metrics import snapshot
from .prices import Quote
from .sec import SecClient, SecError
from .valuation import VALUATION_KEYS, value
from .sectors import broad, kind as sector_kind
from .verdict import Z_CUTS, judge, z_zone

LISTED = {"NYSE", "Nasdaq", "CBOE", "TXSE"}

ANNUAL = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
    "ebit": ["OperatingIncomeLoss"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "sbc": ["ShareBasedCompensation"],
}
INSTANT = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "debt_total": ["LongTermDebt"],
    "debt_noncurrent": ["LongTermDebtNoncurrent"],
    "debt_current": ["LongTermDebtCurrent"],
    "equity": ["StockholdersEquity"],
    "current_assets": ["AssetsCurrent"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "ppe_net": ["PropertyPlantAndEquipmentNet"],
    "liabilities": ["Liabilities"],
}

MAGIC_MIN_MCAP = 50e6     # Greenblatt's smallest company
MAGIC_KEEP = 30


def periods(today: date) -> tuple[int, list[str]]:
    """Last calendar year with complete annual reports, and the two latest reported quarter-ends."""
    year = today.year - 1 if today.month >= 4 else today.year - 2
    quarters = []
    y, qn = today.year, (today.month - 1) // 3 + 1
    while len(quarters) < 2:
        qn -= 1
        if qn == 0:
            y, qn = y - 1, 4
        q_end = date(y, 3 * qn, 30 if qn in (2, 3) else 31)
        if q_end + timedelta(days=60) <= today:
            quarters.append(f"CY{y}Q{qn}I")
    return year, quarters


def _merge(sec: SecClient, concepts: list[str], unit: str, period_list: list[str], taxonomy="us-gaap") -> dict[int, float]:
    out: dict[int, float] = {}
    for period in reversed(period_list):          # newer periods overwrite older
        for concept in reversed(concepts):         # higher-priority concepts overwrite
            for row in sec.frame(concept, unit, period, taxonomy):
                out[int(row["cik"])] = float(row["val"])
    return out


def universe(sec: SecClient, today: date | None = None) -> list[dict]:
    """One row per listed company with the latest annual and balance-sheet figures from SEC frames."""
    year, quarters = periods(today or date.today())
    cols: dict[str, dict[int, float]] = {}
    for k, cs in ANNUAL.items():
        cols[k] = _merge(sec, cs, "USD", [f"CY{year}"])
    for k, cs in INSTANT.items():
        cols[k] = _merge(sec, cs, "USD", quarters)
    cols["shares"] = _merge(sec, ["EntityCommonStockSharesOutstanding"], "shares", quarters, "dei")
    rows, seen = [], set()
    for ticker, c in sec.companies().items():
        cik = c["cik"]
        if cik in seen or cik not in cols["shares"]:
            continue
        seen.add(cik)
        r = {"ticker": ticker, "cik": cik, "name": c["name"], "exchange": c["exchange"]}
        for k, col in cols.items():
            r[k] = col.get(cik)
        total = r.pop("debt_total")
        parts = (r.pop("debt_noncurrent") or 0.0) + (r.pop("debt_current") or 0.0)
        r["debt"] = total if total is not None else parts
        rows.append(r)
    return rows


def stage1(rows: list[dict], prices: dict[str, Quote], p: Profile, include_otc: bool = False) -> list[dict]:
    out = []
    for r in rows:
        if not include_otc and r.get("exchange") not in LISTED:
            continue
        q = prices.get(r["ticker"])
        if not q or not r.get("shares"):
            continue
        mcap = q.price * r["shares"]
        if not (p.mcap_min <= mcap <= p.mcap_max):
            continue
        cash, debt = r.get("cash") or 0.0, r.get("debt") or 0.0
        ev = mcap + debt - cash
        ebit = r.get("ebit")
        oe = None if r.get("ocf") is None else r["ocf"] - (r.get("capex") or 0.0) - (r.get("sbc") or 0.0)
        ncav = None
        if r.get("current_assets") is not None and r.get("liabilities") is not None:
            ncav = r["current_assets"] - r["liabilities"]
        c = {**r, "price": q.price, "price_date": q.date, "market_cap": mcap, "ev": ev,
             "ev_ebit": ev / ebit if ebit and ebit > 0 and ev > 0 else None,
             "oe_yield": oe / mcap if oe is not None else None,
             "net_net": ncav is not None and ncav > mcap}
        cheap = ((c["ev_ebit"] is not None and c["ev_ebit"] <= 12) or (c["oe_yield"] or 0) >= 0.07 or c["net_net"])
        if cheap:
            ey = 0.0 if c["ev_ebit"] is None else 1 / c["ev_ebit"]
            c["cheapness"] = max(ey, c["oe_yield"] or 0.0, 0.25 if c["net_net"] else 0.0)
            out.append(c)
    out.sort(key=lambda c: c["cheapness"], reverse=True)
    return out


def magic_formula(rows: list[dict], prices: dict[str, Quote], top: int = MAGIC_KEEP) -> list[dict]:
    """Greenblatt's Magic Formula across every listed company over $50M: rank by earnings yield
    (operating profit / enterprise value) and by return on capital (operating profit / (net working
    capital + net fixed assets)), and add the ranks. Banks and insurers don't report current assets and
    liabilities, so they drop out, as Greenblatt excludes them. Best first, with "ey" and "roc"."""
    cands = []
    for r in rows:
        q = prices.get(r["ticker"])
        if r.get("exchange") not in LISTED or not q or not r.get("shares"):
            continue
        ebit, ca, cl = r.get("ebit"), r.get("current_assets"), r.get("current_liabilities")
        if not ebit or ebit <= 0 or ca is None or cl is None:
            continue
        mcap = q.price * r["shares"]
        if mcap < MAGIC_MIN_MCAP:
            continue
        cash = r.get("cash") or 0.0
        ev = mcap + (r.get("debt") or 0.0) - cash
        capital = max(ca - cash - cl, 0.0) + (r.get("ppe_net") or 0.0)
        if ev <= 0 or capital <= 0:
            continue
        cands.append({"ticker": r["ticker"], "name": r.get("name", ""), "price": q.price, "market_cap": mcap,
                      "ey": ebit / ev, "roc": ebit / capital})
    for key in ("ey", "roc"):
        for i, c in enumerate(sorted(cands, key=lambda c: c[key], reverse=True)):
            c[f"{key}_rank"] = i + 1
    cands.sort(key=lambda c: (c["ey_rank"] + c["roc_rank"], c["ey_rank"]))
    return cands[:top]


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _safety(z: float | None, model: str | None) -> float:
    """0-1 from the Altman score, placed within its own model's zones (distress cut ~0.27, safe cut ~0.66)."""
    if z is None:
        return 0.5
    lo, hi = Z_CUTS.get(model or "Z", Z_CUTS["Z"])
    return _clamp(0.27 + 0.39 * (z - lo) / (hi - lo))


def rank(cands: list[dict], p: Profile) -> list[dict]:
    lo, hi = math.log10(p.mcap_min), math.log10(p.mcap_max)
    w = p.weights
    for c in cands:
        parts = {
            "value": 0.6 * _clamp((c.get("mos") or 0) / 0.8) + 0.4 * _clamp((c.get("oe_yield") or 0) / 0.20),
            "quality": 0.6 * ((c["fscore"] / 9) if c.get("fscore") is not None else 0.5)
                       + 0.4 * _clamp((c.get("roic") or 0) / 0.30),
            "safety": _safety(c.get("altman_z"), c.get("altman_model")),
            "size": _clamp(1 - (math.log10(max(c["market_cap"], 1)) - lo) / (hi - lo)),
        }
        c["score_parts"] = {k: round(v, 3) for k, v in parts.items()}
        c["score"] = round(100 * sum(w[k] * parts[k] for k in parts), 1)
    return sorted(cands, key=lambda c: c["score"], reverse=True)


def _why(c: dict, s, v) -> list[str]:
    why = [f"Trades {v.margin_of_safety:.0%} below the estimated value ${v.base:,.2f} "
           f"(bear ${v.bear:,.2f}, bull ${v.bull:,.2f})"]
    if s.fcf_yield and s.fcf_yield >= 0.06:
        why.append(f"Owner-earnings yield {s.fcf_yield:.1%} at today's price")
    if s.ev_ebit and s.ev_ebit <= 10:
        why.append(f"Enterprise value only {s.ev_ebit:.1f}x operating profit")
    if s.fscore is not None and s.fscore >= 7:
        why.append(f"Improving fundamentals (F-score {s.fscore}/9)")
    if s.roic and s.roic >= 0.15:
        why.append(f"High return on capital ({s.roic:.0%})")
    if s.cash - s.debt > 0.2 * (s.market_cap or 1):
        why.append(f"Net cash ${(s.cash - s.debt) / 1e6:,.0f}M is {(s.cash - s.debt) / s.market_cap:.0%} of the market value")
    if c.get("net_net"):
        why.append("Net-net: current assets minus all liabilities exceed the market value")
    if (s.market_cap or 0) < 2e9:
        why.append(f"Small company (${s.market_cap / 1e6:,.0f}M): less analyst coverage, more room for mispricing")
    return why


def stage2(cands: list[dict], p: Profile, facts_for: Callable[[int], Fundamentals],
           sic_for: Callable[[int], tuple[int | None, str]]) -> list[dict]:
    out = []
    for c in cands:
        try:
            row = _stage2_one(c, p, facts_for, sic_for)
        except Exception:  # one company's bad data or a network error drops that idea, not the screen
            row = None
        if row:
            out.append(row)
    return rank(out, p)


def _stage2_one(c: dict, p: Profile, facts_for, sic_for) -> dict | None:
    try:
        f = facts_for(c["cik"])
        sic, industry = sic_for(c["cik"])
    except SecError:
        return None
    if f.data_problem:
        return None
    if sic is None or sector_kind(sic, f.investment_company) != "operating":
        return None  # banks, insurers, funds and lenders: the screen's cheapness tests don't fit
    if p.exclude_partnerships and f.partnership:
        return None  # listed partnerships: heavy US withholding on sales and payouts for a non-US owner
    s = snapshot(f, c["price"], sic=sic)
    v = value(f, s, p, sic=sic)
    if v.base is None or v.margin_of_safety is None or v.margin_of_safety < p.screen_min_mos:
        return None
    if v.downside > p.max_loss:
        return None
    z, fs = s.altman_z, s.fscore
    zone = z_zone(z, s.altman_model)
    if zone == "distress" and (fs is None or fs <= p.weak_fscore):
        return None
    if not p.allow_grey_zone and zone != "safe":
        return None
    verdict = judge(s, v, weight=0.0, p=p, sic=sic, kind="operating")
    if verdict.action == "SELL":
        return None
    return {
        "ticker": c["ticker"], "name": f.name or c["name"], "cik": c["cik"], "exchange": c["exchange"],
        "industry": industry, "sic": sic, "sector": broad(sic), "price": c["price"], "price_date": c["price_date"],
        "market_cap": s.market_cap, "mos": v.margin_of_safety, "upside": v.upside, "downside": v.downside,
        "oe_yield": s.fcf_yield, "fscore": fs, "roic": s.roic, "altman_z": z, "altman_model": s.altman_model,
        "valuation": {k: getattr(v, k) for k in VALUATION_KEYS},
        "metrics": {k: getattr(s, k) for k in ("ev_ebit", "pe", "pb", "ptb", "op_margin", "interest_coverage",
                                                "net_debt_ebitda", "current_ratio", "period_end")},
        "why": _why(c, s, v), "risks": verdict.warnings, "notes": v.notes,
    }


def run(sec: SecClient, prices: dict[str, Quote], p: Profile, shortlist: int = 60, top: int = 25,
        exclude: set[str] | None = None, include_otc: bool = False, log=print) -> dict:
    rows = universe(sec)
    log(f"universe: {len(rows)} companies with SEC share counts; {len(prices)} prices")
    s1 = [c for c in stage1(rows, prices, p, include_otc) if c["ticker"] not in (exclude or set())]
    log(f"stage 1: {len(s1)} look cheap; valuing the top {min(shortlist, len(s1))}")

    def sic_for(cik):
        sub = sec.submissions(cik)
        sic = sub.get("sic")
        return (int(sic) if sic else None), sub.get("sicDescription") or ""

    picks = stage2(s1[:shortlist], p, lambda cik: extract(sec.companyfacts(cik)), sic_for)
    log(f"stage 2: {len(picks)} pass the full valuation")
    return {"universe": len(rows), "priced": len(prices), "stage1": len(s1), "opportunities": picks[:top],
            "magic_formula": magic_formula(rows, prices)}
