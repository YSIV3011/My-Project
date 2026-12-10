"""How sure can we be of the value? Morningstar asks for a bigger discount the less certain the fair
value is; this does the same with three things the app measures: the bear-to-bull range, how much
the price swings, and company size."""
from __future__ import annotations

from .config import Profile

BANDS = ["low", "medium", "high", "very high"]


def uncertainty(valuation: dict, trend: dict | None, market_cap: float | None, p: Profile) -> dict:
    """{"band", "required" (discount needed before buying), "why"}."""
    points, why = 0, []
    base, bear, bull = (valuation or {}).get("base"), (valuation or {}).get("bear"), (valuation or {}).get("bull")
    if base and base > 0 and bear is not None and bull is not None:
        spread = (bull - bear) / base
        if spread >= 0.5:
            points += 2 if spread >= 1.0 else 1
            why.append(f"wide range of outcomes (bear to bull is {spread:.0%} of the estimate)")
    vol = (trend or {}).get("volatility")
    if trend is None:
        why.append("no price history to judge how much it swings")
    elif vol is not None and vol >= 0.40:
        points += 2 if vol >= 0.60 else 1
        why.append(f"the price swings a lot ({vol:.0%} a year)")
    if market_cap is not None and market_cap < 300e6:
        points += 1
        why.append("a very small company: fewer analysts, thinner trading")
    band = BANDS[min(points, 3)]
    return {"band": band, "required": p.uncertainty_discounts[band], "why": why}
