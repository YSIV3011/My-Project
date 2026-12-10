# Market Brief, Plain-Language Layer and Evidence-Checked Method Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a twice-daily market brief tied to the owner's stocks, explain every figure and verdict in plain words, and revise the method against published models (trend gate, uncertainty-scaled discount, R&D as investment, proven-methods panel, scorecard vs the Magic Formula).

**Architecture:** Python engine (`valuehunter/`) computes everything checkable (figures, gates, panels, market numbers, data-driven insights) into `out/review.json` and `out/market.json`. The scheduled Claude session reads `market.json`, searches the news, writes `out/brief.json` (validated by `python -m valuehunter.brief check`), and publishes both JSON files to the private app (`app/index.html`), which renders them with explanations and an ask-Claude box.

**Tech Stack:** Python 3.13 stdlib + requests, pytest; single-file HTML/JS app on claude.ai artifacts (`window.claude.use("sample")` for the ask box); Tiingo, FRED CSV (no key), Finnhub (key injected by the network proxy as `X-Finnhub-Token`).

**Spec:** `docs/superpowers/specs/2026-12-10-market-brief-and-understanding-design.md`

## Global Constraints

- The repository is public: no holdings, prices of the owner's positions, owner details, nationality or keys in code, tests, docs or commits. Personal outputs stay in `out/`, `state/`, `portfolio/`, `.cache/`.
- Analysis only: nothing places, stages or changes orders, alerts or watchlists.
- Free data only: Tiingo (about 50 requests an hour: reuse cached histories), FRED `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<SERIES>`, Finnhub free endpoints, web search.
- A missing or failing data source never fails the run: the section is marked unavailable.
- Every new figure shown to the owner carries a plain meaning; every verdict a one-sentence summary and "what would change this call".
- Thresholds (spec, approved): downtrend = last close below the 200-day average AND below the close 63 trading days ago; turned = last close above the 50-day average. Required discount by uncertainty band: low 0.20, medium 0.30, high 0.40, very high 0.50. Sector cap 0.40 of the portfolio.

## Review Focus

1. A stock with under 200 days of price history (recent listing): no trend gate, no crash; the panel marks trend "not enough history".
2. Finnhub or FRED unreachable or rate-limited: `market.json` still written with those parts `null` and a `missing` list; the daily review is unaffected.
3. A US market holiday or weekend: the snapshot reports the last session's date; the brief says the market was closed.
4. A holding with no SEC data (ETF, fund): sector "Other", empty panel, no uncertainty gate, no crash.
5. Holdings already above the sector cap (two large holdings in one sector): new buys in that sector are blocked with a note; the cap itself never forces a sale.

---

### Task 1: Broad sectors and the sector cap

**Files:**
- Modify: `valuehunter/sectors.py`, `valuehunter/report.py` (store `sic`, `sector` on each position), `valuehunter/screen.py` (store `sector` on each idea), `valuehunter/plan.py`, `valuehunter/config.py`
- Test: `tests/test_sectors.py` (create), `tests/test_plan.py`

**Interfaces:**
- Produces: `sectors.broad(sic: int | None) -> str` (one of the 11 names below or `"Other"`); `Profile.max_sector: float = 0.40`; plan moves skip ideas whose sector would exceed the cap, recorded in `plan["held_back"]: list[{"ticker", "reason"}]`.

- [ ] **Step 1: Write failing tests**

```python
@pytest.mark.parametrize("sic,name", [(6324, "Health Care"), (5961, "Consumer Discretionary"),
    (7372, "Information Technology"), (2834, "Health Care"), (1311, "Energy"), (4512, "Industrials"),
    (8200, "Consumer Discretionary"), (6798, "Real Estate"), (6022, "Financials"), (4911, "Utilities"),
    (2080, "Consumer Staples"), (3674, "Information Technology"), (4813, "Communication Services"),
    (None, "Other")])
def test_broad_sector(sic, name): assert broad(sic) == name

def test_sector_cap_blocks_buys_but_never_forces_sales():
    # two HOLD positions in "Information Technology" at 0.45 combined, one IT idea and one Energy idea, both researched ok
    plan = make_plan(pf, opps, P)
    assert "IT1" not in {m["ticker"] for m in plan["moves"] if m["move"] == "buy"}
    assert any(h["ticker"] == "IT1" and "sector" in h["reason"] for h in plan["held_back"])
    assert "EN1" in {m["ticker"] for m in plan["moves"] if m["move"] == "buy"}
    assert not [m for m in plan["moves"] if m["move"] in ("sell", "trim")]
```

- [ ] **Step 2: Run** `python -m pytest tests/test_sectors.py tests/test_plan.py -q` — expect failures (no `broad`, no `held_back`).
- [ ] **Step 3: Implement.** `broad()` is a first-match list of inclusive SIC ranges, overrides first:
  6324→Health Care; 6798→Real Estate; 2830–2836, 3841–3851, 5047, 5122, 8000–8099→Health Care; 1300–1399, 2910–2999, 4610–4619→Energy; 2840–2844, 2000–2199, 5140–5149, 5400–5499, 5912→Consumer Staples; 3570–3579, 3600–3629, 3640–3699, 3820–3829, 7370–7379→Information Technology; 4800–4899, 2710–2799, 7810–7819→Communication Services; 4900–4999→Utilities; 6500–6599→Real Estate; 6000–6499, 6700–6799→Financials; 1000–1299, 1400–1499, 2600–2699, 2800–2899, 3200–3399→Materials; 2300–2399, 2500–2599, 3000–3199, 3630–3639, 3710–3716, 3750–3799, 3940–3949, 5000–5999, 7000–7099, 7900–7999, 8200–8299→Consumer Discretionary; 1500–1799, 3400–3569, 3580–3599, 3700–3709, 3717–3749, 3760–3769, 3800–3819, 3830–3840, 4000–4799, 7300–7369, 7380–7399, 8700–8799→Industrials; else Other. In `make_plan`, track weight per sector over `after`; before adding a buy, if sector weight + take > `p.max_sector`, reduce `take` to the room left, and if that is below `p.min_position`, skip with a `held_back` entry ("its sector, X, would pass 40% of the portfolio"). Apply the same to ADD top-ups.
- [ ] **Step 4: Run** the tests — PASS; full suite `python -m pytest -q` — PASS.
- [ ] **Step 5: Commit** `git commit -m "Sector cap: broad sectors from SIC, at most 40% of the portfolio in one sector"`

### Task 2: Trend gate (wait for the turn)

**Files:**
- Modify: `valuehunter/signals.py` (`trend`), `valuehunter/plan.py`
- Test: `tests/test_signals.py`, `tests/test_plan.py`

**Interfaces:**
- Consumes: `item["signals"]["trend"]`.
- Produces: `trend()` adds `ma50`, `ma200` (None under 50/200 closes), `downtrend: bool | None` (None without `ma200`), `turned: bool | None`; `plan.trend_hold(item) -> str | None` (the reason, or None); plan output `plan["watch"]: list[{"ticker", "reason"}]`.

- [ ] **Step 1: Write failing tests**

```python
def test_trend_flags_downtrend_and_turn():
    falling = [(f"d{i}", 100 - i * 0.2) for i in range(260)]
    t = trend(falling); assert t["downtrend"] is True and t["turned"] is False
    rebound = falling[:-20] + [(f"r{i}", 60 + i * 1.5) for i in range(20)]
    assert trend(rebound)["turned"] is True

def test_short_history_has_no_gate():
    t = trend([(f"d{i}", 10.0 + i * 0.01) for i in range(120)])
    assert t["ma200"] is None and t["downtrend"] is None

def test_plan_puts_falling_ideas_on_the_watch_list():
    # idea researched ok, signals.trend = {"downtrend": True, "turned": False}
    plan = make_plan(pf, [falling_idea], P)
    assert not [m for m in plan["moves"] if m["move"] == "buy"]
    assert plan["watch"][0]["ticker"] == "FALL" and "200-day" in plan["watch"][0]["reason"]
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** `trend_hold` returns "Still falling: below its 200-day average (${ma200}) and lower than 3 months ago. Waiting for it to climb back above its 50-day average (${ma50})." when `downtrend and not turned`. `make_plan` sends such ideas to `watch` instead of `ideas`, and blocks ADD top-ups on holdings with the same reason (recorded in `watch`).
- [ ] **Step 4: Run** tests — PASS.
- [ ] **Step 5: Commit** `git commit -m "Trend gate: cheap stocks still falling wait on a watch list"`

### Task 3: Regular dividends only

**Files:** Modify `valuehunter/valuation.py`; Test `tests/test_valuation.py`

**Interfaces:** Produces `regular_dividends(f: Fundamentals) -> tuple[float | None, bool]` (amount, was_special); `Valuation.special_dividend: bool`; `_after_withholding` uses it.

- [ ] **Step 1: Failing test** — fixture with annual dividends 10, 10, 10 and TTM 60: `regular_dividends(f) == (10.0, True)`; the yield used by `_after_withholding` is 10 / market cap; a note mentions "one-off".
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Typical = median of up to 3 fiscal years before the latest; if TTM > 2 × typical and typical > 0, use typical and flag special; otherwise TTM.
- [ ] **Step 4: Run** — PASS. **Step 5: Commit** `git commit -m "Ignore one-off special dividends in the dividend yield"`

### Task 4: Margin of safety scaled to uncertainty

**Files:** Create `valuehunter/uncertainty.py`; modify `valuehunter/enrich.py`, `valuehunter/plan.py`, `valuehunter/config.py` (`screen_min_mos` 0.20 in the aggressive profile; `uncertainty_discounts = {"low": .20, "medium": .30, "high": .40, "very high": .50}`); Test `tests/test_uncertainty.py`, `tests/test_plan.py`

**Interfaces:**
- Produces: `uncertainty(valuation: dict, trend: dict | None, market_cap: float | None, p: Profile) -> dict` = `{"band": str, "required": float, "why": list[str]}`; `item["uncertainty"]` set in `enrich`; plan holds back ideas and ADDs whose `mos` < `required` (`held_back` reason "needs a 40% discount for its uncertainty, has 32%").

- [ ] **Step 1: Failing tests** — points: spread=(bull−bear)/base ≥ 0.5 (+1), ≥ 1.0 (+1 more), volatility ≥ 0.40 (+1), ≥ 0.60 (+1 more), market cap < $300M (+1); 0→low, 1→medium, 2→high, ≥3→very high. Cases: spread 0.3, vol 0.25, cap $5B → low/0.20; spread 1.2, vol 0.65, cap $200M → very high/0.50; missing trend → volatility points skipped, `why` says "no price history". Plan test: idea with mos 0.32 and band high → held back.
- [ ] **Step 2–4:** run FAIL, implement, run PASS (full suite).
- [ ] **Step 5: Commit** `git commit -m "Required discount grows with uncertainty (20/30/40/50%)"`

### Task 5: R&D counted as investment

**Files:** Modify `valuehunter/facts.py` (concept `"rd": (DURATION, ["ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"])`), `valuehunter/metrics.py`, `valuehunter/valuation.py`; Test `tests/test_metrics.py`, `tests/test_valuation.py`

**Interfaces:** Produces `metrics.rd_capital(f, life: int = 5) -> dict | None` = `{"asset", "amortization", "latest", "share_of_revenue"}` (None when fewer than 2 years of R&D or R&D < 3% of revenue); `Valuation.rd_adjusted: bool`.

- [ ] **Step 1: Failing tests** — R&D 100 a year for 5 years: asset = 100·(1 + .8 + .6 + .4 + .2) = 300, amortization = 100; growing R&D 60,70,80,90,100: amortization = (60+70+80+90)/5 = 60 when only 4 prior years exist (missing years count 0). Valuation test: a company spending 20% of revenue on rising R&D gets `rd_adjusted` True, a base value ≥ the unadjusted one, and a note "Research spending treated as investment".
- [ ] **Step 2–4:** In `_value`, when `rd_capital` is not None: add `(latest − amortization) / revenue` to every margin used (earnings power and value-driver), and use invested capital + asset wherever return on capital feeds RONIC. Run PASS. Record the before/after base values of the owner's three largest holdings in the commit body only as "changed by about X%" without tickers or prices.
- [ ] **Step 5: Commit** `git commit -m "Treat research spending as investment (capitalised over 5 years)"`

### Task 6: Proven-methods panel

**Files:** Create `valuehunter/methods.py`; modify `valuehunter/enrich.py`; Test `tests/test_methods.py`

**Interfaces:**
- Consumes: item fields `metrics.ev_ebit`, `roic`/`metrics.roic`, `fscore`, `signals.trend`, `signals.accounts`, `uncertainty`, `mos`/`valuation.margin_of_safety`, `metrics.net_debt_ebitda`, `altman_z`.
- Produces: `magic_ranks(items: list[dict]) -> dict[str, float]` (percentile 0–1, 1 = best, from the average of the earnings-yield rank and the ROIC rank); `panel(item: dict, magic_pct: float | None) -> dict` = `{"agree": int, "of": int, "checks": [{"name", "source", "verdict": "agree"|"neutral"|"disagree", "why"}]}`; `item["methods"]`.

- [ ] **Step 1: Failing tests** — one test per check, plus a summary test:
  - Magic Formula (Greenblatt 2005): agree if top third, disagree if bottom third.
  - Piotroski (2000): agree if F ≥ 7, disagree if ≤ 3.
  - Quantitative Value (Gray & Carlisle 2012): agree if EV/EBIT ≤ 10 and F ≥ 5 and Beneish < −1.78 and accruals ≤ 0.10; disagree if Beneish ≥ −1.78.
  - Trend (Asness, Moskowitz & Pedersen 2013): agree if momentum_12_1 > 0 and not in a downtrend; disagree if downtrend and not turned; neutral without history.
  - Morningstar-style discount: agree if mos ≥ required; disagree if price above base.
  - Quality and safety (Frazzini, Kabiller & Pedersen 2018): agree if ROIC ≥ 0.15 and net debt/EBITDA ≤ 2 and beta ≤ 1.0; disagree if ROIC < 0.08 or Altman Z < 1.81 (non-financials).
  Missing inputs give neutral with "not enough data"; `of` counts only checks with data.
- [ ] **Step 2–4:** run FAIL, implement, call in `enrich` after uncertainty for all items, run PASS.
- [ ] **Step 5: Commit** `git commit -m "Proven-methods panel: which published methods agree on each stock"`

### Task 7: Method scorecard and method log

**Files:** Modify `valuehunter/daily.py`; create `valuehunter/method_log.py`; Test `tests/test_daily.py`

**Interfaces:**
- Produces: `daily.track_books(history, review, today) -> None` keeps `history["books"]["ours"]` (top 5 ideas by `rank_score` that passed the gates) and `history["books"]["magic"]` (top 5 by Magic Formula percentile), each `{ticker: {first_date, first_price, first_spy, last_date, last_price, last_spy, status}}`; `scorecard()` adds `"books": {"ours": summary, "magic": summary}` with `{"picks", "avg_return", "avg_spy"}`; `method_log.METHOD_LOG: list[{"date","change","why","source"}]` copied to `review["method_log"]` in `finalize`.

- [ ] **Step 1: Failing tests** — two days of fake reviews: picks recorded on day 1 with first prices, updated on day 2; a pick leaving the top 5 becomes `status: "dropped"` with frozen last price; summary averages match hand calculation. `METHOD_LOG` entries have all four keys and dates in ISO form; it includes one entry per Task 1–6 change and the earlier tax change.
- [ ] **Step 2–4:** run FAIL, implement, run PASS.
- [ ] **Step 5: Commit** `git commit -m "Scorecard vs the Magic Formula, and a dated log of method changes"`

### Task 8: Plain-language summary and "what would change this call"

**Files:** Create `valuehunter/explain.py`; modify `valuehunter/enrich.py` (after panel) and `valuehunter/daily.py` `finalize` (after plan, so watch/held-back are known); Test `tests/test_explain.py`

**Interfaces:** Produces `one_line(item: dict, kind: str) -> str` and `would_change(item: dict, kind: str) -> list[str]` (kind "position" | "idea"); stored as `item["one_line"]`, `item["would_change"]`.

- [ ] **Step 1: Failing tests** — SELL (peaked): one line starts "Sell:" and names the bull value; would_change includes "price falls below $<bull>" and "results show growth above <assumed>%". TRIM compounder: mentions the expected yearly return and the 20% cap where relevant. Idea bought: "Buy candidate:" with the discount and how many methods agree; would_change includes "price rises above $<base>", "the news check turns negative", "it falls into a downtrend". Watch-listed idea: "Watch:" and the 50-day level. No sentence exceeds 30 words.
- [ ] **Step 2–4:** run FAIL, implement, run PASS.
- [ ] **Step 5: Commit** `git commit -m "Every verdict gets one plain sentence and what would change it"`

### Task 9: Market data clients and the earnings flag

**Files:** Create `valuehunter/marketdata.py`; modify `valuehunter/enrich.py`; Test `tests/test_marketdata.py` (injected `get`, no network)

**Interfaces:**
- Produces: `Finnhub(get=None)` with `quote(sym) -> dict | None` (`{"price","prev","change_pct"}`), `earnings(start: date, end: date) -> dict[str, dict]` (`{ticker: {"date","hour"}}`), `company_news(ticker, start, end, limit=5) -> list[dict]`, `market_news(limit=20) -> list[dict]` (`{"headline","source","url","datetime","summary"}`); `fred(series: str, get=None) -> list[tuple[str, float]]` (skips "." values). Every method returns None/empty on any HTTP or parse error. `enrich` sets `item["earnings"] = {"date", "days"}` when within 14 days, and adds an evidence_against line "Reports results in N days: the price can jump either way".
- [ ] **Step 1: Failing tests** with canned JSON/CSV: parsing, "." values skipped, a 429 returns None, an earnings entry 3 days out yields `days == 3` and the evidence line.
- [ ] **Step 2–4:** run FAIL, implement (header `X-Finnhub-Token: proxy-injected`; the proxy replaces it), run PASS.
- [ ] **Step 5: Commit** `git commit -m "Finnhub and FRED clients; flag results due within two weeks"`

### Task 10: Market snapshot, computed insights and the brief contract

**Files:** Create `valuehunter/market.py`, `valuehunter/brief.py`; modify `valuehunter/__main__.py` (subcommand `market`); Test `tests/test_market.py`, `tests/test_brief.py`

**Interfaces:**
- Consumes: Task 9 clients; `out/review.json` (positions, opportunities, trend betas).
- Produces:
  - `market.snapshot(review: dict, fh: Finnhub, fred_get, today: date) -> dict` = `{"date", "session_date", "indices": {SPY,QQQ,IWM,DIA,RSP: change_pct}, "sectors": {XLK..XLC: change_pct}, "rates": {"2y","10y","curve","10y_change"}, "vix", "oil", "dollar", "stocks": [{"ticker","held","change_pct","market_part","own_part"}], "calendar": {"earnings": [...], "fomc": [...]}, "insights": [...], "missing": [...]}`. `market_part = beta × SPY change` (beta 1.0 when unknown, said so).
  - `market.insights(snap: dict, review: dict, today: date) -> list[{"text","why","tickers"}]`: breadth (RSP − SPY ≤ −0.5 pt: "a few giants carried the index"), small vs large (IWM − SPY beyond ±1 pt), curve inversion or a 10y move ≥ 0.10 pt, dollar move ≥ 0.7%, implied growth > 2 × the company's 5-year revenue growth, insider cluster buys, accruals > 0.10, dilution > 5%, December tax-loss pressure (December, 12-month return ≤ −20%, market cap < $2B: "selling for tax losses often weighs on such stocks until late December; January has historically been kinder"), results within 14 days.
  - `FOMC` dates constant for the next 12 months, copied from federalreserve.gov at implementation time.
  - `brief.check(doc: dict) -> list[str]` (problems; empty = valid) for `out/brief.json`: `{"date","edition": "morning"|"preopen","headline","summary": [str], "drivers": [{"title","what","why_it_matters","source": {"name","url"}}], "your_stocks": [{"ticker","what_happened","changes_call": bool,"note"}], "insights": [{"text","why","tickers"}], "watch": [{"when","what","why"}]}`; every driver needs an https source; every held ticker in `market.json` must appear in `your_stocks`. CLI: `python -m valuehunter.brief check out/brief.json out/market.json`.
  - CLI: `python -m valuehunter market --review out/review.json --out out/market.json`.
- [ ] **Step 1: Failing tests** with canned clients: snapshot attribution (beta 1.5, SPY −2%, stock −4% → market −3%, own −1%); each insight trigger fires and stays quiet below threshold; all clients failing → snapshot written, `missing` lists them; Saturday date → `session_date` is Friday; `brief.check` catches a missing source, a missing held ticker and a bad edition.
- [ ] **Step 2–4:** run FAIL, implement, run PASS; live smoke run `python -m valuehunter market` prints index and sector moves.
- [ ] **Step 5: Commit** `git commit -m "Market snapshot with attribution and data-driven insights; brief contract"`

### Task 11: The app — explanations, market brief, ask box, panels

**Files:** Modify `app/index.html`. Verify with a Playwright script in the scratchpad.

**Interfaces:** Consumes `data/review.json` (new fields above) and `data/brief.json` + `data/market.json` (absent → the section says "The first brief arrives with the next scheduled run").

- [ ] **Step 1: Explanations.** A JS `EXPLAIN` table for every figure the dialog shows: `{meaning, good: (v)=>"good"|"ok"|"bad"|null, implication}`; each `kv` row gets a colour dot and a one-line meaning under it; a "What do these words mean?" glossary (about 25 terms: margin of safety, bear/base/bull, F-score, Altman Z, return on capital, return on new investment, EV/EBIT, owner earnings, beta, momentum, 200-day average, drawdown, volatility, yield curve, basis point, breadth, equal-weight, Fed funds rate, CPI, dividend withholding, accruals, dilution, Beneish, Magic Formula, uncertainty band).
- [ ] **Step 2: Verdict header.** Each card and dialog opens with `one_line`, then "What would change this call" (`would_change`), then the proven-methods panel ("4 of 6 agree", each check with its source and reason).
- [ ] **Step 3: Market today** section at the top: edition and time, headline, summary, key numbers (indices, sectors as a sorted bar list, rates, VIX, oil, dollar) each with a meaning line, drivers with source links, "Your stocks" (move split into market vs own, whether the call changes), "What most people miss", "What to watch".
- [ ] **Step 4: Ask box** on the brief and in every stock dialog (replacing the second-opinion button): a text field and Ask button; prompt = the question + the brief (or the stock's figures, verdict, panel and research) + holdings summary + an instruction to answer in plain words for a non-expert, saying what it means for a decision; errors handled as the current `ask()` does.
- [ ] **Step 5: Plan, watch list, scorecard, method log.** Plan shows `watch` and `held_back` with reasons; Track record shows "Our picks vs the Magic Formula vs the S&P 500"; a "How the method has changed" list from `method_log`.
- [ ] **Step 6: Verify** with Playwright at 1280 and 390 wide: no console errors, no horizontal overflow, dialog for a watch-listed idea and a holding render all sections; screenshots read before publishing.
- [ ] **Step 7: Commit** `git commit -m "App: plain-language explanations, market brief, ask box, methods panel"`

### Task 12: Workflows, schedules, docs and a live run

**Files:** Modify `.claude/skills/value-review/SKILL.md` (two modes), `README.md`; scheduled tasks via `create_trigger`/`delete_trigger`.

- [ ] **Step 1: Skill.** Morning mode = current daily review, then `python -m valuehunter market`, then write `out/brief.json` (edition "morning") from `market.json` + Finnhub news + web search (each driver with a source; "your stocks" for every holding; insights from `market.json` plus second-order effects from the news, each with why it matters), `python -m valuehunter.brief check`, publish `data/review.json`, `data/market.json`, `data/brief.json`, state files. Pre-open mode = restore state, `market`, brief (edition "preopen": overnight news, today's events, holdings news), check, publish `data/market.json` and `data/brief.json` only.
- [ ] **Step 2: Schedules.** Delete the old evening task; create morning `CRON_TZ=Asia/Riyadh 7 5 * * 2-6` and pre-open `CRON_TZ=Asia/Riyadh 37 16 * * 1-5`, fresh session each, push notifications, standalone prompts (repository, branch, skill mode, hard rules).
- [ ] **Step 3: README** method section: the published models and how each shaped a rule.
- [ ] **Step 4: Live run:** full morning mode end to end on real data; check the brief renders; publish; `git status` shows no personal files staged; push.
- [ ] **Step 5: Commit** `git commit -m "Morning and pre-open workflows; method notes"` and push.
