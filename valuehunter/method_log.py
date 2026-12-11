"""A dated record of every change to the method, why it was made and the evidence behind it,
so the owner can see how the rules evolved and judge each change against its later results."""

METHOD_LOG = [
    {"date": "2026-12-10",
     "change": "Dividends counted after the 30% US withholding tax; listed partnerships excluded",
     "why": "Without a tax treaty the US keeps 30% of every dividend, and partnership units carry broker "
            "withholding on sale proceeds.",
     "source": "IRS Publication 515; IRC section 1446(f)"},
    {"date": "2026-12-10",
     "change": "Sector cap: at most 40% of the portfolio in one broad sector",
     "why": "Several cheap stocks in one sector are often one bet on that sector, not several bets.",
     "source": "Standard diversification practice; Morningstar portfolio X-ray sector exposure"},
    {"date": "2026-12-10",
     "change": "Trend gate: cheap stocks still falling wait on a watch list until they turn",
     "why": "Value bought while the price keeps falling tends to get cheaper first; value plus trend did better "
            "than value alone in published tests.",
     "source": "Asness, Moskowitz & Pedersen, Value and Momentum Everywhere (2013)"},
    {"date": "2026-12-10",
     "change": "Regular dividends only: a one-off special dividend no longer inflates the yield",
     "why": "A special payout made one stock look like it yielded over 50%.",
     "source": "Company filings: dividends declared per share"},
    {"date": "2026-12-10",
     "change": "Required discount grows with uncertainty: 20%, 30%, 40% or 50% below our value",
     "why": "The less certain our value, the bigger the cushion needed before buying.",
     "source": "Morningstar fair value and uncertainty rating methodology"},
    {"date": "2026-12-10",
     "change": "Research spending treated as an investment, written off over 5 years",
     "why": "Expensing all research at once understates the profits and the capital of companies that invest "
            "in ideas rather than buildings.",
     "source": "Arnott, Harvey, Kalesnik & Linnainmaa, Reports of Value's Death May Be Greatly Exaggerated (2021)"},
    {"date": "2026-12-10",
     "change": "Published methods panel: six long-tested methods vote on every stock",
     "why": "Agreement across independent methods is more reassuring than one model; disagreement shows where "
            "to look closer.",
     "source": "Greenblatt (2005); Piotroski (2000); Gray & Carlisle (2012); Frazzini, Kabiller & Pedersen (2018)"},
    {"date": "2026-12-10",
     "change": "Scorecard compares our top 5 picks with the Magic Formula's top 5",
     "why": "A simple published rule is the fair benchmark: if it keeps beating our picks, our method needs work.",
     "source": "Greenblatt, The Little Book That Beats the Market (2005)"},
    {"date": "2026-12-11",
     "change": "Stock pay no longer subtracted twice in the earnings view of owner earnings",
     "why": "Operating profit already counts stock pay as a cost; taking it off again undervalued companies "
            "that pay staff in shares (an independent method review found it).",
     "source": "US GAAP ASC 718 (stock pay is expensed in operating profit)"},
    {"date": "2026-12-11",
     "change": "Track record keeps every round trip: an idea dropped and flagged again keeps its earlier result",
     "why": "Overwriting the first stint erased losses and made the method look better than it was.",
     "source": "Standard performance-record practice (CFA Institute GIPS: no cherry-picking of periods)"},
]

