"""What one share is worth: earnings power, discounted owner earnings and asset value, as a bear/base/bull range."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from statistics import mean, median

from .config import Profile
from .facts import Fundamentals
from .metrics import Snapshot, effective_capex, rd_capital
from .sectors import is_cyclical


def dcf_value(cf: float, g: float, r: float, tg: float, high_years: int = 5, fade_years: int = 5) -> float:
    """Present value of a cash flow growing at g for high_years, fading linearly to tg, then tg forever."""
    pv, c = 0.0, cf
    for t in range(1, high_years + fade_years + 1):
        rate = g if t <= high_years else g + (tg - g) * (t - high_years) / fade_years
        c *= 1 + rate
        pv += c / (1 + r) ** t
    terminal = c * (1 + tg) / (r - tg)
    return pv + terminal / (1 + r) ** (high_years + fade_years)


MAX_REINVEST = 0.8

VALUATION_KEYS = ("method", "bear", "base", "bull", "margin_of_safety", "upside", "downside", "reward_risk",
                  "epv", "epv_low", "dcf_base", "dcf_bull", "dcf_bear", "vd_base", "vd_bull", "vd_bear",
                  "ncav_ps", "tangible_bv_ps", "growth", "ronic", "implied_return", "dividend_yield", "implied_growth",
                  "implied_growth_capped", "growth_investing", "expected_value", "expected_upside",
                  "past_growth", "no_fade_growth", "no_fade_base")


def terminal_return(ronic: float, r: float, keep: float) -> float:
    """Return on new investment after year 10: only `keep` of the edge over the hurdle survives."""
    return r + keep * (ronic - r) if ronic > r else ronic


def value_driver(nopat: float, g: float, ronic: float, r: float, tg: float,
                 high_years: int = 5, fade_years: int = 5, keep: float = 0.5) -> float:
    """Present value of after-tax operating profit growing at g for high_years, fading to tg, where every
    year's growth costs g / ronic of that year's profit in new investment (the value-driver formula).
    Growth earning exactly the hurdle rate adds nothing; growth earning less destroys value.
    After year 10 new investment keeps only `keep` of its return above the hurdle (competition)."""
    ronic = max(ronic, 0.01)
    pv, n = 0.0, nopat
    for t in range(1, high_years + fade_years + 1):
        rate = g if t <= high_years else g + (tg - g) * (t - high_years) / fade_years
        rate = min(rate, MAX_REINVEST * ronic)      # growth can't outrun what reinvested profit can fund
        n *= 1 + rate
        pv += n * (1 - max(rate, 0.0) / ronic) / (1 + r) ** t
    term_ronic = terminal_return(ronic, r, keep)
    terminal = n * (1 + tg) * (1 - min(tg / term_ronic, 1.0)) / (r - tg)
    return pv + terminal / (1 + r) ** (high_years + fade_years)


def solve(fn, target: float, lo: float, hi: float, iters: int = 80) -> float | None:
    """x in [lo, hi] with fn(x) == target, for fn monotonic on the interval; None if target is outside."""
    flo, fhi = fn(lo) - target, fn(hi) - target
    if flo == 0:
        return lo
    if flo * fhi > 0:
        return None
    for _ in range(iters):
        mid = (lo + hi) / 2
        fm = fn(mid) - target
        if (fm > 0) == (flo > 0):
            lo, flo = mid, fm
        else:
            hi = mid
    return (lo + hi) / 2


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
    vd_base: float | None = None     # value-driver DCF (growth paid for at the company's return on capital)
    vd_bull: float | None = None
    vd_bear: float | None = None
    growth: float | None = None
    past_growth: float | None = None      # last 5 years' sales growth (capped), before the fade
    no_fade_growth: float | None = None   # the old way: past growth carries on
    no_fade_base: float | None = None     # base value the old way (no growth fade, returns never fade)
    ronic: float | None = None            # return assumed on new investment
    implied_return: float | None = None   # yearly return from today's price if the base case plays out
                                          # (after the owner's dividend withholding)
    dividend_yield: float | None = None
    rd_adjusted: bool = False             # research spending treated as investment
    special_dividend: bool = False        # the last year's payout included a one-off special dividend
    implied_growth: float | None = None   # 5-year growth today's price needs to earn the hurdle rate
    implied_growth_capped: bool = False
    growth_investing: bool = False        # capex well above depreciation while growing fast   # True: price needs more growth than the company's returns can fund
    expected_value: float | None = None   # 25% bear + 50% base + 25% bull
    expected_upside: float | None = None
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
    earnings view = normalised after-tax operating profit - capex above depreciation. Operating profit
    already counts stock pay as a cost, so it is not taken off a second time."""
    hist = _owner_earnings_history(f, s)
    cash_view = mean(hist) if hist else None
    margins = _margins(f)
    ebit = mean(margins) * s.revenue if margins and s.revenue else s.ebit
    earn_view = None
    if ebit is not None:
        nopat = ebit * (1 - p.tax_rate) if ebit > 0 else ebit
        growth_capex = max((s.capex or 0.0) - (s.d_and_a or 0.0), 0.0)
        earn_view = nopat - growth_capex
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


def _book_value(f: Fundamentals, s: Snapshot, p: Profile, v: Valuation) -> Valuation:
    """Banks, lenders, brokers and balance-sheet insurers: justified price-to-book,
    value = book x (ROE - g) / (r - g), with g the growth retained profit can fund (capped)."""
    r = p.discount_rate
    eq, ni, sh = s.equity, s.net_income, s.shares
    if not eq or eq <= 0 or ni is None or not sh:
        v.notes.append("Financial company without positive equity or profit in SEC data: not valued")
        return v
    roe = ni / eq
    div = f.ttm("dividends") or 0.0
    retention = 1 - div / ni if ni > 0 else 0.0
    g = min(max(roe * max(retention, 0.0), 0.0), 0.04)
    bvps = eq / sh
    tbv = None if s.tangible_equity is None else s.tangible_equity / sh

    def worth(x: float) -> float:
        return max(bvps * (x - g) / (r - g), 0.0)

    v.method, v.growth = "book", g
    v.base, v.bull, v.bear = worth(roe), worth(roe * 1.2), worth(roe * 0.7)
    v.tangible_bv_ps = tbv
    v.notes.append(f"Financial company: valued on book value (${bvps:,.2f} a share) and return on equity ({roe:.0%}), "
                   "not on cash flow")
    if v.base <= 0:
        v.notes.append("Return on equity is too low to justify any value above zero on this method")
        v.base = None
        return v
    price = s.price
    v.implied_return = g + bvps * (roe - g) / price if price > 0 else None
    return _finish(v, price)


def _finish(v: Valuation, price: float) -> Valuation:
    v.bear = min(v.bear, v.base)
    v.bull = max(v.bull, v.base)
    v.margin_of_safety = (v.base - price) / v.base
    v.upside = v.base / price - 1
    v.downside = max(0.0, 1 - v.bear / price)
    v.reward_risk = None if v.downside == 0 else v.upside / v.downside
    v.expected_value = 0.25 * v.bear + 0.5 * v.base + 0.25 * v.bull
    v.expected_upside = v.expected_value / price - 1
    return v


def value(f: Fundamentals, s: Snapshot, p: Profile, kind: str = "operating", sic: int | None = None) -> Valuation:
    v = _after_withholding(_value(f, s, p, kind, sic), f, s, p)
    if v.past_growth is not None and v.base is not None and (p.growth_keep < 1 or p.return_keep < 1):
        # the old way, for comparison: past growth carries on for 5 years and returns never fade
        old = _value(f, s, replace(p, growth_keep=1.0, return_keep=1.0), kind, sic)
        v.no_fade_growth, v.no_fade_base = old.growth, old.base
        if old.base is not None:
            v.notes.append(f"Growth fade: sales grew {v.past_growth:.1%} a year over the last 5 years; we assume "
                           f"{v.growth:.1%} for the next 5 and that only half the edge on new investment lasts. "
                           f"Assuming the past simply continues gives ${old.base:,.2f} instead of ${v.base:,.2f}. "
                           "In 2009-2024 filings the faded forecast missed by less, because fast growers "
                           "usually slowed.")
    return v


def regular_dividends(f: Fundamentals) -> tuple[float | None, bool]:
    """Last year's dividends without one-off specials: if the trailing payout is over twice the
    typical (median of up to 3 earlier fiscal years), the typical amount is used instead."""
    ttm = f.ttm("dividends")
    earlier = [v for _, v in f.annual("dividends")[:-1][-3:]]
    if ttm and earlier:
        typical = median(earlier)
        if typical > 0 and ttm > 2 * typical:
            return typical, True
    return ttm, False


def _after_withholding(v: Valuation, f: Fundamentals, s: Snapshot, p: Profile) -> Valuation:
    """Dividends reach a non-treaty foreign owner less the US withholding; buybacks and retained
    profit don't. The per-share values stay pre-tax; the expected yearly return is cut by w x yield."""
    (div, special), mcap = regular_dividends(f), s.market_cap
    if not div or div <= 0 or not mcap or mcap <= 0:
        return v
    if special:
        v.special_dividend = True
        v.notes.append("Last year's payout included a one-off special dividend: only the regular dividend is "
                       "counted in the yield")
    v.dividend_yield = div / mcap
    cost = p.dividend_withholding * v.dividend_yield
    if v.implied_return is not None and cost > 0:
        v.implied_return -= cost
        if cost >= 0.002:
            v.notes.append(f"Pays {v.dividend_yield:.1%} a year in dividends; the {p.dividend_withholding:.0%} US "
                           f"withholding costs you about {cost:.1%} a year (taken off the expected return)")
    return v


def _value(f: Fundamentals, s: Snapshot, p: Profile, kind: str = "operating", sic: int | None = None) -> Valuation:
    v = Valuation(method="none")
    sh = s.shares
    if not sh:
        v.notes.append("No share count in SEC filings")
        return v
    if kind == "book":
        return _book_value(f, s, p, v)
    net_cash = s.cash - s.debt
    r, tg, spread = p.discount_rate, p.terminal_growth, p.scenario_spread
    sh_all = sh
    if s.parent_share < 1.0:
        # minority holders own part of the consolidated business: count only the parent's share
        sh = sh / s.parent_share
        v.notes.append(f"Keeps about {s.parent_share:.0%} of its consolidated profit (minority holders own the rest): "
                       "earnings-based values scaled down")
    if s.capex_estimated:
        v.notes.append("Capital spending isn't reported as such: estimated from total investing cash flow or depreciation")

    def nopat_of(m: float, rev: float | None = None) -> float:
        ebit = m * (s.revenue if rev is None else rev)
        return ebit * (1 - p.tax_rate) if ebit > 0 else ebit

    cyclical = is_cyclical(sic)
    epv_rev = s.revenue
    if cyclical and s.revenue:
        sales = [x for _, x in f.annual("revenue")[-5:] if x > 0]
        if len(sales) >= 3:
            epv_rev = mean(sales)
            v.notes.append(f"Cyclical industry: earnings power uses average sales over {len(sales)} years "
                           f"(${epv_rev / 1e6:,.0f}M) instead of this year's (${s.revenue / 1e6:,.0f}M), and the "
                           "estimate is capped at earnings power")

    # 1. earnings power: normalised margin x current revenue, no growth
    margins = _margins(f)
    rd = rd_capital(f)
    rd_uplift = 0.0
    if rd and s.revenue:
        # research is an investment, not a running cost: add back this year's spending, take off the
        # wear on past years' spending, and count the unamortised research as capital
        rd_uplift = (rd["latest"] - rd["amortization"]) / s.revenue
        margins = [m + rd_uplift for m in margins]
        v.rd_adjusted = True
        v.notes.append(f"Research spending treated as investment ({rd['share_of_revenue']:.0%} of revenue), "
                       "written off over 5 years instead of all at once")
    epv_bad = None
    if margins and s.revenue:
        for attr, m in (("epv", mean(margins)), ("epv_low", min(margins))):
            setattr(v, attr, (nopat_of(m, epv_rev) / r + net_cash) / sh)
        epv_bad = (nopat_of((min(margins) + mean(margins)) / 2, epv_rev) / r + net_cash) / sh
    elif s.ebit is not None:
        nopat = s.ebit * (1 - p.tax_rate) if s.ebit > 0 else s.ebit
        v.epv = v.epv_low = (nopat / r + net_cash) / sh
        v.notes.append("Earnings power from the latest year only (no margin history)")

    g = _growth(f)
    g = 0.0 if g is None else min(max(g, p.growth_floor), p.growth_cap)
    v.past_growth = g
    # past sales growth barely persists (Chan, Karceski & Lakonishok 2003; our own test on SEC filings):
    # forecast = the typical company's growth + part of this company's gap to it
    g = p.growth_base + p.growth_keep * (g - p.growth_base)
    v.growth = g
    g_bull = min(g + spread, p.growth_cap + spread)
    g_bear = max(g - spread, p.growth_floor - spread)

    # 2. growth value: recent margin x revenue, growing, with growth paid for at the company's return on capital
    # return on new investment: today's return on capital, blended with the return on capital added lately
    # (a company in the middle of a build-out carries capital that isn't earning yet)
    roic = s.roic
    if rd and s.ebit is not None and s.equity is not None:
        invested = s.equity + s.debt - s.cash + rd["asset"]
        roic = (s.ebit + rd["latest"] - rd["amortization"]) * (1 - p.tax_rate) / invested if invested > 0 else roic
    ronic = None
    if roic is not None and roic > 0:
        inc = s.incremental_roic
        # a profit slump makes the incremental figure negative; count it, but no lower than half today's return
        ronic = roic if inc is None else mean([roic, min(max(inc, roic / 2), p.ronic_cap)])
        ronic = min(max(ronic, 0.02), p.ronic_cap)
        v.ronic = ronic
    nopat_base = None
    if margins and s.revenue and ronic:
        # base margin: the last three years averaged with the last twelve months (structural gains count half)
        recent = None if s.op_margin is None else s.op_margin + rd_uplift
        m_base = mean(margins[-3:]) if recent is None else mean([mean(margins[-3:]), recent])
        m_bull = max(margins[-1], m_base, recent or m_base)
        m_bear = (min(margins) + mean(margins)) / 2          # a bad year, not the worst one
        nopat_base = nopat_of(m_base)
        if nopat_base > 0:
            v.vd_base = (value_driver(nopat_base, g, ronic, r, tg, keep=p.return_keep) + net_cash) / sh
            v.vd_bull = (value_driver(nopat_of(m_bull), g_bull, ronic, r, tg, keep=p.return_keep) + net_cash) / sh
            if m_bear > 0:
                v.vd_bear = (value_driver(nopat_of(m_bear), g_bear, ronic, r, tg, keep=p.return_keep) + net_cash) / sh
        else:
            nopat_base = None

    # 3. discounted owner earnings (free cash flow minus stock pay): the cash check
    oe = owner_earnings(f, s, p)
    if oe is not None and oe > 0:
        v.dcf_base = (dcf_value(oe, g, r, tg) + net_cash) / sh
        v.dcf_bull = (dcf_value(oe, g_bull, r, tg) + net_cash) / sh
        v.dcf_bear = (dcf_value(oe, g_bear, r, tg) + net_cash) / sh
    elif oe is not None:
        v.notes.append("Owner earnings are negative: no cash-flow valuation")

    v.ncav_ps = None if s.ncav is None else s.ncav / sh_all
    v.tangible_bv_ps = None if s.tangible_equity is None else s.tangible_equity / sh_all
    floor = max(v.ncav_ps or 0.0, 0.0)

    growth_val = v.vd_base if v.vd_base is not None else v.dcf_base
    growth_bull = v.vd_bull if v.vd_bull is not None else v.dcf_bull
    growth_bear = v.vd_bear if v.vd_base is not None else v.dcf_bear
    earning = [x for x in (v.epv, growth_val) if x is not None and x > 0]
    if earning:
        v.method = "earnings"
        ret = ronic if ronic is not None else roic
        if ret is not None and ret >= 1.5 * r and growth_val and growth_val > 0:
            v.base = growth_val
            v.notes.append(f"High return on capital ({ret:.0%} on new investment): growth adds value, so the "
                           "estimate leans on growth")
        elif ret is not None and ret < r and len(earning) == 2:
            v.base = min(earning)
            v.notes.append(f"Return on new investment ({ret:.0%}) is below the {r:.0%} hurdle: growth is given no credit")
        else:
            v.base = mean(earning)
        # bear: a bad year's margin; growth only counts against the company when it pays its way
        # (a strong compounder's bad case is slower growth, not no growth at all)
        bad = epv_bad if epv_bad is not None else v.epv_low
        if ret is not None and ret >= 1.5 * r and growth_bear is not None:
            lows = [growth_bear]
        else:
            lows = [x for x in (bad, growth_bear if (ret is None or ret >= r) else None) if x is not None]
        # cash check: profit that doesn't turn into cash is worth less, unless the cash is going into growth
        capex, da = s.capex or 0.0, s.d_and_a or 0.0
        investing_for_growth = da > 0 and capex > 1.5 * da and g >= 0.05
        v.growth_investing = investing_for_growth
        weak_cash = oe is not None and (oe <= 0 or (v.dcf_base is not None and v.dcf_base < 0.6 * v.base))
        if weak_cash and investing_for_growth:
            v.notes.append(f"Spending heavily to grow (capital spending {capex / da:.1f}x depreciation): today's free "
                           "cash flow understates earning power, so the estimate assumes that spending earns the "
                           "company's usual return")
        elif weak_cash and v.vd_base is not None:
            anchor = v.dcf_base if v.dcf_base and v.dcf_base > 0 else floor
            v.base = mean([v.base, anchor])
            lows.append(anchor)
            v.notes.append("Cash generation lags reported profit: the estimate is pulled halfway toward the cash-flow value")
        if cyclical and v.epv and v.epv > 0 and v.base > v.epv:
            v.base = v.epv            # a cyclical at its peak: growth from the trough is not growth
        v.bull = max([x for x in (v.epv, growth_bull, v.base) if x is not None])
        v.bear = max(min(lows), floor) if lows else floor
    elif (v.tangible_bv_ps or 0) > 0:
        v.method = "assets"
        v.base = v.bull = v.tangible_bv_ps
        v.bear = floor
        v.notes.append("No earnings power: valued on tangible book value, with net current assets as the floor")
        if oe is not None and oe < 0:
            burn = -oe / sh_all
            v.base = v.tangible_bv_ps - 2 * burn
            v.bear = max((v.ncav_ps or 0.0) - burn, 0.0)
            v.notes.append(f"Burning about ${burn:,.2f} a share a year: the estimate takes two years of burn off "
                           "tangible book, and the bad case one year off net current assets")
            if v.base <= 0:
                v.notes.append("Nothing left after two years of cash burn: not valued")
                v.base = None
                return v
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

    # what today's price implies, on the growth model
    price = s.price
    if nopat_base and price > 0:
        def at_rate(x: float) -> float:
            return (value_driver(nopat_base, g, ronic, x, tg) + net_cash) / sh
        v.implied_return = solve(at_rate, price, tg + 0.005, 0.60)
        if v.implied_return is None and at_rate(0.60) > price:
            v.implied_return = 0.60
        if ronic > r + 0.005:
            def at_growth(x: float) -> float:
                return (value_driver(nopat_base, x, ronic, r, tg) + net_cash) / sh
            top = MAX_REINVEST * ronic
            v.implied_growth = solve(at_growth, price, -0.30, top)
            if v.implied_growth is None and at_growth(top) < price:
                v.implied_growth, v.implied_growth_capped = top, True
    return _finish(v, price)
