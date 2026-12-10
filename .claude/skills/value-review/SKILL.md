---
name: value-review
description: Run the owner's value-investing portfolio review end to end - read their holdings, value every position from SEC filings, flag what to sell, trim or add, screen the market for new higher-risk value opportunities, check the flagged names against recent news, and publish the result to their private "Value review" app on claude.ai. Use when the owner asks to review their portfolio, check their stocks, find new opportunities, or when a scheduled weekly review fires.
---

# Value review

The engine is the `valuehunter` package in this repo. It suggests; the owner decides.
Never place trades, even if a brokerage connector offers it.

**Privacy: this GitHub repository is public.** Holdings, prices and reviews live only in
`portfolio/`, `out/` and `.cache/` (all gitignored) and in the private app. Never commit them,
never paste the owner's positions into an issue, PR, commit message or code comment.

## 1. Get the holdings (first source that works)

1. **The app.** Find the artifact with `list_artifacts` (query "Value review", owned by the
   user). Call `db_list` with its slug, collection `holdings`, `as_file: true`, then:
   `python -m valuehunter.sync holdings <that file>` -> `portfolio/holdings.csv`.
2. **Interactive Brokers connector**, if its tools are loaded: read positions (ticker, quantity,
   average cost, market price) and write `portfolio/holdings.csv` with columns
   `ticker,shares,cost,price`. Read only.
3. A CSV the owner uploaded: `portfolio.load` reads most broker layouts as-is.

If the list is empty, stop and ask the owner to add holdings in the app.

## 2. Prices

The engine tries, in order: a `price` column in the holdings file, `portfolio/prices.csv`
(`ticker,price,date`), Tiingo (network secret on api.tiingo.com, or TIINGO_API_KEY), FMP
(FMP_API_KEY). Positions without a price come back as REVIEW. The market screen needs Tiingo's
bulk prices; without them it is skipped and the app says so.

## 3. Run

```
python -m valuehunter review --holdings portfolio/holdings.csv --screen
python -m valuehunter value TICKER --price 12.30      # one stock, quick look
```
Add `--profile moderate` only if the owner asks for less risk. Results: `out/review.json`.

## 4. Check the flagged names against the news

The model only sees filings. For every SELL, TRIM and ADD, and every opportunity (the list is
short), search the web for the last 90 days: earnings surprises, guidance changes, lawsuits, fraud
allegations, dilution or debt raises, takeover offers, management exits, spin-offs, lost customers.
Also compare each price with `TiingoPrices().quotes([...])`: a price far below the usual range
means something happened. Write what changes the picture, one short sentence each, with the date,
to `out/notes.json`:

```json
{"TICKER": {"verdict": "ok | caution | set_aside", "notes": ["Nov 12: ..."]}}
```

- `set_aside`: the trailing figures no longer describe the business (spin-off or split, a lost
  major customer, consolidates a company it barely owns, a pending sale at a fixed price). The
  idea moves to the app's "Set aside" list with the reason. Holdings are never removed.
- `caution`: real but worth knowing first (guidance cut, heavy debt, one-off gains in the figures,
  event-driven outcome). Shown in yellow on the card.
- A plain list of notes (no verdict) still works.

Then `python -m valuehunter.sync annotate out/review.json out/notes.json`.
Say plainly when news contradicts a verdict (for example a buyout offer above the bull value).
Traps seen in the first run (Dec 2026): Corteva after its seed spin-off, Verra Mobility after
losing Avis, Immersion consolidating Barnes & Noble Education.

## 5. Publish

`list_files` on the app, then `publish_files` with slug and base_version, files
`[{"as": "data/review.json", "path": "<abs path>/out/review.json"}]` (patch mode keeps the page;
add `{"as": "index.html", "path": "<abs path>/app/index.html"}` only if the page changed).
Then `python -m valuehunter.sync archive` to keep a dated copy in `out/history/`.

## 6. Tell the owner

Lead with the actions, most urgent first, one line each with the reason, then the top three
opportunities, then anything news changed. Compare with the previous file in `out/history/` when
there is one: what's new, what got cheaper or dearer. End with the app link. These are prompts to
look closer, not instructions; say so once, briefly.
