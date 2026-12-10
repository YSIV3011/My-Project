# Value Review — design

## Intent

A tool the owner uses regularly to (1) review every holding, (2) find new
stocks using value-investing logic (buy a business for less than it is worth)
tilted toward higher-risk, higher-upside picks, and (3) flag holdings to sell:
ones that have run past what they are worth, or whose risk has grown out of
proportion to the return left. It suggests; the owner decides. It never trades.

## Goals

- One verdict per holding (ADD / HOLD / TRIM / SELL) with the reasons in plain words.
- A ranked list of new opportunities across US-listed companies.
- Every number traceable to its source (SEC filing period, price date).
- Repeatable: the same review can run weekly with one command or one request to Claude.

## Non-goals

- Placing trades, tax-lot optimisation, options, crypto, non-US listings (v1).
- Banks and insurers get a warning instead of a valuation: their accounts do not fit
  earnings-power or cash-flow models.

## Anti-goals

- Personal holdings in the public GitHub repo. Holdings and results live in
  gitignored files and in the private claude.ai app only.
- Black-box scores. Every verdict lists the rule that fired.

## Approaches considered

1. **Claude-hosted app + tested Python engine (chosen).** The engine (this repo)
   pulls SEC EDGAR fundamentals and prices, values each company, and writes
   `review.json`. A private claude.ai app shows it and can be installed as a desktop
   app. Claude runs the engine on request or on a schedule and adds judgement
   (news, filings) on the flagged names.
2. Stand-alone local app (Streamlit). Owner would have to run Python locally; no
   Claude judgement in the loop. Rejected: more setup, less insight.
3. Spreadsheet with GOOGLEFINANCE formulas. Cheap, but no filings data, no
   screening of the whole market, brittle formulas. Rejected.

## Data

- Fundamentals: SEC EDGAR companyfacts and frames APIs (free, official).
- Prices: pluggable provider: Tiingo or FMP (free API key), or a `price` column in
  the holdings file (e.g. from the Interactive Brokers connector).

## Valuation (per share)

- **Earnings power value (EPV):** normalised operating margin (average of up to 5 years,
  impairments added back) x current revenue, taxed at 21%, divided by the 10% required
  return, plus net cash. No growth assumed.
- **Discounted owner earnings:** the average of a cash view (operating cash flow - capex -
  stock pay, recent years) and an earnings view (normalised after-tax operating profit -
  capex above depreciation - stock pay), grown for 5 years at historical revenue growth
  (clamped -5%..12%) then faded to 2.5% terminal.
- **Base:** return on capital >= 15% -> discounted owner earnings (growth adds value);
  below 10% -> the lower of the two (growth gets no credit); otherwise their average.
  Never below net current assets per share (Graham).
- **Bear / bull:** growth -/+ 4 points and the lowest-margin EPV; bull is at least
  tangible book value (turnaround case); bear never below net current assets.
- Margin of safety = (base - price) / base.

## Verdict rules (defaults for the "aggressive" profile, all configurable)

- SELL (peaked): price above the bull value, or more than 15% above base value.
- SELL (risk out of proportion): distress (Altman Z < 1.81) with a weak
  Piotroski F-score (<= 3), or downside to bear value exceeds upside to base by 2x+.
- TRIM: position above the max weight (20%), or price within 0-15% above base value.
- ADD: margin of safety >= 25%, F-score >= 4, not in distress, weight below max.
- HOLD: everything else.

## Opportunity screen

Stage 1: SEC frames (one call per metric for all companies) + bulk prices ->
EV/EBIT, FCF yield, size. Stage 2: full valuation of the shortlist. Ranking
weights value 40%, business quality/improvement 30%, safety 15%, small size 15%.
Aggressive profile: market cap $50M-$10B, Altman grey zone allowed.

## Builder's calls

Package name `valuehunter`; Python 3.11+, requests + stdlib; pytest; results JSON
schema in `valuehunter/report.py`.
