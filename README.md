# Value Hunter

A personal value-investing review: every holding gets a verdict (ADD / HOLD / TRIM / SELL / REVIEW)
with the reason in plain words, and a market-wide screen finds new, higher-risk value opportunities.
Results show in a private app on claude.ai. It suggests; you decide. It never trades.

> **This repository is public.** Holdings, prices and results stay in `portfolio/`, `out/` and
> `.cache/`, which git ignores, and in the private app. Don't commit them.

## How it decides

- **Value per share** comes from SEC filings: earnings power (normalised operating margin x revenue,
  no growth), discounted free cash flow after stock-based pay (5 years of growth fading to 2.5%),
  and net current assets as a floor. High-return businesses lean on the cash-flow model; businesses
  earning less than the 10% hurdle get no credit for growth. Bear and bull cases flex growth by 4 points.
- **Health checks**: Piotroski F-score (9 tests of improving fundamentals), Altman Z (distress risk),
  debt to earnings, cash burn.
- **Verdicts** (aggressive profile; `valuehunter/config.py` holds every threshold):
  - SELL when the price is above the bull value or more than 15% above the base value (peaked), or
    when the risk is out of proportion: distress with little upside, or a fall to the bear case at
    least 2x the rise to the base case.
  - TRIM when a position is over 20% of the portfolio, or the price sits just above fair value.
  - ADD when the price is 25%+ below value, the F-score is 4+ and there's no distress.
  - REVIEW for banks and insurers, funds/ETFs, and companies the model can't value.
- **Screen**: SEC bulk data + bulk prices find the cheapest listed companies ($50M-$10B), then the
  full model ranks the shortlist on value 40%, quality 30%, safety 15%, small size 15%.

## Use it

Ask Claude in this repo to "run my value review" - the `value-review` skill
(`.claude/skills/value-review/SKILL.md`) reads your holdings from the app, runs the engine, checks the
flagged names against recent news and publishes to the app.

By hand:

```
pip install requests pytest
python -m valuehunter review --holdings portfolio/holdings.csv --screen   # -> out/review.json
python -m valuehunter value ACME --price 12.30
python -m pytest
```

`portfolio/holdings.csv` can be almost any broker export: it needs a ticker/symbol column and a
shares/quantity column; cost and price columns are used when present.

## Data

- Fundamentals: SEC EDGAR XBRL APIs (free). Set `SEC_USER_AGENT="<app> <your email>"` as SEC asks.
- Prices: a `price` column, `portfolio/prices.csv`, or a free API key: Tiingo (`TIINGO_API_KEY`,
  needed for the market screen) or Financial Modeling Prep (`FMP_API_KEY`).

Estimates from public filings and simple models can be wrong, especially for cyclical,
fast-changing or heavily adjusted businesses. Use the verdicts as prompts to look closer.
