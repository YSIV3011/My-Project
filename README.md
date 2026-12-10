# Value Hunter

A personal value-investing review: every holding gets a verdict (ADD / HOLD / TRIM / SELL / REVIEW)
with the reason in plain words, and a market-wide screen finds new, higher-risk value opportunities.
Results show in a private app on claude.ai. It suggests; you decide. It never trades.

> **This repository is public.** Holdings, prices and results stay in `portfolio/`, `out/`, `state/`
> and `.cache/`, which git ignores, and in the private app. Don't commit them.

## How it decides

- **Value per share** from SEC filings, three ways:
  - *Earnings power*: a normalised operating margin x revenue, after tax, no growth.
  - *Value-driver DCF*: profit grows at g for 5 years, then fades to 2.5%; every dollar of growth
    costs g / RONIC of profit in reinvestment (RONIC = return on new investment, the average of
    return on capital and the last 3 years' incremental return). Growth is capped at what the
    business can fund (80% of RONIC).
  - *Owner earnings* (cash after upkeep capex and stock pay), used to check the others.
  - Businesses earning well above the 10% hurdle lean on growth; those below it get no credit for
    growth; weak cash conversion pulls the value toward the cash figure. Banks and insurers use
    justified price-to-book: book x (ROE - g) / (r - g).
- **Bear / base / bull**: the bear uses a bad-year margin and slower growth, the bull the best recent
  margin. Expected value weights them 25 / 50 / 25.
- **What the price implies**: a reverse DCF solves the growth the price needs and the yearly return
  you'd earn from today's price if the base case comes true.
- **Health and red flags**: Piotroski F-score, Altman Z (not for financials), debt to earnings,
  Sloan accruals, dilution, Beneish M-score, 8-K events (auditor changes, restatements, defaults,
  late filings), insider buying and selling from Form 4s, and the price trend (momentum, drawdown,
  volatility, beta, falling knives).
- **Verdicts** (aggressive profile; `valuehunter/config.py` holds every threshold):
  - SELL when the price is above the bull value or more than 15% above base (peaked), or the risk is
    out of proportion to the return. A high-return compounder that still returns 8%+ a year from
    here is TRIMmed instead.
  - TRIM when a position is over 20% of the portfolio, or the price sits just above fair value.
  - ADD when the price is 25%+ below value with a decent F-score and no distress.
  - REVIEW for funds, REITs and companies the model can't value.
- **Conviction and sizing**: conviction (0.3-1.1) rises and falls with the F-score, distress, red
  flags, insider buying, falling knives, suspiciously deep discounts and the news check. Each
  position is sized so its bear case costs at most 6% of the portfolio, capped at 20%, then scaled
  by conviction. Anything that could lose more than 35% stays small.
- **The plan**: sales and trims fund the best-ranked ideas that passed a news check (at most 5 new
  positions, 3% minimum, 2% cash), and it shows the expected return, bear-case loss and largest
  position before and after.
- **Your taxes** (`config.py`): set for a non-US investor without a US tax treaty. The 30% US
  withholding on dividends comes off every expected return, listed partnerships are left out (10% of
  the sale amount withheld), and the plan warns when US shares pass the $60,000 estate-tax line.
- **Every day**: the review remembers the last one. It lists what changed (new ideas, verdict
  changes, big moves, red-flag filings), keeps a dated research ledger (re-checked weekly or on any
  change), and scores every idea from the day it was flagged against the S&P 500.
- **Screen**: SEC bulk data + bulk prices find the cheapest listed companies ($50M-$10B), then the
  full model ranks the shortlist on value 40%, quality 30%, safety 15%, small size 15%.

## Use it

Ask Claude in this repo to "run my value review" - the `value-review` skill
(`.claude/skills/value-review/SKILL.md`) reads your Interactive Brokers positions (read only), runs
the engine, researches every new or changed name against recent news and filings, and publishes to
the app. A scheduled task runs it every weekday after the US close.

By hand:

```
pip install requests pytest
python -m valuehunter daily --state state                                 # -> out/review.json
python -m valuehunter review --holdings portfolio/holdings.csv --screen   # without signals or memory
python -m valuehunter value ACME --price 12.30
python -m pytest
```

`portfolio/holdings.csv` can be almost any broker export: it needs a ticker/symbol column and a
shares/quantity column; cost and price columns are used when present.

## Data

- Fundamentals: SEC EDGAR XBRL APIs (free). Set `SEC_USER_AGENT="<app> <your email>"` as SEC asks.
- Prices: a `price` column, `portfolio/prices.csv`, or a free API key: Tiingo (`TIINGO_API_KEY`,
  needed for the market screen, the price history and the S&P 500 benchmark) or Financial
  Modeling Prep (`FMP_API_KEY`).

Estimates from public filings and simple models can be wrong, especially for cyclical,
fast-changing or heavily adjusted businesses. Use the verdicts as prompts to look closer.
