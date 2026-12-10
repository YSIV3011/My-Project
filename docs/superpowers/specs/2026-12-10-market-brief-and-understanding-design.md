# Market brief, plain-language explanations and an evidence-checked method

## Intent

The owner is not a finance professional. Data they can't interpret is useless to them: every
number the app shows must say what it means, whether it is good or bad, and what it implies for
the decision in front of them. They also want to understand the market they invest in: why the
S&P 500 moved, which company or Fed news drove it, and what that means for their own stocks.
And they want the method to stand on published, tested evidence rather than on one homemade
model, revised as results come in.

Success: the owner can read a recommendation and say in their own words why it makes sense (or
doesn't), and over months learns how markets react to news.

## Goals

1. **Market brief, twice a day** (owner's choice), read on the phone:
   - *Morning* (ready before the owner's day starts, after the US close): how the S&P 500,
     Nasdaq, small caps and the 11 sectors moved; rates, volatility, oil, the dollar; the two or
     three stories that drove it (company results, Fed, economic data), each with a source link;
     what it means in plain words; **for your stocks**: each holding's move split into "the market
     did this" (beta x S&P move) and "this was about the company", and whether anything changes
     the call; what to watch next (earnings dates of holdings and ideas, Fed meetings, data
     releases).
   - *Pre-open* (shortly before the US market opens): overnight and morning news on the market,
     holdings and ideas, today's scheduled events. Short.
2. **Explain everything in place.** Each figure gets a one-line meaning, a good/neutral/bad
   marker against a stated range, and its implication. Each verdict opens with one sentence a
   non-expert could repeat, plus "what would change this call". Terms link to a short glossary.
3. **Hidden insights** (owner's addition): what people overlook, or know but don't connect. In
   the brief, a short "What most people miss" section; on each stock, the same where it applies.
   Two sources:
   - *From the data* (computed, so they're checked every day): breadth (equal-weight vs
     cap-weight S&P, how many stocks rose), small vs large caps, the yield curve and rate moves,
     the dollar's effect on companies that earn abroad, the growth today's price assumes against
     the company's own history, insider buying clusters, profits running ahead of cash, share
     dilution, seasonality such as December tax-loss selling in this year's losers and the
     January rebound it often sets up, earnings dates inside the next two weeks.
   - *From the news* (Claude, with a source each): second-order effects of the day's stories on
     the owner's stocks, e.g. a supplier's or customer's results, a rule change, a rival's
     pricing.
   Each insight says why it matters for a decision, in one or two sentences, or isn't shown.
4. **Ask-Claude box** on the brief and on every stock: the owner asks in their own words; the
   answer uses that day's brief, the stock's figures and the owner's holdings. Builds on the
   page's existing Claude-call capability.
5. **Method checked against published models** and revised:
   - *Trend gate* (Asness, Moskowitz & Pedersen 2013, "Value and Momentum Everywhere";
     O'Shaughnessy's Trending Value): cheap stocks still in a clear downtrend go on a watch list,
     not into the plan, until the price turns. Owner's choice.
   - *Margin of safety scaled to uncertainty* (Morningstar's fair value + uncertainty rating):
     the discount needed before buying grows with how uncertain the value is (spread of bear to
     bull, volatility, size), instead of one fixed discount.
   - *Intangibles* (Arnott, Harvey, Kalesnik & Linnainmaa 2021): capitalise R&D so research-heavy
     businesses (big tech, pharma) aren't undervalued by treating investment as cost.
   - *Proven-methods panel* per stock: which well-known methods agree (Greenblatt's Magic Formula,
     Piotroski F-score, Gray & Carlisle's Quantitative Value on EBIT/TEV, trend, the
     uncertainty-scaled discount, Buffett-style quality and safety per Frazzini, Kabiller &
     Pedersen 2018). Shown as "4 of 6 agree", one line each.
   - *Method scorecard*: the app's picks vs the Magic Formula's picks vs the S&P 500, from the
     same start date; and a short dated changelog of every rule change and why.
   - Fixes from the review of blind spots: a sector cap in the plan, one-off special dividends no
     longer counted as regular, an "earnings in N days" flag.

## Non-goals

Trading or order placement of any kind; intraday alerts; options; paid data; factor models the
owner couldn't follow.

## Anti-goals (a failure even if it works)

- More numbers without meaning.
- A recommendation that can't be stated in one plain sentence.
- A brief that says what happened but not what it means for the owner's stocks.
- Jargon without an explanation one tap away.

## Constraints

- The GitHub repository is public: no holdings, results, owner details or keys in it. The brief
  and state are published only to the private app.
- Free data only (owner's choice): Tiingo (free plan, ~50 requests an hour) for index, sector and
  stock prices; FRED's public CSV downloads (no key) for rates, volatility, oil, the dollar,
  inflation and jobs; Finnhub (free key, entered by the owner in the secure form) for earnings
  dates, company and market news; web search for the "why" and the Fed, with links.
- Scheduled runs can't carry connectors: the broker connector isn't available there (the
  existing last-holdings fallback applies).
- One private page on claude.ai, used on a phone.

## Approaches considered

1. **Claude writes the brief from fetched figures plus web search** (chosen): Python fetches the
   numbers and calendars into a data file; the scheduled session reads it, searches the news,
   writes the brief and the per-stock implications into `brief.json`, and publishes. Only a
   reader can explain *why*.
2. Templated brief from the numbers only: cheap and deterministic, but can say "tech fell 2%"
   and never why. Fails the intent.
3. A paid news connector: richer, but the owner chose free sources, and scheduled runs can't use
   connectors anyway.

## Decided

- Two scheduled runs at the owner's chosen local times: the morning run does the full daily
  review plus the morning brief; the pre-open run updates only the brief. They replace the
  current single evening run.
- Ask box: yes. Practice questions and lessons: no (owner's choice).
- Hidden insights: yes, in the brief and on each stock (owner's addition at approval).
- Thresholds proposed and approved: downtrend = below the 200-day average and lower than 3
  months ago, turned = back above the 50-day average; required discount 20/30/40/50% by
  uncertainty; at most 40% of the portfolio in one sector.
- Downtrend handling: wait for the turn (watch list).
- Data: free sources as above.

## Left to the builder

How uncertainty is scored into the four bands, the glossary list, page layout within the existing app's style, and the `brief.json` shape.
