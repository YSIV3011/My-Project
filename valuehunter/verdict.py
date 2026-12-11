"""ADD / HOLD / TRIM / SELL / REVIEW for one holding, with the rule that fired written out in plain words."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .config import Profile
from .sectors import kind as sector_kind, uses_altman

DISTRESS_Z = 1.81
SAFE_Z = 2.99
Z_CUTS = {"Z": (DISTRESS_Z, SAFE_Z), "Z''": (1.1, 2.6)}   # (distress below, safe above) per Altman model


def z_zone(z: float | None, model: str | None = "Z") -> str | None:
    """distress, grey or safe, using the cut-offs of the Altman model the score came from."""
    if z is None:
        return None
    lo, hi = Z_CUTS.get(model or "Z", Z_CUTS["Z"])
    return "distress" if z < lo else "grey" if z < hi else "safe"


@dataclass
class Verdict:
    action: str
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _money(x: float) -> str:
    return f"${x:,.2f}"


def _pct(x: float) -> str:
    return f"{x:+.0%}"


def is_financial(sic: int | None) -> bool:
    return sic is not None and 6000 <= sic <= 6799


def judge(s, v, weight: float, p: Profile, sic: int | None = None, kind: str | None = None,
          band: str | None = None) -> Verdict:
    warnings: list[str] = []
    kind = kind or sector_kind(sic)
    z = getattr(s, "altman_z", None) if uses_altman(sic) else None
    zm = getattr(s, "altman_model", "Z") or "Z"
    zone = z_zone(z, zm)
    zl = "Altman Z''" if zm == "Z''" else "Altman Z"
    fs = getattr(s, "fscore", None)
    distressed = zone == "distress" and (fs is None or fs <= p.weak_fscore)

    if kind == "skip":
        return Verdict("REVIEW", ["Fund, trust, REIT or property company: earnings-power and cash-flow models "
                                  "do not fit. Judge it on asset value, payout and filings."], warnings)
    if v.base is None:
        return Verdict("REVIEW", ["Could not estimate a value from SEC filings (no positive earnings, cash flow "
                                  "or tangible assets). Check the latest filings by hand."], warnings)

    price = s.price
    if zone == "distress" and not distressed:
        warnings.append(f"{zl} {z:.1f} is in the distress zone, though the F-score ({fs}/9) is holding up")
    elif zone == "grey":
        warnings.append(f"Balance sheet in the grey zone ({zl} {z:.1f})")
    if fs is not None and fs <= p.weak_fscore and not distressed:
        warnings.append(f"Fundamentals weakening (F-score {fs}/9)")
    nde = getattr(s, "net_debt_ebitda", None) if kind == "operating" else None
    if nde is not None and nde > 4:
        warnings.append(f"Heavy debt: net debt is {nde:.1f}x operating earnings before depreciation")
    oe = getattr(s, "owner_earnings", None)
    if oe is not None and oe < 0 and getattr(v, "growth_investing", False):
        warnings.append("Free cash flow is negative because of heavy growth spending: fine while the new capacity "
                        "earns its keep, a real risk if demand disappoints")
    elif oe is not None and oe < 0:
        warnings.append("Burning cash: free cash flow after stock pay is negative")

    if v.margin_of_safety is not None and v.margin_of_safety > 0.8:
        warnings.insert(0, "Looks almost too cheap (price under a fifth of the estimate): usually a one-off, a spin-off, "
                           "a pending deal or a data quirk. Check the filings and news before acting.")

    # 1. peaked (a high-return business still compounding near the hurdle is trimmed, not sold)
    irr, ronic = getattr(v, "implied_return", None), getattr(v, "ronic", None)
    compounder = (irr is not None and ronic is not None and ronic >= 1.5 * p.discount_rate
                  and irr >= p.compounder_return_floor)
    peaked = None
    if price >= v.bull:
        peaked = (f"Price {_money(price)} is above even the optimistic value {_money(v.bull)}: "
                  "the market already pays for the best case")
    elif price > v.base * (1 + (prem := p.sell_premiums.get(band, p.sell_premium))):
        sure = f" (more than the {prem:.0%} allowed for its {band} uncertainty)" if band else ""
        peaked = (f"Price {_money(price)} is {_pct(price / v.base - 1)} above the estimated value "
                  f"{_money(v.base)}{sure}: no margin of safety left, and then some")
    if peaked and compounder:
        return Verdict("TRIM", [f"{peaked}. But it earns {ronic:.0%} on new investment and should still return "
                                f"about {irr:.1%} a year from here, a little under your {p.discount_rate:.0%} hurdle: "
                                "trim and move the money to cheaper ideas, rather than sell it all."], warnings)
    if peaked:
        tail = "" if irr is None else f" Expected return from here: about {irr:.1%} a year."
        return Verdict("SELL", [f"{peaked}.{tail}"], warnings)

    # 2. risk out of proportion to the return left
    if distressed:
        msg = (f"Signs of financial distress: {zl} {z:.1f} with F-score "
               f"{'n/a' if fs is None else f'{fs}/9'}")
        if v.upside < p.distress_upside_ok:
            return Verdict("SELL", [f"{msg}, and only {_pct(v.upside)} upside to the estimated value."], warnings)
        warnings.insert(0, f"{msg}. Held only because upside is {_pct(v.upside)}: keep the position small.")
    if v.downside > p.max_loss:
        fall = f"Could fall {_pct(-v.downside)} in the bear case ({_money(v.bear)}), beyond your {p.max_loss:.0%} loss limit"
        if v.reward_risk is None or v.reward_risk < p.loss_trim_ratio:
            return Verdict("SELL", [f"{fall}, and the {_pct(v.upside)} upside doesn't make up for it."], warnings)
        if weight < p.small_position:
            warnings.insert(0, f"{fall}. Upside is {_pct(v.upside)}, and at {weight:.0%} of the portfolio the "
                               "position is already small: don't add.")
        else:
            return Verdict("TRIM", [f"{fall}. The upside ({_pct(v.upside)}) is big enough to keep it, "
                                    f"but only as a small position (under {p.small_position:.0%})."], warnings)
    if (v.upside > 0 and v.downside >= p.big_downside and v.reward_risk is not None
            and v.reward_risk < p.reward_risk_min):
        return Verdict("SELL", [f"Risk out of proportion: {_pct(-v.downside)} to the bear case "
                                f"({_money(v.bear)}) against {_pct(v.upside)} to the estimated value "
                                f"({_money(v.base)})."], warnings)

    # 3. trim
    mcap = getattr(s, "market_cap", None)
    cap = min(p.max_position, p.small_cap_position) if mcap and mcap < p.small_cap else p.max_position
    if weight > cap:
        small = " for a company this size" if cap < p.max_position else ""
        return Verdict("TRIM", [f"Position is {weight:.0%} of the portfolio (limit {cap:.0%}{small}): "
                                "one bad surprise would hurt too much."], warnings)
    if price > v.base * (1 + p.trim_band):
        return Verdict("TRIM", [f"Trading at about fair value ({_pct(price / v.base - 1)} vs the estimated value "
                                f"{_money(v.base)}): little return left for the risk."], warnings)

    # 4. add
    quality_ok = fs is None or fs >= p.min_fscore_add
    burning = oe is not None and oe < 0
    if v.margin_of_safety >= p.add_mos and quality_ok and not distressed and v.downside <= p.max_loss and not burning:
        fs_txt = "" if fs is None else f", F-score {fs}/9"
        return Verdict("ADD", [f"Trading {v.margin_of_safety:.0%} below the estimated value {_money(v.base)}"
                               f" ({_pct(v.upside)} upside{fs_txt})."], warnings)

    reason = (f"Below the estimated value {_money(v.base)} by {v.margin_of_safety:.0%} "
              f"({_pct(v.upside)} upside)")
    if v.margin_of_safety >= p.add_mos and not quality_ok:
        reason += f", but the F-score ({fs}/9) is too weak to add more"
    elif v.margin_of_safety >= p.add_mos and burning:
        reason += ", but it is burning cash, so not adding until cash flow turns positive"
    return Verdict("HOLD", [reason + "."], warnings)
