"""Which valuation fits a company, from its SEC industry code (SIC)."""
from __future__ import annotations

# Balance-sheet insurers: their liabilities are the business, so value them on book and return on equity.
_BOOK_INSURERS = {6311, 6321, 6331, 6351, 6361, 6399}


def kind(sic: int | None, investment_company: bool = False) -> str:
    """operating: earnings and cash-flow models (health plans and insurance brokers included);
    book: banks, lenders, brokers and balance-sheet insurers, valued on book value and ROE;
    skip: funds, trusts, REITs, real estate and shells, which the models can't value."""
    if investment_company:
        return "skip"
    if sic is None:
        return "operating"
    if 6000 <= sic <= 6299 or sic in _BOOK_INSURERS:
        return "book"
    if 6500 <= sic <= 6799:
        return "skip"
    return "operating"


# Industries whose sales swing with the economic cycle: mining and oil & gas, homebuilding, paper, basic
# chemicals, refining, primary metals and car makers. At a cycle peak their sales and margins are both high.
_CYCLICAL = ((1000, 1499), (1520, 1531), (2600, 2699), (2810, 2829), (2860, 2869), (2900, 2999),
             (3300, 3399), (3710, 3716))


def is_cyclical(sic: int | None) -> bool:
    return sic is not None and any(lo <= sic <= hi for lo, hi in _CYCLICAL)


def uses_altman(sic: int | None) -> bool:
    """Altman Z was built on manufacturers; it says nothing useful about insurers or lenders."""
    return sic is None or not (6000 <= sic <= 6799)


# Eleven broad sectors from SIC ranges, first match wins (overrides first). SIC predates today's
# sector scheme, so a few companies land differently (search engines file as software).
_BROAD = [
    ((6324, 6324), "Health Care"), ((6798, 6798), "Real Estate"),
    ((2830, 2836), "Health Care"), ((3841, 3851), "Health Care"), ((5047, 5047), "Health Care"),
    ((5122, 5122), "Health Care"), ((8000, 8099), "Health Care"),
    ((1300, 1399), "Energy"), ((2910, 2999), "Energy"), ((4610, 4619), "Energy"),
    ((2840, 2844), "Consumer Staples"), ((2000, 2199), "Consumer Staples"), ((5140, 5149), "Consumer Staples"),
    ((5400, 5499), "Consumer Staples"), ((5912, 5912), "Consumer Staples"),
    ((3570, 3579), "Information Technology"), ((3600, 3629), "Information Technology"),
    ((3640, 3699), "Information Technology"), ((3820, 3829), "Information Technology"),
    ((7370, 7379), "Information Technology"),
    ((4800, 4899), "Communication Services"), ((2710, 2799), "Communication Services"),
    ((7810, 7819), "Communication Services"),
    ((4900, 4999), "Utilities"), ((6500, 6599), "Real Estate"),
    ((6000, 6499), "Financials"), ((6700, 6799), "Financials"),
    ((1000, 1299), "Materials"), ((1400, 1499), "Materials"), ((2600, 2699), "Materials"),
    ((2800, 2899), "Materials"), ((3200, 3399), "Materials"),
    ((2300, 2399), "Consumer Discretionary"), ((2500, 2599), "Consumer Discretionary"),
    ((3000, 3199), "Consumer Discretionary"), ((3630, 3639), "Consumer Discretionary"),
    ((3710, 3716), "Consumer Discretionary"), ((3750, 3799), "Consumer Discretionary"),
    ((3940, 3949), "Consumer Discretionary"), ((5000, 5999), "Consumer Discretionary"),
    ((7000, 7099), "Consumer Discretionary"), ((7900, 7999), "Consumer Discretionary"),
    ((8200, 8299), "Consumer Discretionary"),
    ((1500, 1799), "Industrials"), ((3400, 3569), "Industrials"), ((3580, 3599), "Industrials"),
    ((3700, 3709), "Industrials"), ((3717, 3749), "Industrials"), ((3760, 3769), "Industrials"),
    ((3800, 3819), "Industrials"), ((3830, 3840), "Industrials"), ((4000, 4799), "Industrials"),
    ((7300, 7369), "Industrials"), ((7380, 7399), "Industrials"), ((8700, 8799), "Industrials"),
]


def broad(sic: int | None) -> str:
    """The broad sector, for spreading risk: one of eleven names, or "Other"."""
    if sic is None:
        return "Other"
    for (lo, hi), name in _BROAD:
        if lo <= sic <= hi:
            return name
    return "Other"
