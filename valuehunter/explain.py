"""Every verdict in one plain sentence, and the events that would change it.

The numbers stay in the details; these lines say what the numbers mean for the decision.
Each sentence is kept to 30 words or fewer.
"""
from __future__ import annotations

from .config import Profile, profile


def _m(x: float) -> str:
    return f"${x:,.2f}"


def _num(d: dict, k: str):
    x = d.get(k)
    return x if isinstance(x, (int, float)) else None


def _parts(item: dict):
    v = item.get("valuation") or {}
    mos = item.get("mos")
    if mos is None:
        mos = _num(v, "margin_of_safety")
    return v, _num(item, "price"), _num(v, "base"), _num(v, "bull"), _num(v, "bear"), mos


def _agree(item: dict) -> str:
    m = item.get("methods") or {}
    return f"; {m['agree']} of {m['of']} proven methods agree" if m.get("of") else ""


def _first_words(text: str, n: int = 24) -> str:
    words = text.split()
    return " ".join(words[:n]) + ("..." if len(words) > n else "")


def _gated(item: dict) -> str | None:
    gate = item.get("gate") or {}
    _, _, base, _, _, mos = _parts(item)
    if gate.get("kind") == "watch":
        ma200 = ((item.get("signals") or {}).get("trend") or {}).get("ma200")
        cheap = f"{mos:.0%} below our value" if mos is not None else "cheap"
        wait = (f"Wait until it climbs back above {_m(ma200)}, its 200-day average, or its 12-month trend turns up."
                if ma200 else "Wait for it to turn.")
        return f"Watch: {cheap}, but still falling. {wait}"
    if gate.get("kind") == "held_back":
        return f"Wait: {_first_words(gate.get('reason') or 'held back by a portfolio rule', 26)}."
    return None


def one_line(item: dict, kind: str, p: Profile | None = None) -> str:
    p = p or profile("aggressive")
    v, price, base, bull, bear, mos = _parts(item)
    if kind == "idea":
        gated = _gated(item)
        if gated:
            return gated
        if mos is not None and base:
            return f"Buy candidate: {mos:.0%} below our value of {_m(base)}{_agree(item)}."
        return "Buy candidate: passed the screen, but check the details before acting."

    action = item.get("action")
    w, irr, down, up = _num(item, "weight"), _num(v, "implied_return"), _num(v, "downside"), _num(v, "upside")
    full = None not in (price, base, bull)
    if action == "SELL":
        if full and price >= bull:
            return f"Sell: at {_m(price)} it is above even our best-case value of {_m(bull)}, so the good news is already paid for."
        if full and price > base:
            return f"Sell: at {_m(price)} it is {price / base - 1:.0%} above our value of {_m(base)}, with no cushion if things go wrong."
        if any("distress" in r for r in item.get("reasons") or []):
            return "Sell: signs of financial trouble, and the possible gain is too small for that risk."
        if down is not None and up is not None:
            return f"Sell: a bad case could cost {down:.0%}, too much for the {up:.0%} gain if we are right."
        return "Sell: " + _first_words(" ".join(item.get("reasons") or ["the risk is too high for the return."]))
    if action == "TRIM":
        cap = f" Keep it at or under {p.max_position:.0%} of your portfolio." if w is not None and w > p.max_position else ""
        if full and price > base and irr is not None:
            return (f"Trim: a fine business, but at {_m(price)} it should return about {irr:.1%} a year, "
                    f"under your {p.discount_rate:.0%} goal.{cap}")
        if w is not None and w > p.max_position:
            return f"Trim: it is {w:.0%} of your portfolio, above the {p.max_position:.0%} limit, so one bad surprise would hurt too much."
        if down is not None and down > p.max_loss:
            return f"Trim: a bad case could cost {down:.0%}, so keep it small, under {p.small_position:.0%} of the portfolio."
        return "Trim: at about fair value, so little return is left for the risk."
    if action in ("ADD", "HOLD"):
        gated = _gated(item) if action == "ADD" else None
        if gated:
            return gated
        if mos is not None and base:
            if action == "ADD":
                return f"Add: {mos:.0%} below our value of {_m(base)}{_agree(item)}."
            return f"Hold: {mos:.0%} below our value of {_m(base)}; worth keeping, but not cheap enough to add more."
        return f"{action.title()}: see the details below."
    if action == "REVIEW":
        return "Review: our models don't fit this kind of company, so judge its value yourself."
    return "No call yet: not enough data to value it."


def would_change(item: dict, kind: str, p: Profile | None = None) -> list[str]:
    p = p or profile("aggressive")
    v, price, base, bull, bear, mos = _parts(item)
    g = _num(v, "growth")
    growth = [f"Results show growth above {g:.0%} a year, the rate we assume"] if g is not None else []
    gate = item.get("gate") or {}
    out: list[str] = []
    if gate.get("kind") == "watch":
        ma200 = ((item.get("signals") or {}).get("trend") or {}).get("ma200")
        if ma200:
            out.append(f"It climbs back above {_m(ma200)}, its 200-day average, or its 12-month trend turns up: "
                       "the fall has likely ended")
    elif gate.get("kind") == "held_back":
        need = (item.get("uncertainty") or {}).get("required")
        if need and base and "discount" in (gate.get("reason") or ""):
            out.append(f"The price falls below {_m(base * (1 - need))}, a {need:.0%} discount to our value")
        else:
            out.append("The portfolio rule that holds it back stops applying")
    if kind == "idea" or item.get("action") in ("ADD", "HOLD"):
        if base:
            out.append(f"The price rises above {_m(base)}, our value: then it is no longer cheap")
        out.append("The news check turns negative: a lawsuit, fraud, a lost customer or a cut forecast")
        if gate.get("kind") != "watch":
            out.append("It falls into a downtrend: below its 200-day average and lower than 3 months ago")
        return out
    action = item.get("action")
    if action in ("SELL", "TRIM") and None not in (price, base, bull) and price > base:
        level = bull if price >= bull else base
        return out + [f"The price falls below {_m(level)}"] + growth
    if action == "SELL" and any("distress" in r for r in item.get("reasons") or []):
        return out + ["The balance sheet improves: Altman Z back above 1.81"]
    w, down = _num(item, "weight"), _num(v, "downside")
    if action == "TRIM" and w is not None and w > p.max_position:
        return out + [f"It shrinks to {p.max_position:.0%} or less of your portfolio"]
    if action in ("SELL", "TRIM") and bear and price and down is not None and down > p.max_loss:
        return out + [f"The price falls below {_m(bear / (1 - p.max_loss))}, bringing a bad case within your "
                      f"{p.max_loss:.0%} loss limit"]
    return out
