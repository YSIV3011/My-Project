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


def uses_altman(sic: int | None) -> bool:
    """Altman Z was built on manufacturers; it says nothing useful about insurers or lenders."""
    return sic is None or not (6000 <= sic <= 6799)
