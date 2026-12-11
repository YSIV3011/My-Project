"""Point-in-time figures and ratios for one company at one price, plus Piotroski F-score and Altman Z."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .facts import Fundamentals

TAX = 0.21


def _div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def _sub(a, b):
    return None if a is None or b is None else a - b


def effective_capex(capex: float | None, d_and_a: float | None, investing_cf: float | None,
                    acquisitions: float | None = None) -> float | None:
    """Reported capex, unless it is missing or implausibly low next to depreciation (car fleets, oil wells
    and the like are often bought under other labels): then total investing outflow less money spent
    buying other companies, or 80% of depreciation."""
    da = d_and_a or 0.0
    if capex is not None and capex > 0 and capex >= 0.5 * da:
        return capex
    cands = [capex or 0.0]
    if investing_cf is not None and investing_cf < 0:
        cands.append(max(-investing_cf - max(acquisitions or 0.0, 0.0), 0.0))
    elif da > 0:
        cands.append(0.8 * da)
    best = max(cands)
    return best if (best or capex is not None) else None


@dataclass
class Snapshot:
    price: float
    shares: float | None
    market_cap: float | None
    cash: float
    debt: float
    ev: float | None
    revenue: float | None
    gross_profit: float | None
    ebit: float | None
    net_income: float | None
    ocf: float | None
    capex: float | None
    fcf: float | None
    sbc: float
    owner_earnings: float | None
    d_and_a: float | None
    interest_expense: float | None
    equity: float | None
    tangible_equity: float | None
    current_assets: float | None
    current_liabilities: float | None
    total_assets: float | None
    total_liabilities: float | None
    retained_earnings: float | None
    ncav: float | None
    period_end: str | None
    balance_date: str | None
    # ratios
    ev_ebit: float | None = None
    fcf_yield: float | None = None
    earnings_yield: float | None = None
    pe: float | None = None
    pb: float | None = None
    ptb: float | None = None
    roic: float | None = None
    incremental_roic: float | None = None
    op_margin: float | None = None
    interest_coverage: float | None = None
    net_debt_ebitda: float | None = None
    current_ratio: float | None = None
    debt_to_equity: float | None = None
    fscore: int | None = None
    fscore_detail: dict | None = None
    altman_z: float | None = None
    altman_model: str = "Z"          # "Z" for manufacturers, "Z''" (no sales term) for everyone else
    capex_estimated: bool = False
    parent_share: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)


def snapshot(f: Fundamentals, price: float, sic: int | None = None) -> Snapshot:
    shares = f.shares()
    mcap = price * shares if shares else None
    cash = (f.at_balance("cash") or 0.0) + (f.at_balance("short_investments") or 0.0)
    debt = f.total_debt()
    ocf, reported_capex, sbc = f.ttm("ocf"), f.ttm("capex"), f.ttm("sbc") or 0.0
    capex = effective_capex(reported_capex, f.ttm("d_and_a"), f.ttm("investing_cf"),
                            f.ttm("acquisitions"))
    fcf = None if ocf is None else ocf - (capex or 0.0)
    equity = f.at_balance("equity")
    ta = f.at_balance("total_assets")
    tl = f.at_balance("total_liabilities")
    if tl is None and ta is not None:
        eq_all = f.at_balance("equity_incl_nci")
        tl = _sub(ta, eq_all)
    ca = f.at_balance("current_assets")
    tangible = None if equity is None else equity - (f.at_balance("goodwill") or 0.0) - (f.at_balance("intangibles") or 0.0)
    s = Snapshot(
        price=price, shares=shares, market_cap=mcap, cash=cash, debt=debt,
        ev=None if mcap is None else mcap + debt - cash,
        revenue=f.ttm("revenue"), gross_profit=f.ttm("gross_profit"), ebit=f.ttm("operating_income"),
        net_income=f.ttm("net_income"), ocf=ocf, capex=capex, fcf=fcf, sbc=sbc,
        owner_earnings=None if fcf is None else fcf - sbc,
        d_and_a=f.ttm("d_and_a"), interest_expense=f.ttm("interest_expense"),
        equity=equity, tangible_equity=tangible, current_assets=ca,
        current_liabilities=f.at_balance("current_liabilities"), total_assets=ta, total_liabilities=tl,
        retained_earnings=f.at_balance("retained_earnings"), ncav=_sub(ca, tl),
        period_end=f.ttm_end("revenue") or f.ttm_end("operating_income"), balance_date=f.balance_date(),
    )
    s.ev_ebit = _div(s.ev, s.ebit) if (s.ebit or 0) > 0 else None
    s.fcf_yield = _div(s.owner_earnings, mcap)
    s.earnings_yield = _div(s.ebit, s.ev) if (s.ev or 0) > 0 else None
    s.pe = _div(mcap, s.net_income) if (s.net_income or 0) > 0 else None
    s.pb = _div(mcap, equity) if (equity or 0) > 0 else None
    s.ptb = _div(mcap, tangible) if (tangible or 0) > 0 else None
    invested = None if equity is None else equity + debt - cash
    s.roic = _div(None if s.ebit is None else s.ebit * (1 - TAX), invested) if (invested or 0) > 0 else None
    s.op_margin = _div(s.ebit, s.revenue) if (s.revenue or 0) > 0 else None
    s.interest_coverage = _div(s.ebit, s.interest_expense) if (s.interest_expense or 0) > 0 else None
    ebitda = None if s.ebit is None else s.ebit + (s.d_and_a or 0.0)
    s.net_debt_ebitda = _div(debt - cash, ebitda) if (ebitda or 0) > 0 else None
    s.current_ratio = _div(ca, s.current_liabilities)
    s.debt_to_equity = _div(debt, equity) if (equity or 0) > 0 else None
    s.capex_estimated = capex is not None and capex != reported_capex
    ni, pl = s.net_income, f.ttm("profit_loss")
    if ni and pl and ni > 0 and pl > 0 and ni < 0.95 * pl:
        s.parent_share = ni / pl
    s.incremental_roic = incremental_roic(f)
    s.fscore, s.fscore_detail = piotroski(f)
    s.altman_model = altman_model(sic)
    s.altman_z = altman_z(s, s.altman_model)
    return s


def incremental_roic(f, years: int = 3) -> float | None:
    """Return on the capital added over the last few years: change in after-tax operating profit divided by
    the change in invested capital (equity + debt - cash). Capital-light growth reads as 1.0 (100%)."""
    ebit = f.annual("operating_income")
    years = min(years, len(ebit) - 1)
    if years < 2:
        return None
    (e0, x0), (e1, x1) = ebit[-years - 1], ebit[-1]

    def invested(when: str) -> float | None:
        eq = f.instant_at("equity", when, tol=40)
        if eq is None:
            return None
        cash = (f.instant_at("cash", when, tol=40) or 0.0) + (f.instant_at("short_investments", when, tol=40) or 0.0)
        return eq + f.debt_at(when) - cash

    ic0, ic1 = invested(e0), invested(e1)
    if ic0 is None or ic1 is None:
        return None
    d_nopat, d_ic = (x1 - x0) * (1 - TAX), ic1 - ic0
    if d_ic <= 0:
        return 1.0 if d_nopat > 0 else None
    return d_nopat / d_ic


def altman_model(sic: int | None) -> str:
    """Altman built the original Z on manufacturers (SIC 2000-3999). For other companies he recommends Z'',
    which drops the sales term that penalises asset-heavy service firms such as utilities."""
    return "Z" if sic is None or 2000 <= sic <= 3999 else "Z''"


def altman_z(s: Snapshot, model: str = "Z") -> float | None:
    """Original Z: < 1.81 distress, 1.81-2.99 grey, > 2.99 safe.
    Z'' (Altman 1995, non-manufacturers): < 1.1 distress, 1.1-2.6 grey, > 2.6 safe."""
    ta = s.total_assets
    if model == "Z''":
        need = (ta, s.current_assets, s.current_liabilities, s.retained_earnings, s.ebit, s.equity,
                s.total_liabilities)
        if any(v is None for v in need) or not ta or ta <= 0 or not s.total_liabilities:
            return None
        return (6.56 * (s.current_assets - s.current_liabilities) / ta + 3.26 * s.retained_earnings / ta
                + 6.72 * s.ebit / ta + 1.05 * s.equity / s.total_liabilities)
    need = (ta, s.current_assets, s.current_liabilities, s.retained_earnings, s.ebit,
            s.market_cap, s.total_liabilities, s.revenue)
    if any(v is None for v in need) or not ta or ta <= 0 or not s.total_liabilities:
        return None
    return (1.2 * (s.current_assets - s.current_liabilities) / ta + 1.4 * s.retained_earnings / ta
            + 3.3 * s.ebit / ta + 0.6 * s.market_cap / s.total_liabilities + 1.0 * s.revenue / ta)


def piotroski(f: Fundamentals) -> tuple[int | None, dict]:
    """Piotroski F-score from the two latest fiscal years, scaled to 9 when a test lacks data."""
    rev = f.annual("revenue")
    ends = [e for e, _ in (f.annual("net_income") or rev)]
    if len(ends) < 2:
        return None, {}
    y1, y0 = ends[-1], ends[-2]

    def ann(key, end):
        return dict(f.annual(key)).get(end)

    def bal(key, end):
        return f.instant_at(key, end)

    def debt_at(end):
        total = bal("debt_total", end)
        if total is None:
            total = (bal("debt_noncurrent", end) or 0.0) + (bal("debt_current", end) or 0.0)
        return total

    ni1, ni0 = ann("net_income", y1), ann("net_income", y0)
    ta1, ta0 = bal("total_assets", y1), bal("total_assets", y0)
    cfo1 = ann("ocf", y1)
    roa1, roa0 = _div(ni1, ta1), _div(ni0, ta0)
    lev1, lev0 = _div(debt_at(y1), ta1), _div(debt_at(y0), ta0)
    cr1 = _div(bal("current_assets", y1), bal("current_liabilities", y1))
    cr0 = _div(bal("current_assets", y0), bal("current_liabilities", y0))
    sh1, sh0 = ann("diluted_shares_avg", y1), ann("diluted_shares_avg", y0)
    if sh1 is None or sh0 is None:
        sh1, sh0 = bal("shares_outstanding", y1), bal("shares_outstanding", y0)
    r1, r0 = ann("revenue", y1), ann("revenue", y0)
    gm1, gm0 = _div(ann("gross_profit", y1), r1), _div(ann("gross_profit", y0), r0)
    at1, at0 = _div(r1, ta1), _div(r0, ta0)

    def test(a, b, op):
        if a is None or b is None:
            return None
        return op(a, b)

    detail = {
        "positive_roa": None if roa1 is None else roa1 > 0,
        "positive_cash_flow": None if cfo1 is None else cfo1 > 0,
        "roa_improving": test(roa1, roa0, lambda a, b: a > b),
        "cash_flow_above_profit": test(cfo1, ni1, lambda a, b: a > b),
        "leverage_falling": test(lev1, lev0, lambda a, b: a < b or (a == 0 and b == 0)),
        "liquidity_improving": test(cr1, cr0, lambda a, b: a > b),
        "no_dilution": test(sh1, sh0, lambda a, b: a <= b * 1.005),
        "margin_improving": test(gm1, gm0, lambda a, b: a > b),
        "turnover_improving": test(at1, at0, lambda a, b: a > b),
    }
    known = [v for v in detail.values() if v is not None]
    if len(known) < 7:
        return None, detail
    return round(sum(known) * 9 / len(known)), detail


def rd_capital(f, life: int = 5) -> dict | None:
    """Research spending treated as an investment that wears out over `life` years (Damodaran; Arnott,
    Harvey, Kalesnik & Linnainmaa 2021): the unamortised research "asset" and this year's amortisation.
    None for companies spending under 3% of revenue on research, or with under two years of figures."""
    rd = f.annual("rd")
    if len(rd) < 2:
        return None
    by_year = [v for _, v in rd]
    latest = by_year[-1]
    revenue = dict(f.annual("revenue")).get(rd[-1][0])
    if not revenue or revenue <= 0 or latest / revenue < 0.03:
        return None

    def ago(k: int) -> float:
        return by_year[-1 - k] if k < len(by_year) else 0.0

    asset = sum(ago(k) * (1 - k / life) for k in range(life))
    amortization = sum(ago(k) for k in range(1, life + 1)) / life
    return {"asset": asset, "amortization": amortization, "latest": latest, "share_of_revenue": latest / revenue}
