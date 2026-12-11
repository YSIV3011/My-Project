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
  position is sized so its stress loss costs at most 10% of the portfolio, capped at 20%, then scaled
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

## Checked against published methods

Every rule traces to a method with a long public record. Where our model and these methods
disagree, the app shows it; where a simple published rule beats us, the scorecard shows that too.

| Method | What it found | How it shaped a rule here |
|---|---|---|
| Greenblatt, *The Little Book That Beats the Market* (2005): the Magic Formula | Ranking by cheapness (EBIT/EV) plus return on capital beat the market over long periods | One of six checks on every stock, and the benchmark: the formula ranked across the whole market on Greenblatt's definitions, its top 5 bought monthly and held a year, against our top 5 and the S&P 500 |
| Piotroski, *Journal of Accounting Research* (2000): the F-score | Among cheap stocks, improving fundamentals separated winners from losers | Feeds conviction, the add rule and a check |
| Gray & Carlisle, *Quantitative Value* (2012) | EBIT/TEV was the best single price measure; screening out likely manipulators (Beneish M-score) and high accruals helped | EV/EBIT in the screen, Beneish and accruals as red flags, and a check |
| Morningstar fair value and uncertainty rating | The margin of safety should widen with the uncertainty of the estimate | Required discount of 20, 30, 40 or 50% by uncertainty band, and sell lines of 25, 35, 55 or 75% above value |
| Asness, Moskowitz & Pedersen, *Value and Momentum Everywhere* (2013) | Value and momentum work in every market and work best together | Trend gate: a cheap stock below its 200-day average with negative 12-1 month momentum waits until either recovers |
| Arnott, Harvey, Kalesnik & Linnainmaa (2021) | Treating research spending as an investment repaired much of value's recent weakness | Research spending capitalised over 5 years in profits, margins and return on capital |
| Frazzini, Kabiller & Pedersen, *Buffett's Alpha* (2018) | Buffett's record is largely cheap, safe, high-quality stocks held with discipline | Quality and safety check: high return on capital, modest debt, low beta |
| Sloan (1996); Lakonishok & Lee (2001) | High accruals predict weaker returns; clustered insider buying predicts better ones | Accounting flags and insider signals in the evidence and the brief |
| Chan, Karceski & Lakonishok, *The Level and Persistence of Growth Rates* (2003) | Past sales growth barely predicts future growth | Next 5 years' growth = typical 4.5% + half the company's lead; terminal return keeps half its edge over the hurdle. Both checked on 2009-2024 SEC filings (the old no-fade value is shown beside it) |
| Altman (1968; Z'' 1995) | Balance-sheet ratios predict bankruptcy; manufacturers and other companies need different models | Distress test: Z for manufacturers, Z'' for everyone else, each with its own cut-offs |
| Greenwald et al., *Value Investing: From Graham to Buffett and Beyond* (2001) | Earnings power should be measured on normal, not peak, conditions | Cyclical industries valued on 5-year average sales, never above earnings power |
| Small value stocks in 2008-09 (Fama-French data) | Cheap small companies fell 40-55% together | Stress loss per stock (model bad case, 1.5x yearly swing, 35% under $2B), portfolio kept within 35%, small companies capped at 12% |

The dated list of every change to the method, with its reason and evidence, is in
`valuehunter/method_log.py` and in the app. On 11 December 2026 two independent reviews (one of
the code, one of the method against these papers) led to the changes dated that day.

## Use it

Ask Claude in this repo to "run my value review" - the `value-review` skill
(`.claude/skills/value-review/SKILL.md`) reads your Interactive Brokers positions (read only), runs
the engine, researches every new or changed name against recent news and filings, and publishes to
the app. Two scheduled runs: a morning run after the US close (the full review plus a written
market brief: why the market moved, with sources, what it means for each holding, what most
people miss, and what to watch), and a short pre-open brief before New York opens.

By hand:

```
pip install requests pytest
python -m valuehunter daily --state state                                 # -> out/review.json
python -m valuehunter review --holdings portfolio/holdings.csv --screen   # without signals or memory
python -m valuehunter value ACME --price 12.30
python -m valuehunter market                                              # -> out/market.json
python -m valuehunter.brief check out/brief.json out/market.json
python -m pytest
```

`portfolio/holdings.csv` can be almost any broker export: it needs a ticker/symbol column and a
shares/quantity column; cost and price columns are used when present.

## Data

- Fundamentals: SEC EDGAR XBRL APIs (free). Set `SEC_USER_AGENT="<app> <your email>"` as SEC asks.
- Prices: a `price` column, `portfolio/prices.csv`, or a free API key: Tiingo (`TIINGO_API_KEY`,
  needed for the market screen, the price history and the S&P 500 benchmark) or Financial
  Modeling Prep (`FMP_API_KEY`).
- Market: Finnhub free plan (quotes, earnings calendar, news; the key is added by the
  environment's proxy) and FRED (Treasury yields, VIX, oil, the dollar; no key).

Estimates from public filings and simple models can be wrong, especially for cyclical,
fast-changing or heavily adjusted businesses. Use the verdicts as prompts to look closer.
