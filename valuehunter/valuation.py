"""What one share is worth: earnings power, discounted owner earnings and asset value, as a bear/base/bull range."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from statistics import mean

from .config import Profile
from .facts import Fundamentals
from .metrics import Snapshot, effective_capex


def dcf_value(cf: float, g: float, r: float, tg: float, high_years: int = 5, fade_years: int = 5) -> float:
    """Present value of a cash flow growing at g for high_years, fading linearly to tg, then tg forever."""
    pv, c = 0.0, cf
    for t in range(1, high_years + fade_years + 1):
        rate = g if t <= high_years else g + (tg - g) * (t - high_years) / fade_years
        c *= 1 + rate
        pv += c / (1 + r) ** t
    terminal = c * (1 + tg) / (r - tg)
    return pv + terminal / (1 + r) ** (high_years + fade_years)


@dataclass
class Valuation:
    method: str                      # "earnings", "assets" or "none"
    epv: float | None = None         # per share
    epv_low: float | None = None
    dcf_base: float | None = None
    dcf_bull: float | None = None
    dcf_bear: float | None = None
    ncav_ps: float | None = None
    tangible_bv_ps: float | None = None
    growth: float | None = None
    bear: float | None = None
    base: float | None = None
    bull: float | None = None
    margin_of_safety: float | None = None
    upside: float | None = None
    downside: float | None = None
    reward_risk: float | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _growth(f: Fundamentals) -> float | None:
    rev = [v for _, v in f.annual("revenue")[-6:]]
    if len(rev) < 2 or rev[0] <= 0 or rev[-1] <= 0:
        return None
    return (rev[-1] / rev[0]) ** (1 / (len(rev) - 1)) - 1


def _margins(f: Fundamentals) -> list[float]:
    """Operating margin per year, last 5 years, with non-cash write-downs added back."""
    rev, imp = dict(f.annual("revenue")), dict(f.annual("impairments"))
    out = []
    for end, ebit in f.annual("operating_income")[-5:]:
        if rev.get(end, 0) > 0:
            out.append((ebit + max(imp.get(end, 0.0), 0.0)) / rev[end])
    return out


def owner_earnings(f: Fundamentals, s: Snapshot, p: Profile) -> float | None:
    """Average of two views, so a one-off in either cash flow or reported profit is diluted:
    cash view = operating cash flow - capex - stock pay (recent years);
    earnings view = normalised after-tax operating profit - capex above depreciation - stock pay."""
    hist = _owner_earnings_history(f, s)
    cash_view = mean(hist) if hist else None
    margins = _margins(f)
    ebit = mean(margins) * s.revenue if margins and s.revenue else s.ebit
    earn_view = None
    if ebit is not None:
        nopat = ebit * (1 - p.tax_rate) if ebit > 0 else ebit
        growth_capex = max((s.capex or 0.0) - (s.d_and_a or 0.0), 0.0)
        earn_view = nopat - growth_capex - (s.sbc or 0.0)
    views = [x for x in (cash_view, earn_view) if x is not None]
    return mean(views) if views else None


def _owner_earnings_history(f: Fundamentals, s: Snapshot) -> list[float]:
    ocf, capex, sbc = dict(f.annual("ocf")), dict(f.annual("capex")), dict(f.annual("sbc"))
    da, inv, acq = dict(f.annual("d_and_a")), dict(f.annual("investing_cf")), dict(f.annual("acquisitions"))
    hist = [ocf[e] - (effective_capex(capex.get(e), da.get(e), inv.get(e), acq.get(e)) or 0.0) - sbc.get(e, 0.0)
            for e in sorted(ocf)[-2:]]
    if s.owner_earnings is not None and s.period_end and s.period_end not in ocf:
        hist.append(s.owner_earnings)
    elif not hist and s.owner_earnings is not None:
        hist.append(s.owner_earnings)
    return hist


def value(f: Fundamentals, s: Snapshot, p: Profile) -> Valuation:
    v = Valuation(method="none")
    sh = s.shares
    if not sh:
        v.notes.append("No share count in SEC filings")
        return v
    net_cash = s.cash - s.debt
    r, tg = p.discount_rate, p.terminal_growth
    sh_all = sh
    if s.parent_share < 1.0:
        # minority holders own part of the consolidated business: count only the parent's share
        sh = sh / s.parent_share
        v.notes.append(f"Keeps about {s.parent_share:.0%} of its consolidated profit (minority holders own the rest): "
                       "earnings-based values scaled down")
    if s.capex_estimated:
        v.notes.append("Capital spending isn't reported as such: estimated from total investing cash flow or depreciation")

    # earnings power: normalised margin x current revenue, no growth
    margins = _margins(f)
    if margins and s.revenue:
        for attr, m in (("epv", mean(margins)), ("epv_low", min(margins))):
            ebit = m * s.revenue
            nopat = ebit * (1 - p.tax_rate) if ebit > 0 else ebit
            setattr(v, attr, (nopat / r + net_cash) / sh)
    elif s.ebit is not None:
        nopat = s.ebit * (1 - p.tax_rate) if s.ebit > 0 else s.ebit
        v.epv = v.epv_low = (nopat / r + net_cash) / sh
        v.notes.append("Earnings power from the latest year only (no margin history)")

    # discounted owner earnings (free cash flow minus stock pay)
    g = _growth(f)
    g = 0.0 if g is None else min(max(g, p.growth_floor), p.growth_cap)
    v.growth = g
    oe = owner_earnings(f, s, p)
    if oe is not None and oe > 0:
        spread = p.scenario_spread
        v.dcf_base = (dcf_value(oe, g, r, tg) + net_cash) / sh
        v.dcf_bull = (dcf_value(oe, min(g + spread, p.growth_cap + spread), r, tg) + net_cash) / sh
        v.dcf_bear = (dcf_value(oe, max(g - spread, p.growth_floor - spread), r, tg) + net_cash) / sh
    elif oe is not None:
        v.notes.append("Owner earnings are negative: no cash-flow valuation")

    v.ncav_ps = None if s.ncav is None else s.ncav / sh_all
    v.tangible_bv_ps = None if s.tangible_equity is None else s.tangible_equity / sh_all
    floor = max(v.ncav_ps or 0.0, 0.0)

    earning = [x for x in (v.epv, v.dcf_base) if x is not None and x > 0]
    if earning:
        v.method = "earnings"
        roic = s.roic
        if roic is not None and roic >= 1.5 * r and v.dcf_base and v.dcf_base > 0:
            v.base = v.dcf_base
            v.notes.append(f"High return on capital ({roic:.0%}): growth adds value, so the estimate leans on cash-flow growth")
        elif roic is not None and roic < r and len(earning) == 2:
            v.base = min(earning)
            v.notes.append(f"Return on capital ({roic:.0%}) is below the {r:.0%} hurdle: growth is given no credit")
        else:
            v.base = mean(earning)
        v.bull = max([x for x in (v.epv, v.dcf_bull, v.base) if x is not None])
        lows = [x for x in (v.epv_low, v.dcf_bear) if x is not None]
        v.bear = max(min(lows), floor) if lows else floor
    elif (v.tangible_bv_ps or 0) > 0:
        v.method = "assets"
        v.base = v.tangible_bv_ps
        v.bull = v.tangible_bv_ps
        v.bear = floor
        v.notes.append("No earnings power: valued on tangible book value, with net current assets as the floor")
    else:
        v.notes.append("No positive earnings, cash flow or tangible assets to value")
        return v

    if v.ncav_ps and v.ncav_ps > v.base:
        v.base = v.ncav_ps
        v.notes.append(f"Net current assets alone are worth ${v.ncav_ps:,.2f} a share, more than the earnings justify")
    if v.method == "earnings" and v.tangible_bv_ps and v.tangible_bv_ps > v.bull:
        v.bull = v.tangible_bv_ps
        v.notes.append(f"Earnings are far below what the assets should earn: the bull case is a turnaround "
                       f"to tangible book value (${v.tangible_bv_ps:,.2f} a share)")
    v.bear = min(v.bear, v.base)
    v.bull = max(v.bull, v.base)
    price = s.price
    v.margin_of_safety = (v.base - price) / v.base
    v.upside = v.base / price - 1
    v.downside = max(0.0, 1 - v.bear / price)
    v.reward_risk = None if v.downside == 0 else v.upside / v.downside
    return v
