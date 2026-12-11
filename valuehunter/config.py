"""Risk profiles: every threshold the verdicts and the screen use, in one place."""
from __future__ import annotations

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Profile:
    name: str
    # valuation
    discount_rate: float = 0.10       # required annual return
    terminal_growth: float = 0.025
    tax_rate: float = 0.21
    growth_cap: float = 0.15          # highest growth assumed for the next 5 years
    ronic_cap: float = 0.50           # highest return assumed on new investment
    growth_floor: float = -0.05
    scenario_spread: float = 0.04     # bull / bear growth = base +/- this
    # fades, from 2009-2024 SEC filings of ~5,000 US companies (method log, 11 Dec 2026): a company's
    # next-5-year sales growth kept only ~0.2-0.5 of its gap to the typical company's (~4.5% a year), while
    # its operating return kept about half its edge over 10 years. Returns persist; growth mostly doesn't.
    growth_base: float = 0.045        # the typical listed company's yearly sales growth over 5 years
    growth_keep: float = 0.5          # share of the gap to that rate a company keeps for the next 5 years
    return_keep: float = 0.5          # share of the return above the hurdle new investment keeps forever
    # verdicts for holdings
    sell_premium: float = 0.35        # SELL when price is this far above base value (uncertainty unknown)
    # Morningstar's 1-star premiums: the less certain the estimate, the further above it before selling
    sell_premiums: dict = field(default_factory=lambda: {"low": 0.25, "medium": 0.35, "high": 0.55,
                                                         "very high": 0.75})
    trim_band: float = 0.05           # TRIM only when the price is more than this above the estimated value
    compounder_return_floor: float = 0.08  # ... but only TRIM a high-return business still compounding at this rate
    add_mos: float = 0.25             # ADD when price is at least this far below base value
    min_fscore_add: int = 4
    weak_fscore: int = 3
    distress_upside_ok: float = 0.50  # a distressed stock is held only if upside is at least this
    reward_risk_min: float = 0.5      # SELL when upside / downside falls below this ...
    big_downside: float = 0.30        # ... and the downside is at least this big
    max_loss: float = 0.35            # owner's limit: largest bear-case loss accepted on one stock
    loss_trim_ratio: float = 2.0      # beyond the limit, keep (trimmed) only if upside >= this x the loss
    small_position: float = 0.05      # below this weight a beyond-limit stock is already small: hold
    max_position: float = 0.20
    max_sector: float = 0.40          # at most this share of the portfolio in one broad sector
    # plan: sizing and moves
    position_risk: float = 0.10       # a position's stress loss may cost at most this share of the portfolio
    min_position: float = 0.03        # don't suggest buys smaller than this
    max_new_positions: int = 8        # room to spread across 10+ holdings
    # stress: how far a stock can really fall, not just the model's bad case
    stress_vol_mult: float = 1.5      # a bad year is about 1.5x the stock's usual yearly price swing
    small_cap: float = 2e9            # companies below this market value ...
    small_cap_floor: float = 0.35     # ... can fall at least this far (small value fell 40-55% in 2008-09)
    small_cap_position: float = 0.12  # ... and are held at no more than this
    stress_cap: float = 0.80
    cash_reserve: float = 0.02
    cash_yield: float = 0.04
    # the owner's tax position: a non-US investor whose country has no income tax treaty with the US
    dividend_withholding: float = 0.30  # US tax withheld from dividends; counted in every expected return
    taxed_on_gains: bool = False        # no US tax on stock gains for non-US investors
    exclude_partnerships: bool = True   # listed partnerships: 10% of the whole sale amount withheld, payouts taxed
    estate_tax_threshold: float = 60_000  # US shares above this can face US estate tax (up to 40%) for non-US owners
    # screen
    mcap_min: float = 50e6
    mcap_max: float = 10e9
    screen_min_mos: float = 0.20      # screen floor; the discount actually required depends on uncertainty
    uncertainty_discounts: dict = field(default_factory=lambda: {"low": 0.20, "medium": 0.30, "high": 0.40,
                                                                 "very high": 0.50})
    allow_grey_zone: bool = True
    weights: dict = field(default_factory=lambda: {"value": 0.40, "quality": 0.30, "safety": 0.15, "size": 0.15})


PROFILES: dict[str, Profile] = {
    "aggressive": Profile(name="aggressive"),
    "moderate": Profile(
        name="moderate", growth_cap=0.10, ronic_cap=0.30, compounder_return_floor=0.075, add_mos=0.35, min_fscore_add=6, weak_fscore=4, distress_upside_ok=1.0,
        reward_risk_min=1.0, big_downside=0.20, max_loss=0.25, max_position=0.10, position_risk=0.03, mcap_min=300e6, mcap_max=200e9,
        screen_min_mos=0.35, allow_grey_zone=False,
        weights={"value": 0.35, "quality": 0.30, "safety": 0.30, "size": 0.05},
    ),
}


def profile(name: str = "aggressive", **overrides) -> Profile:
    return replace(PROFILES[name], **overrides) if overrides else PROFILES[name]
