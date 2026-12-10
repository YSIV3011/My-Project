"""The day in the market, measured: index and sector moves, rates, oil, the dollar, each stock's move split
into the part the whole market explains and the part that is its own, the calendar ahead, and insights
computed from the data (not opinions). The written brief is built on top of this snapshot."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .marketdata import EARNINGS_WINDOW, fred

INDICES = {"SPY": "S&P 500", "QQQ": "Nasdaq 100", "IWM": "Russell 2000 (small companies)",
           "DIA": "Dow Jones", "RSP": "S&P 500 equal-weight (the average stock)"}
SECTORS = {"XLK": "Technology", "XLF": "Financials", "XLV": "Health care", "XLE": "Energy",
           "XLI": "Industrials", "XLY": "Consumer discretionary", "XLP": "Consumer staples",
           "XLU": "Utilities", "XLB": "Materials", "XLRE": "Real estate", "XLC": "Communication services"}
SERIES = {"DGS2": "2-year Treasury yield", "DGS10": "10-year Treasury yield", "VIXCLS": "VIX (expected volatility)",
          "DCOILWTICO": "WTI oil price", "DTWEXBGS": "Broad US dollar index"}

# Policy decision days (the second day of each meeting). From the Federal Reserve's revised 2027
# schedule announced 12 November 2026; each date is tentative until confirmed at the meeting before it.
FOMC = [
    {"date": "2027-01-27", "what": "Fed rate decision"},
    {"date": "2027-03-17", "what": "Fed rate decision, with new economic projections"},
    {"date": "2027-04-28", "what": "Fed rate decision"},
    {"date": "2027-06-09", "what": "Fed rate decision, with new economic projections"},
    {"date": "2027-07-28", "what": "Fed rate decision"},
    {"date": "2027-09-15", "what": "Fed rate decision, with new economic projections"},
    {"date": "2027-10-27", "what": "Fed strategy meeting (no rate decision)"},
    {"date": "2027-11-17", "what": "Fed rate decision, with new economic projections"},
    {"date": "2028-01-26", "what": "Fed rate decision"},
]

US_CLOSE_UTC_HOUR = 21          # 4pm New York is 21:00 UTC in winter (20:00 in summer)


def session_date(today: date, now: datetime | None = None) -> date:
    """The last completed US trading day. Both scheduled briefs run before the New York open, so that is
    the weekday before today, unless `now` (UTC) is after the close on a weekday. Holidays are not known."""
    if now is not None and now.hour >= US_CLOSE_UTC_HOUR and now.date().weekday() < 5:
        return now.date()
    d = today - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _items(review: dict) -> list[tuple[dict, bool]]:
    held = [(x, True) for x in (review.get("portfolio") or {}).get("positions") or []]
    return held + [(x, False) for x in (review.get("opportunities") or [])[:10]]


def _trend(item: dict) -> dict:
    return ((item.get("signals") or {}).get("trend")) or {}


def snapshot(review: dict, fh, fred_get, today: date, now: datetime | None = None) -> dict:
    missing: list[str] = []

    last_trade: dict[str, int] = {}

    def moves(symbols) -> dict[str, float]:
        out = {}
        for s in symbols:
            q = fh.quote(s) if fh else None
            if q:
                out[s] = q["change_pct"]
                if q.get("time"):
                    last_trade[s] = q["time"]
        return out

    indices, sectors = moves(INDICES), moves(SECTORS)
    if not indices and not sectors:
        missing.append("Finnhub quotes")
    series = {}
    for sid in SERIES:
        rows = fred(sid, get=fred_get)
        if rows:
            series[sid] = rows
        else:
            missing.append(f"FRED {sid} ({SERIES[sid]})")

    def last(sid, back=1):
        rows = series.get(sid) or []
        return rows[-back][1] if len(rows) >= back else None

    two, ten, ten_prev = last("DGS2"), last("DGS10"), last("DGS10", 2)
    rates = {"2y": two, "10y": ten, "as_of": (series.get("DGS10") or [[None]])[-1][0],
             "curve": round(ten - two, 3) if None not in (ten, two) else None,
             "10y_change": round(ten - ten_prev, 3) if None not in (ten, ten_prev) else None}

    def level(sid):
        now_, prev = last(sid), last(sid, 2)
        return {"value": now_, "as_of": (series.get(sid) or [[None]])[-1][0],
                "change_pct": round(now_ / prev - 1, 5) if now_ is not None and prev else None}

    spy = indices.get("SPY")
    stocks = []
    for item, held in _items(review):
        q = fh.quote(item["ticker"]) if fh and indices else None
        if not q:
            continue
        beta = _trend(item).get("beta")
        mkt = None if spy is None else (beta if beta is not None else 1.0) * spy
        stocks.append({"ticker": item["ticker"], "held": held, "change_pct": q["change_pct"],
                       "beta": beta, "beta_known": beta is not None,
                       "market_part": None if mkt is None else round(mkt, 5),
                       "own_part": None if mkt is None else round(q["change_pct"] - mkt, 5)})

    tickers = {item["ticker"]: held for item, held in _items(review)}
    cal = fh.earnings(today, today + timedelta(days=EARNINGS_WINDOW)) if fh else {}
    if fh and not cal:
        missing.append("Finnhub earnings calendar")
    earnings = sorted(({"ticker": t, "date": e["date"], "hour": e.get("hour", ""), "held": tickers[t]}
                       for t, e in (cal or {}).items() if t in tickers), key=lambda x: x["date"])
    fomc = [f for f in FOMC if f["date"] >= today.isoformat()][:2]

    session = session_date(today, now)
    if last_trade.get("SPY"):                         # the feed knows holidays; the calendar guess doesn't
        session = (datetime(1970, 1, 1) + timedelta(seconds=last_trade["SPY"] - 5 * 3600)).date()
    snap = {"date": today.isoformat(), "session_date": session.isoformat(),
            "indices": indices, "sectors": sectors, "names": {**INDICES, **SECTORS},
            "rates": rates, "vix": level("VIXCLS"), "oil": level("DCOILWTICO"), "dollar": level("DTWEXBGS"),
            "stocks": stocks, "calendar": {"earnings": earnings, "fomc": fomc}, "missing": missing}
    if fh and hasattr(fh, "market_news"):
        snap["news"] = fh.market_news(20)
        snap["company_news"] = {it["ticker"]: fh.company_news(it["ticker"], today - timedelta(days=3), today)
                                for it, held in _items(review) if held}
        if not snap["news"]:
            missing.append("Finnhub market news")
    snap["insights"] = insights(snap, review, today)
    return snap


def _pt(x: float) -> str:
    return f"{x * 100:+.1f}%"


def _insight(text: str, why: str, tickers: list[str] | None = None) -> dict:
    return {"text": text, "why": why, "tickers": tickers or []}


def insights(snap: dict, review: dict, today: date) -> list[dict]:
    out: list[dict] = []
    ix, rates, dollar = snap.get("indices") or {}, snap.get("rates") or {}, snap.get("dollar") or {}
    spy, rsp, iwm = ix.get("SPY"), ix.get("RSP"), ix.get("IWM")

    if None not in (spy, rsp) and rsp - spy <= -0.005:
        out.append(_insight(
            f"A few giants carried the index: the average stock did {_pt(rsp)} against {_pt(spy)} for the S&P 500.",
            "The S&P 500 is weighted by size, so a handful of huge companies can move it while most stocks, "
            "including small value stocks, lag. The headline number overstates how most stocks did."))
    if None not in (spy, iwm) and abs(iwm - spy) > 0.01:
        word = "beat" if iwm > spy else "lagged"
        out.append(_insight(
            f"Small companies {word} big ones: Russell 2000 {_pt(iwm)} against {_pt(spy)} for the S&P 500.",
            "Most value ideas here are small companies, which move with this group more than with the S&P 500. "
            "Small companies are more sensitive to borrowing costs and the economy."))
    ch, ten = rates.get("10y_change"), rates.get("10y")
    if ch is not None and abs(ch) >= 0.10:
        word = "rose" if ch > 0 else "fell"
        out.append(_insight(
            f"The 10-year Treasury yield {word} {abs(ch):.2f} points to {ten:.2f}%.",
            "Higher yields make profits far in the future worth less today, which hits expensive, fast-growing "
            "stocks hardest, and safe bonds compete with stocks for money. Falling yields do the opposite."))
    if rates.get("curve") is not None and rates["curve"] < 0:
        out.append(_insight(
            f"Short-term rates are above long-term rates: the 2-year yields {abs(rates['curve']):.2f} points more "
            "than the 10-year.",
            "An inverted curve has come before most US recessions, though often a year or more ahead, and not every "
            "inversion was followed by one."))
    if dollar.get("change_pct") is not None and abs(dollar["change_pct"]) >= 0.007:
        word = "rose" if dollar["change_pct"] > 0 else "fell"
        out.append(_insight(
            f"The dollar {word} {abs(dollar['change_pct']):.1%} against other major currencies.",
            "A stronger dollar shrinks what US companies earn abroad once converted back, and squeezes exporters; "
            "a weaker dollar helps them. Your holdings are priced in dollars, so this works through their profits."))

    items = [it for it, _ in _items(review)]
    grow = [it for it in items if ((it.get("valuation") or {}).get("implied_growth") or 0) > 0.05
            and ((it.get("valuation") or {}).get("growth") or 0) > 0
            and it["valuation"]["implied_growth"] > 2 * it["valuation"]["growth"]]
    if grow:
        parts = ", ".join(f"{it['ticker']} needs {it['valuation']['implied_growth']:.0%} a year, grew "
                          f"{it['valuation']['growth']:.0%}" for it in grow[:4])
        out.append(_insight(
            f"Prices that need more than twice the growth these companies delivered: {parts}.",
            "When a price needs much faster growth than a company has ever shown, any slowdown hurts the shares "
            "badly. It is the opposite of a margin of safety.", [it["ticker"] for it in grow]))
    ins = [it for it in items if ((it.get("signals") or {}).get("insiders") or {}).get("cluster_buy")]
    if ins:
        out.append(_insight(
            f"Several insiders bought with their own money: {', '.join(it['ticker'] for it in ins)}.",
            "Insiders sell for many reasons but buy for one. Purchases by several insiders at once have "
            "historically been followed by better-than-average returns (Lakonishok & Lee, 2001).",
            [it["ticker"] for it in ins]))

    def acct(it, k):
        return ((it.get("signals") or {}).get("accounts") or {}).get(k)

    acc = [it for it in items if (acct(it, "accruals") or 0) > 0.10]
    if acc:
        out.append(_insight(
            f"Profits running well ahead of cash: {', '.join(it['ticker'] for it in acc)}.",
            "Profits that do not turn into cash tend to shrink later; companies with high accruals have "
            "historically done worse (Sloan, 1996).", [it["ticker"] for it in acc]))
    dil = [it for it in items if (acct(it, "dilution") or 0) > 0.05]
    if dil:
        out.append(_insight(
            f"Share count up more than 5% in a year: {', '.join(it['ticker'] for it in dil)}.",
            "Every new share shrinks your slice of the company. Value per share only holds up if the money "
            "raised earns a high return.", [it["ticker"] for it in dil]))
    if today.month == 12:
        def mcap(it):
            return it.get("market_cap") or (it.get("metrics") or {}).get("market_cap")
        tax = [it for it in items if (_trend(it).get("ret_12m") or 0) <= -0.20 and (mcap(it) or 0) and mcap(it) < 2e9]
        if tax:
            out.append(_insight(
                f"Down 20% or more this year and small: {', '.join(it['ticker'] for it in tax)}. "
                "December tax-loss selling may be weighing on them.",
                "US investors sell losing stocks in December to cut their tax bills. That selling often weighs on "
                "such stocks until late December; January has historically been kinder.",
                [it["ticker"] for it in tax]))
    due = [it for it in items if it.get("earnings")]
    if due:
        out.append(_insight(
            "Results due within two weeks: " + ", ".join(f"{it['ticker']} in {it['earnings']['days']} days"
                                                        for it in due) + ".",
            "Prices can jump either way on results day. A new purchase can wait for the report; a holding "
            "is worth re-checking after it.", [it["ticker"] for it in due]))
    return out
