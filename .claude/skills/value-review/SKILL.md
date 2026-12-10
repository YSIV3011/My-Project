---
name: value-review
description: Run the owner's value-investing portfolio review end to end - read their Interactive Brokers holdings, value every position from SEC filings, flag what to sell, trim or add, screen the market for new higher-risk value opportunities, read filings, insider trades and price trends, check the flagged names against recent news, build a sized plan, and publish the result to their private "Value review" app on claude.ai. Use when the owner asks to review their portfolio, check their stocks, find new opportunities, or when the scheduled daily review fires.
---

# Value review

The engine is the `valuehunter` package in this repo. It suggests; the owner decides.
**Never place, stage or change orders, alerts or watchlists**, even though the Interactive Brokers
connector offers those tools. Use only its read tools.

**Privacy: this GitHub repository is public.** Holdings, prices, reviews and the research ledger
live only in `portfolio/`, `out/`, `state/` and `.cache/` (all gitignored) and in the private app.
Never commit them, and never paste the owner's positions into an issue, PR, commit message or
code comment.

The app is the artifact titled "Value review" (find it with `list_artifacts`, query
"Value review"). Besides the page it holds `data/review.json` (the latest review) and
`data/state/history.json` + `data/state/research.json` (the memory between days).

## 1. Restore the memory (fresh session)

If `state/` is empty, copy the two state files out of the app with `read_file` (slug of the app,
paths `data/state/history.json` and `data/state/research.json`) and write them to
`state/history.json` and `state/research.json`. Without them the day starts from zero: no
"since the last review" list, no track record, and every idea gets researched again.

## 2. Holdings, from Interactive Brokers (read only)

`get_account_positions` (and `get_account_summary` for cash). Write `portfolio/holdings.csv`:

```
ticker,shares,cost,price,account
ACME,100,41.20,47.85,IBKR
CASH,1500,,,IBKR
```

Use the position's market price. Cash goes in as a `CASH` row (the amount in `shares`).

If the Interactive Brokers tools are not loaded (scheduled runs can start without connectors),
take the positions from the last review instead: `read_file` the app's `data/review.json`, save
it as `out/last-review.json`, then `python -m valuehunter.sync last-holdings out/last-review.json`.
That keeps the share counts, cost and cash and leaves the price blank, so Tiingo prices them
fresh. Say in the summary that trades since the last review with the broker are not reflected.
Last resorts: the app's `holdings` collection (`db_list`, `as_file: true`, then
`python -m valuehunter.sync holdings <file>`), or a CSV the owner uploaded.

If the artifact tools are missing too, run the review anyway without memory, skip publishing,
and say plainly in the summary that the app was not updated.

## 3. Run

```
python -m valuehunter daily --state state          # holdings + screen + signals + plan, ~2 min
python -m valuehunter value TICKER --price 12.30    # one stock, quick look
```

Add `--profile moderate` only if the owner asks for less risk. Results: `out/review.json`, and the
summary printed at the end, which ends with the **research queue**: names that are new, changed
verdict, moved more than 7%, have a fresh red-flag filing, or whose last news check is over a week
old. Prices: Tiingo is a network secret on api.tiingo.com (free plan, about 50 requests an hour; the
price history is cached per day in `.cache/tiingo`). SEC: 8 requests a second, cached.

## 4. Research the queue

The model only sees filings and prices. For every name in the queue, search the web for the last
90 days: earnings and guidance, lawsuits, fraud allegations, dilution or debt raises, takeover
offers, management exits, spin-offs, lost customers, regulation. The Interactive Brokers
`get_earnings_insight` read tool helps for recent quarters. Read the item's `signals` in
`out/review.json` first: the 8-K items, insider trades and accounting flags tell you what to look
for. Write what changes the picture, one short sentence each with the date, to `out/notes.json`:

```json
{"TICKER": {"verdict": "ok | caution | set_aside", "notes": ["2026-11-12: ..."]}}
```

- `set_aside`: the trailing figures no longer describe the business (spin-off or split, a lost
  major customer, consolidates a company it barely owns, a pending sale at a fixed price, a
  payment-rule change that resets margins). The idea moves to the app's "Set aside" list with the
  reason. Holdings are never removed.
- `caution`: real but worth knowing first (guidance cut, heavy debt, one-off gains, an
  event-driven outcome). Lowers conviction, so the plan buys less of it.
- `ok`: checked, nothing that changes the picture. Only `ok` and `caution` ideas get money in
  the plan, so unresearched ideas are never bought.

Then `python -m valuehunter.sync research out/review.json out/notes.json --state state`: it
records the check in the ledger (dated; re-checked after 7 days or on any change), re-ranks,
rebuilds the plan and prints what is still in the queue. Repeat until the queue is empty.
Say plainly when news contradicts a verdict (for example a buyout offer above the bull value).
Traps seen so far: Corteva after its seed spin-off, Verra Mobility after losing Avis, Immersion
consolidating Barnes & Noble Education, Vistance (the former CommScope) after special dividends,
Organogenesis after the Medicare payment change.

## 5. Publish

`list_files` on the app, then `publish_files` with slug and base_version (patch mode keeps the
rest), files:

```
data/review.json          <- out/review.json
data/state/history.json   <- state/history.json
data/state/research.json  <- state/research.json
index.html                <- app/index.html   (only if the page changed)
```

Then `python -m valuehunter.sync archive` keeps a dated copy in `out/history/`.

## 6. Tell the owner

Lead with what changed since the last review (the `changes` list), then the plan's moves, most
urgent first, one line each with the reason, then the expected return and bear-case loss before
and after the plan. Then the top three opportunities and anything news changed. End with the app
link. These are prompts to look closer, not orders: say so once, briefly. Pass on the plan's
note (the owner's tax position: dividend withholding, no tax on gains, the estate-tax line) only
where it matters today, and mention making big changes in stages. On a quiet day, say it was quiet in one or two lines.
