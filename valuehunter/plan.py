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
    return (f"Still falling: below its 200-day average (${t['ma200']:,.2f}) and lower than 3 months ago. "
            f"Waiting for it to climb back above its 50-day average (${t['ma50']:,.2f}).")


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


def suggested_weight(item: dict, p: Profile) -> float:
    """Full size is the largest weight whose bear case costs at most position_risk of the portfolio,
    capped at max_position, then scaled by conviction. Rounded to half a percent."""
    v = item.get("valuation") or {}
    eu, down = v.get("expected_upside"), v.get("downside")
    if v.get("base") is None or eu is None or eu <= 0 or item.get("research_verdict") == "set_aside":
        return 0.0
    full = p.max_position if not down or down <= 0.02 else min(p.max_position, p.position_risk / down)
    if down is not None and down > p.max_loss:
        full = min(full, p.small_position)
    return min(p.max_position, round(full * conviction(item)[0] * 200) / 200)


def target_weight(pos: dict, p: Profile) -> float:
    w = pos.get("weight") or 0.0
    act, v = pos.get("action"), pos.get("valuation") or {}
    price, base, down = pos.get("price"), v.get("base"), v.get("downside")
    if act == "SELL":
        return 0.0
    if act == "TRIM":
        if price and base and price > base:
            return round(min(w / 2, p.max_position) * 200) / 200
        if down is not None and down > p.max_loss:
            return min(w, p.small_position)
        return min(w, p.max_position)
    if act == "ADD":
        return max(w, min(suggested_weight(pos, p), p.max_position))
    if act == "HOLD":
        return min(w, p.max_position)
    return w


def _summary(rows: list[tuple[float, dict]], cash_w: float, p: Profile) -> dict:
    """Weighted base-case yearly return (no re-rating), upside to estimated value and bear-case loss."""
    ret = up = loss = 0.0
    covered = 0.0
    for w, it in rows:
        v = it.get("valuation") or {}
        if w <= 0 or v.get("base") is None or it.get("action") == "REVIEW":
            continue
        covered += w
        ret += w * (v.get("implied_return") if v.get("implied_return") is not None else p.discount_rate)
        up += w * (v.get("upside") or 0.0)
        loss += w * (v.get("downside") or 0.0)
    ret += cash_w * p.cash_yield
    biggest = max([w for w, _ in rows] or [0.0])
    return {"expected_return": round(ret, 4), "upside": round(up, 4), "bear_case_loss": round(loss, 4),
            "largest_position": round(biggest, 4), "cash": round(cash_w, 4), "valued_share": round(covered, 4)}


def make_plan(portfolio: dict | None, opportunities: list[dict] | None, p: Profile) -> dict | None:
    if not portfolio or not portfolio.get("total_value"):
        return None
    total = portfolio["total_value"]
    positions = portfolio.get("positions") or []
    cash_w = portfolio.get("cash_weight") or 0.0
    moves, before, after = [], [], []
    free = cash_w - p.cash_reserve
    for pos in positions:
        w = pos.get("weight") or 0.0
        t = target_weight(pos, p)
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
        if need > 0.0049 and free > 0 and discount_hold(pos):
            held_back.append({"ticker": pos["ticker"], "reason": discount_hold(pos)})
            continue
        if need > 0.0049 and free > 0 and trend_hold(pos):
            watch.append({"ticker": pos["ticker"], "reason": trend_hold(pos)})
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
            short = discount_hold(o)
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


def _note(total: float, positions: list[dict], p: Profile) -> str:
    parts = ["Suggestions sized to your limits, not orders. Check each one, and consider making big changes "
             "in stages over a few weeks rather than all at once."]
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
