"""From verdicts to a plan: how big each position should be, and which sales fund which buys.
Analysis only: the plan is a suggestion for the owner, never an order."""
from __future__ import annotations

from .config import Profile
from .verdict import z_zone


def _g(item: dict, key: str):
    """A field from the item, its valuation or its metrics."""
    for src in (item, item.get("valuation") or {}, item.get("metrics") or {}):
        if src.get(key) is not None:
            return src[key]
    return None


def conviction(item: dict) -> tuple[float, list[str]]:
    """How much of the full size the evidence supports, from 0.3 to 1.1, with the reasons."""
    c, why = 1.0, []
    fs, z = _g(item, "fscore"), _g(item, "altman_z")
    if fs is not None and fs >= 7:
        c += 0.1
        why.append(f"strong F-score ({fs}/9)")
    elif fs is not None and fs <= 3:
        c -= 0.25
        why.append(f"weak F-score ({fs}/9)")
    zone = z_zone(z, _g(item, "altman_model"))
    if zone == "distress":
        c -= 0.2
        why.append(f"distress-zone Altman Z ({z:.1f})")
    elif zone == "grey":
        c -= 0.05
    mos = _g(item, "margin_of_safety") if _g(item, "margin_of_safety") is not None else item.get("mos")
    if mos is not None and mos > 0.6:
        c -= 0.15
        why.append(f"a discount this deep ({mos:.0%}) often means the market knows something the filings don't show yet")
    if item.get("research_verdict") == "caution":
        c -= 0.25
        why.append("caution from the news check")
    sig = item.get("signals") or {}
    flags = len(sig.get("red_flags") or [])
    if flags:
        c -= min(0.15 * flags, 0.3)
        why.append(f"{flags} red flag{'s' if flags > 1 else ''} in filings or accounts")
    if sig.get("insider_cluster_buy"):
        c += 0.1
        why.append("several insiders buying")
    if sig.get("falling_knife"):
        c -= 0.1
        why.append("price still falling hard")
    return max(0.3, min(1.1, round(c, 3))), why


def trend_hold(item: dict) -> str | None:
    """Why a cheap stock waits on the watch list, or None if its trend allows buying."""
    t = ((item.get("signals") or {}).get("trend")) or {}
    if not (t.get("downtrend") and not t.get("turned")):
        return None
    return (f"Still falling: below its 200-day average (${t['ma200']:,.2f}) and down over the past year. "
            f"Waiting for it to climb back above its 200-day average, or for its 12-month trend to turn up.")


def fall_hold(item: dict) -> str | None:
    """Why money waits for a fresh news check after a big fall, or None."""
    fall = item.get("fell_since_check")
    if fall is None:
        return None
    return (f"Down {-fall:.0%} since its last news check: checking news and filings again before adding, "
            "in case the story has broken")


def discount_hold(item: dict) -> str | None:
    """Why a stock isn't cheap enough for how uncertain its value is, or None."""
    u = item.get("uncertainty") or {}
    mos = item.get("mos")
    if mos is None:
        mos = (item.get("valuation") or {}).get("margin_of_safety")
    if not u.get("required") or mos is None or mos >= u["required"]:
        return None
    return (f"Needs a {u['required']:.0%} discount for its {u['band']} uncertainty, has {mos:.0%}: "
            f"waiting for a lower price")


def position_cap(item: dict, p: Profile) -> float:
    """The largest weight for one stock: smaller companies get a lower cap."""
    mcap = _g(item, "market_cap")
    return min(p.max_position, p.small_cap_position) if mcap and mcap < p.small_cap else p.max_position


def stress_downside(item: dict, p: Profile) -> float:
    """How far the stock could realistically fall in a bad year: the worst of the model's bad case,
    1.5x its usual yearly price swing, and 35% for a company under $2B; never more than 80%."""
    model = _g(item, "downside") or 0.0
    vol = ((item.get("signals") or {}).get("trend") or {}).get("volatility")
    mcap = _g(item, "market_cap")
    floor = p.small_cap_floor if mcap and mcap < p.small_cap else 0.0
    return min(p.stress_cap, max(model, p.stress_vol_mult * (vol or 0.0), floor))


def suggested_weight(item: dict, p: Profile) -> float:
    """Full size is the largest weight whose stress loss costs at most position_risk of the portfolio,
    capped at the position cap, then scaled by conviction. Rounded to half a percent."""
    v = item.get("valuation") or {}
    eu, down = v.get("expected_upside"), v.get("downside")
    if v.get("base") is None or eu is None or eu <= 0 or item.get("research_verdict") == "set_aside":
        return 0.0
    cap, stress = position_cap(item, p), stress_downside(item, p)
    full = cap if stress <= 0.02 else min(cap, p.position_risk / stress)
    if down is not None and down > p.max_loss:
        full = min(full, p.small_position)
    return min(cap, round(full * conviction(item)[0] * 200) / 200)


def target_weight(pos: dict, p: Profile) -> float:
    w = pos.get("weight") or 0.0
    act, v = pos.get("action"), pos.get("valuation") or {}
    price, base, down = pos.get("price"), v.get("base"), v.get("downside")
    if act == "SELL":
        return 0.0
    if act == "TRIM":
        if price and base and price > base:
            return min(w, round(position_cap(pos, p) / 2 * 200) / 200)   # a fixed target: no repeated halving
        if down is not None and down > p.max_loss:
            return min(w, p.small_position)
        return min(w, position_cap(pos, p))
    if act == "ADD":
        return max(w, min(suggested_weight(pos, p), position_cap(pos, p)))
    if act == "HOLD":
        return min(w, position_cap(pos, p))
    return w


def _summary(rows: list[tuple[float, dict]], cash_w: float, p: Profile) -> dict:
    """Weighted base-case yearly return (no re-rating), upside to estimated value and bear-case loss."""
    ret = up = loss = model = 0.0
    covered = 0.0
    for w, it in rows:
        v = it.get("valuation") or {}
        if w <= 0 or v.get("base") is None or it.get("action") == "REVIEW":
            continue
        covered += w
        ret += w * (v.get("implied_return") if v.get("implied_return") is not None else p.discount_rate)
        up += w * (v.get("upside") or 0.0)
        loss += w * stress_downside(it, p)
        model += w * (v.get("downside") or 0.0)
    ret += cash_w * p.cash_yield
    biggest = max([w for w, _ in rows] or [0.0])
    return {"expected_return": round(ret, 4), "upside": round(up, 4), "bear_case_loss": round(loss, 4),
            "model_loss": round(model, 4),
            "largest_position": round(biggest, 4), "cash": round(cash_w, 4), "valued_share": round(covered, 4)}


FAMILY = {"sell": "reduce", "trim": "reduce", "add": "increase", "buy": "increase"}


def make_plan(portfolio: dict | None, opportunities: list[dict] | None, p: Profile,
              confirm: dict | None = None) -> dict | None:
    """The plan. With `confirm` (yesterday's proposals, ticker -> "reduce"/"increase"), a move is made only
    when yesterday proposed the same kind of move: one day's noise never triggers a trade. The rest wait
    in "pending". "proposed" is today's ungated plan, for tomorrow's check."""
    plan = _plan(portfolio, opportunities, p, None)
    if plan is None:
        return None
    proposed = {m["ticker"]: FAMILY[m["move"]] for m in plan["moves"]}
    if confirm is None:
        return {**plan, "pending": [], "proposed": proposed}
    allowed = {t for t, f in proposed.items() if confirm.get(t) == f}
    gated = _plan(portfolio, opportunities, p, allowed)
    pending = [{**m, "why": "Suggested for the first time today: shown as a move if the next review agrees. "
                            + (m.get("why") or "")}
               for m in plan["moves"] if m["ticker"] not in allowed]
    return {**gated, "pending": pending, "proposed": proposed}


def _plan(portfolio: dict | None, opportunities: list[dict] | None, p: Profile,
          allowed: set | None) -> dict | None:
    if not portfolio or not portfolio.get("total_value"):
        return None
    ok = (lambda t: True) if allowed is None else (lambda t: t in allowed)
    total = portfolio["total_value"]
    positions = portfolio.get("positions") or []
    cash_w = portfolio.get("cash_weight") or 0.0
    moves, before, after = [], [], []
    free = cash_w - p.cash_reserve
    for pos in positions:
        w = pos.get("weight") or 0.0
        t = target_weight(pos, p)
        if t < w - 0.0049 and not ok(pos["ticker"]):
            t = w
        pos["target_weight"] = t
        before.append((w, pos))
        if t < w - 0.0049:
            moves.append({"ticker": pos["ticker"], "move": "sell" if t == 0 else "trim", "from": w, "to": t,
                          "why": (pos.get("reasons") or [""])[0]})
            free += w - t
        after.append((t, pos))
    sector_w: dict[str, float] = {}
    for w, it in after:
        k = it.get("sector") or "Other"
        sector_w[k] = sector_w.get(k, 0.0) + w
    held_back: list[dict] = []
    watch: list[dict] = []

    def room(it: dict, want: float) -> float:
        """The part of `want` that keeps the item's sector within the cap ("Other" is never capped)."""
        k = it.get("sector") or "Other"
        if k == "Other":
            return want
        return max(0.0, min(want, p.max_sector - sector_w.get(k, 0.0)))

    for pos in positions:                                  # top up holdings marked ADD first
        need = pos["target_weight"] - (pos.get("weight") or 0.0)
        if need > 0.0049 and free > 0 and fall_hold(pos):
            held_back.append({"ticker": pos["ticker"], "reason": fall_hold(pos)})
            continue
        if need > 0.0049 and free > 0 and discount_hold(pos):
            held_back.append({"ticker": pos["ticker"], "reason": discount_hold(pos)})
            continue
        if need > 0.0049 and free > 0 and trend_hold(pos):
            watch.append({"ticker": pos["ticker"], "reason": trend_hold(pos)})
            continue
        if need > 0.0049 and free > 0 and not ok(pos["ticker"]):
            continue
        if need > 0.0049 and free > 0:
            take = room(pos, min(need, free))
            if take <= 0.0049:
                held_back.append({"ticker": pos["ticker"], "reason": f"Its sector, {pos.get('sector') or 'Other'}, "
                                  f"is already at the {p.max_sector:.0%} limit"})
                continue
            k = pos.get("sector") or "Other"
            sector_w[k] = sector_w.get(k, 0.0) + take
            moves.append({"ticker": pos["ticker"], "move": "add", "from": pos["weight"], "to": pos["weight"] + take,
                          "why": (pos.get("reasons") or [""])[0]})
            free -= take
            after = [(w + take if it is pos else w, it) for w, it in after]
    ideas = []
    for o in opportunities or []:
        sw = suggested_weight(o, p)
        o["suggested_weight"] = sw
        o["conviction"], o["conviction_why"] = conviction(o)
        # only ideas that have passed a news check get money
        if sw >= p.min_position and o.get("research_verdict") in ("ok", "caution"):
            short = fall_hold(o) or discount_hold(o)
            hold = trend_hold(o)
            if short:
                held_back.append({"ticker": o["ticker"], "reason": short})
            elif hold:
                watch.append({"ticker": o["ticker"], "reason": hold})
            else:
                ideas.append(o)
    ideas.sort(key=lambda o: o.get("rank_score", o.get("score", 0)), reverse=True)
    new = 0
    for o in ideas:
        if free < p.min_position or new >= p.max_new_positions:
            break
        if not ok(o["ticker"]):
            continue
        take = room(o, min(o["suggested_weight"], free))
        if take < p.min_position:
            if min(o["suggested_weight"], free) >= p.min_position:
                k = o.get("sector") or "Other"
                held_back.append({"ticker": o["ticker"], "reason": f"Its sector, {k}, would pass "
                                  f"{p.max_sector:.0%} of the portfolio"})
            continue
        k = o.get("sector") or "Other"
        sector_w[k] = sector_w.get(k, 0.0) + take
        moves.append({"ticker": o["ticker"], "move": "buy", "from": 0.0, "to": take,
                      "why": (o.get("why") or [""])[0]})
        after.append((take, o))
        free -= take
        new += 1
    free += _within_stress_limit(moves, after, held_back, p)
    for m in moves:
        it = next((x for _, x in before + after if x["ticker"] == m["ticker"]), {})
        m["amount"] = round((m["to"] - m["from"]) * total, 2)
        price = it.get("price")
        m["shares"] = round(m["amount"] / price, 2) if price else None
        m["price"] = price
    cash_after = max(free + p.cash_reserve, 0.0)    # what is really left: no reserve that never existed
    return {"moves": moves, "held_back": held_back, "watch": watch,
            "before": _summary(before, cash_w, p), "after": _summary(after, cash_after, p),
            "note": _note(total, positions, p)}


def _within_stress_limit(moves: list[dict], after: list, held_back: list[dict], p: Profile) -> float:
    """If the new buys would push the portfolio's stress loss past the owner's limit, shrink them
    (in place) until it fits; buys left too small are dropped. Returns the weight freed."""
    buys = {m["ticker"]: m for m in moves if m["move"] == "buy"}
    loss_buy = sum(w * stress_downside(it, p) for w, it in after if it["ticker"] in buys)
    loss_rest = sum(w * stress_downside(it, p) for w, it in after
                    if it["ticker"] not in buys and it.get("action") != "REVIEW"
                    and (it.get("valuation") or {}).get("base") is not None)
    if not buys or loss_rest + loss_buy <= p.max_loss + 1e-9:
        return 0.0
    factor = max(0.0, (p.max_loss - loss_rest) / loss_buy)
    freed = 0.0
    for i, (w, it) in enumerate(after):
        m = buys.get(it["ticker"])
        if not m:
            continue
        new = int(w * factor * 200) / 200
        if new < p.min_position:
            new = 0.0
            moves.remove(m)
            held_back.append({"ticker": it["ticker"], "reason": f"Buying it would push the portfolio's stress loss "
                              f"past your {p.max_loss:.0%} limit"})
        else:
            m["to"] = new
            m["why"] = (m.get("why") or "") + f" (sized down to keep the portfolio's stress loss within {p.max_loss:.0%})"
        freed += w - new
        after[i] = (new, it)
    return freed


def _note(total: float, positions: list[dict], p: Profile) -> str:
    parts = ["Suggestions sized to your limits, not orders. Check each one, and consider making big changes "
             "in stages over a few weeks rather than all at once.",
             f"Loss figures are stress losses: for each stock the worst of its model's bad case, "
             f"{p.stress_vol_mult:g}x its usual yearly price swing, and {p.small_cap_floor:.0%} for companies under "
             f"${p.small_cap / 1e9:g}B, kept within your {p.max_loss:.0%} limit for the whole portfolio. "
             f"Companies under ${p.small_cap / 1e9:g}B are held at no more than {p.small_cap_position:.0%} each."]
    parts.append("Mind taxes on sales." if p.taxed_on_gains else
                 "Selling at a gain carries no US tax for a non-US investor, so switching costs only the trading fees.")
    if p.dividend_withholding:
        parts.append(f"Expected returns already allow for the {p.dividend_withholding:.0%} US tax withheld from "
                     "dividends, so companies that return cash through buybacks suit you better.")
    us = sum(x.get("value") or 0.0 for x in positions)
    if p.estate_tax_threshold and us > p.estate_tax_threshold:
        parts.append(f"Your US shares (${us:,.0f}) are above ${p.estate_tax_threshold:,.0f}: for a non-US owner, US "
                     "estate tax of up to 40% can apply to the excess. Worth asking a tax adviser about it.")
    return " ".join(parts)
