"""Turn an SEC EDGAR companyfacts payload into the handful of figures a value review needs.

SEC reports each figure under one of several XBRL concept names, and companies switch
names over the years. Each key below lists its concepts in priority order; for every
reporting period the value comes from the first concept that reports it.
"""
from __future__ import annotations

import re

from dataclasses import dataclass, field
from datetime import date, timedelta

DURATION = "duration"
INSTANT = "instant"

CONCEPTS: dict[str, tuple[str, list[str]]] = {
    # income statement and cash flow (durations)
    "revenue": (DURATION, [
        "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet",
    ]),
    "gross_profit": (DURATION, ["GrossProfit"]),
    "operating_income": (DURATION, ["OperatingIncomeLoss"]),
    "net_income": (DURATION, [
        "NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic",
    ]),
    "pretax_income": (DURATION, [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ]),
    "interest_expense": (DURATION, [
        "InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt",
    ]),
    "ocf": (DURATION, [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ]),
    "capex": (DURATION, [
        "PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
        "PaymentsToAcquireOilAndGasPropertyAndEquipment", "PaymentsToAcquireOilAndGasProperty",
    ]),
    "rd": (DURATION, ["ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"]),
    "sga": (DURATION, ["SellingGeneralAndAdministrativeExpense", "GeneralAndAdministrativeExpense"]),
    "acquisitions": (DURATION, [
        "PaymentsToAcquireBusinessesNetOfCashAcquired", "PaymentsToAcquireBusinessesGross",
    ]),
    "d_and_a": (DURATION, [
        "DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
        "DepreciationAmortizationAndAccretionNet", "Depreciation",
    ]),
    "sbc": (DURATION, ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"]),
    # non-cash write-downs, added back when normalising margins (one concept per period, no double count)
    "impairments": (DURATION, [
        "GoodwillAndIntangibleAssetImpairment", "AssetImpairmentCharges", "GoodwillImpairmentLoss",
        "ImpairmentOfIntangibleAssetsExcludingGoodwill",
    ]),
    "dividends": (DURATION, ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"]),
    "buybacks": (DURATION, ["PaymentsForRepurchaseOfCommonStock"]),
    "diluted_shares_avg": (DURATION, ["WeightedAverageNumberOfDilutedSharesOutstanding"]),
    "profit_loss": (DURATION, ["ProfitLoss"]),  # consolidated profit, minority holders' share included
    "investing_cf": (DURATION, ["NetCashProvidedByUsedInInvestingActivities"]),
    # balance sheet (instants)
    "receivables": (INSTANT, ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"]),
    "ppe_net": (INSTANT, ["PropertyPlantAndEquipmentNet"]),
    "cash": (INSTANT, [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash",
    ]),
    "short_investments": (INSTANT, [
        "ShortTermInvestments", "MarketableSecuritiesCurrent",
        "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    ]),
    "current_assets": (INSTANT, ["AssetsCurrent"]),
    "current_liabilities": (INSTANT, ["LiabilitiesCurrent"]),
    "total_assets": (INSTANT, ["Assets"]),
    "total_liabilities": (INSTANT, ["Liabilities"]),
    "liabilities_and_equity": (INSTANT, ["LiabilitiesAndStockholdersEquity"]),
    "equity": (INSTANT, [
        "StockholdersEquity", "PartnersCapital", "MembersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ]),
    "equity_incl_nci": (INSTANT, [
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest", "StockholdersEquity",
    ]),
    "retained_earnings": (INSTANT, ["RetainedEarningsAccumulatedDeficit"]),
    "goodwill": (INSTANT, ["Goodwill"]),
    "intangibles": (INSTANT, [
        "IntangibleAssetsNetExcludingGoodwill", "FiniteLivedIntangibleAssetsNet",
    ]),
    "debt_total": (INSTANT, ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"]),
    "debt_noncurrent": (INSTANT, ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"]),
    "debt_current": (INSTANT, [
        "LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "DebtCurrent",
    ]),
    "debt_short": (INSTANT, ["ShortTermBorrowings", "CommercialPaper"]),
    "shares_outstanding": (INSTANT, ["CommonStockSharesOutstanding"]),
}

DEI_SHARES = "EntityCommonStockSharesOutstanding"


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _days(start: str, end: str) -> int:
    return (_d(end) - _d(start)).days


def _near(a: str, b: date, tol: int) -> bool:
    return abs((_d(a) - b).days) <= tol


def _dedupe(facts: list[dict]) -> dict[tuple, dict]:
    """One fact per (start, end) period; the latest filing wins (restatements)."""
    out: dict[tuple, dict] = {}
    for f in facts:
        if "val" not in f or "end" not in f:
            continue
        k = (f.get("start"), f["end"])
        if k not in out or f.get("filed", "") >= out[k].get("filed", ""):
            out[k] = f
    return out


def _units(entry: dict) -> list[dict]:
    units = entry.get("units", {})
    for u in ("USD", "shares"):
        if u in units:
            return units[u]
    return next(iter(units.values()), [])


@dataclass
class Fundamentals:
    cik: int
    name: str
    series: dict[str, dict[tuple, float]] = field(default_factory=dict)
    dei_shares: dict[str, float] = field(default_factory=dict)
    investment_company: bool = False  # funds and business development companies report "net investment income"
    partnership: bool = False         # a listed limited partnership: K-1s, and extra US withholding for non-US owners

    # ---- durations -------------------------------------------------------
    def annual(self, key: str) -> list[tuple[str, float]]:
        by_end: dict[str, float] = {}
        for (start, end), val in self.series.get(key, {}).items():
            if start and 350 <= _days(start, end) <= 380:
                by_end[end] = val
        return sorted(by_end.items())

    def _ttm(self, key: str) -> tuple[float | None, str | None]:
        annual = [(s, e, v) for (s, e), v in self.series.get(key, {}).items()
                  if s and 350 <= _days(s, e) <= 380]
        if not annual:
            return None, None
        sa, ea, va = max(annual, key=lambda t: t[1])
        ref = self.balance_date()
        if ref and (_d(ref) - _d(ea)).days > 550:
            return None, None  # concept no longer reported
        ytd_start = _d(ea) + timedelta(days=1)
        ytds = [(s, e, v) for (s, e), v in self.series[key].items()
                if s and e > ea and _days(s, e) < 350 and _near(s, ytd_start, 15)]
        if ytds:
            _, eq, vq = max(ytds, key=lambda t: t[1])
            prior_end = _d(eq) - timedelta(days=365)
            for (s, e), v in self.series[key].items():
                if s and _near(s, _d(sa), 15) and _near(e, prior_end, 10):
                    return va + vq - v, eq
        return va, ea

    def ttm(self, key: str) -> float | None:
        return self._ttm(key)[0]

    def ttm_end(self, key: str) -> str | None:
        return self._ttm(key)[1]

    # ---- instants --------------------------------------------------------
    def _instants(self, key: str) -> dict[str, float]:
        return {end: v for (_, end), v in self.series.get(key, {}).items()}

    def latest(self, key: str) -> float | None:
        pts = self._instants(key)
        return pts[max(pts)] if pts else None

    def latest_date(self, key: str) -> str | None:
        pts = self._instants(key)
        return max(pts) if pts else None

    def instant_at(self, key: str, when: str, tol: int = 10) -> float | None:
        pts = self._instants(key)
        if when in pts:
            return pts[when]
        near = [(abs((_d(e) - _d(when)).days), e) for e in pts if _near(e, _d(when), tol)]
        return pts[min(near)[1]] if near else None

    def balance_date(self) -> str | None:
        dates = [self.latest_date(k) for k in ("total_assets", "equity", "current_assets", "cash")]
        dates = [d for d in dates if d]
        if not dates:
            dates = [self.latest_date(k) for k in ("debt_total", "debt_noncurrent", "debt_current", "debt_short")]
            dates = [d for d in dates if d]
        return max(dates) if dates else None

    def at_balance(self, key: str) -> float | None:
        bd = self.balance_date()
        return self.instant_at(key, bd, tol=100) if bd else None

    # ---- composites ------------------------------------------------------
    def total_debt(self) -> float:
        bd = self.balance_date()
        return self.debt_at(bd, tol=100) if bd else 0.0

    def debt_at(self, when: str, tol: int = 40) -> float:
        def at(key):
            return self.instant_at(key, when, tol=tol)
        short = at("debt_short") or 0.0
        total = at("debt_total")
        if total is None:
            total = (at("debt_noncurrent") or 0.0) + (at("debt_current") or 0.0)
        return total + short

    def shares(self) -> float | None:
        cands: list[tuple[str, int, float]] = []
        if self.dei_shares:
            d = max(self.dei_shares)
            cands.append((d, 1, self.dei_shares[d]))
        d = self.latest_date("shares_outstanding")
        if d:
            cands.append((d, 0, self._instants("shares_outstanding")[d]))
        best = max(cands)[2] if cands else None
        diluted = self.ttm("diluted_shares_avg")
        if annual := self.annual("diluted_shares_avg"):
            diluted = annual[-1][1] if diluted is None else diluted
        # multi-class companies often report one class only on the cover page
        if diluted and (best is None or best < 0.5 * diluted):
            return diluted
        return best


PARTNERSHIP_NAME = re.compile(r"(\bL\.?\s?P\.?|\bLIMITED PARTNERSHIP)\s*$", re.I)


def is_partnership(name: str) -> bool:
    """By legal name. Accounting tags are no help: many corporations hold partnership units.
    A few LPs elect to be taxed as corporations; treating them as partnerships only errs on caution."""
    return bool(PARTNERSHIP_NAME.search((name or "").strip()))


def extract(companyfacts: dict) -> Fundamentals:
    facts = companyfacts.get("facts", {})
    gaap = facts.get("us-gaap", {})
    out = Fundamentals(cik=int(companyfacts.get("cik", 0) or 0), name=companyfacts.get("entityName", ""))
    for key, (_kind, concepts) in CONCEPTS.items():
        merged: dict[tuple, float] = {}
        for concept in reversed(concepts):  # higher priority overwrites
            if concept in gaap:
                for k, f in _dedupe(_units(gaap[concept])).items():
                    merged[k] = float(f["val"])
        if merged:
            out.series[key] = merged
    out.investment_company = any(k.startswith("NetInvestmentIncome") for k in gaap)
    out.partnership = is_partnership(out.name)
    dei = facts.get("dei", {})
    if DEI_SHARES in dei:
        for (_, end), f in _dedupe(_units(dei[DEI_SHARES])).items():
            out.dei_shares[end] = float(f["val"])
    return out
