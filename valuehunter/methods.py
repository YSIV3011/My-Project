"""Which published, long-tested methods agree with our view of a stock.

Each check is a simple version of a method with a long public record. Agreement across several
of them is more reassuring than any single model; disagreement is a reason to look closer.
"""
from __future__ import annotations

from .verdict import is_financial, z_zone

NO_DATA = "Not enough data for this check."
NO_HISTORY = "Not enough price history to judge the trend."


def _g(item: dict, key: str):
    """A field from the item, its valuation or its metrics."""
    for src in (item, item.get("valuation") or {}, item.get("metrics") or {}):
        if src.get(key) is not None:
            return src[key]
    return None


def _sig(item: dict, part: str) -> dict:
    return (item.get("signals") or {}).get(part) or {}


def _pct_rank(values: dict[str, float], higher_better: bool = True) -> dict[str, float]:
    """0 = worst, 1 = best; ties share a rank."""
    order = sorted(set(values.values()), reverse=not higher_better)
    n = len(order) - 1
    return {k: (order.index(v) / n if n else 1.0) for k, v in values.items()}


def magic_ranks(items: list[dict]) -> dict[str, float]:
    """Greenblatt's Magic Formula as a percentile (1 = best): the average of the earnings-yield rank
    (EBIT / enterprise value) and the return-on-capital rank, over the stocks we can rank."""
    ey, rc = {}, {}
    for it in items:
        e, r = _g(it, "ev_ebit"), _g(it, "roic")
        if e is None or r is None or e <= 0 or not it.get("ticker"):
            continue
        ey[it["ticker"]], rc[it["ticker"]] = 1 / e, r
    if not ey:
        return {}
    a, b = _pct_rank(ey), _pct_rank(rc)
    combined = {k: (a[k] + b[k]) / 2 for k in ey}
    return {k: round(v, 3) for k, v in _pct_rank(combined).items()}


def _check(name, source, verdict, why):
    return {"name": name, "source": source, "verdict": verdict, "why": why}


def _magic(pct):
    src = "Greenblatt, The Little Book That Beats the Market (2005)"
    if pct is None:
        return _check("Magic Formula", src, "neutral", NO_DATA)
    rank = f"Ranks better than {pct:.0%} of the stocks we looked at on cheapness plus return on capital."
    v = "agree" if pct >= 2 / 3 else "disagree" if pct <= 1 / 3 else "neutral"
    return _check("Magic Formula", src, v, rank)


def _piotroski(item):
    src = "Piotroski, Journal of Accounting Research (2000)"
    f = _g(item, "fscore")
    if f is None:
        return _check("Piotroski F-score", src, "neutral", NO_DATA)
    v = "agree" if f >= 7 else "disagree" if f <= 3 else "neutral"
    word = {"agree": "improving", "disagree": "weakening", "neutral": "mixed"}[v]
    return _check("Piotroski F-score", src, v, f"F-score {f} of 9: the business is {word} on profit, debt and efficiency.")


def _quant_value(item):
    src = "Gray & Carlisle, Quantitative Value (2012)"
    acc = _sig(item, "accounts")
    e, f, m, a = _g(item, "ev_ebit"), _g(item, "fscore"), acc.get("beneish"), acc.get("accruals")
    if m is not None and m >= -1.78:
        return _check("Quantitative Value", src, "disagree",
                      f"Beneish M-score {m:.2f} is above -1.78: the accounts look like those of companies that overstated profits.")
    if None in (e, f, m, a):
        return _check("Quantitative Value", src, "neutral", NO_DATA)
    if e <= 10 and f >= 5 and a <= 0.10:
        return _check("Quantitative Value", src, "agree",
                      f"Cheap on operating profit (EV/EBIT {e:.1f}), sound accounts and a healthy F-score.")
    return _check("Quantitative Value", src, "neutral",
                  f"Clean accounts, but not cheap and sound enough on every test (EV/EBIT {e:.1f}, F-score {f}).")


def _trend(item):
    src = "Asness, Moskowitz & Pedersen, Value and Momentum Everywhere (2013)"
    t = _sig(item, "trend")
    if not t or t.get("ma200") is None or t.get("momentum_12_1") is None:
        return _check("Trend", src, "neutral", NO_HISTORY)
    mom = t["momentum_12_1"]
    if t.get("downtrend") and not t.get("turned"):
        return _check("Trend", src, "disagree", "Still falling: cheap stocks that keep falling often get cheaper first.")
    if mom > 0 and not t.get("downtrend"):
        return _check("Trend", src, "agree", f"Up {mom:.0%} over the past year (skipping the last month): buyers are returning.")
    return _check("Trend", src, "neutral", f"Mixed: {mom:+.0%} over the past year, but no clear fall now.")


def _discount(item):
    src = "Morningstar fair value and uncertainty rating"
    mos = _g(item, "margin_of_safety")
    mos = mos if mos is not None else item.get("mos")
    need = (item.get("uncertainty") or {}).get("required")
    if mos is None or need is None:
        return _check("Discount for uncertainty", src, "neutral", NO_DATA)
    if mos < 0:
        return _check("Discount for uncertainty", src, "disagree", f"Price is {-mos:.0%} above our base value.")
    if mos >= need:
        return _check("Discount for uncertainty", src, "agree",
                      f"{mos:.0%} below our base value; its uncertainty calls for at least {need:.0%}.")
    return _check("Discount for uncertainty", src, "neutral",
                  f"{mos:.0%} below our base value, short of the {need:.0%} its uncertainty calls for.")


def _quality(item):
    src = "Frazzini, Kabiller & Pedersen, Buffett's Alpha (2018)"
    r, nd, z = _g(item, "roic"), _g(item, "net_debt_ebitda"), _g(item, "altman_z")
    beta = _sig(item, "trend").get("beta")
    fin = is_financial(_g(item, "sic")) or item.get("sector") == "Financials"
    if r is not None and r < 0.08:
        return _check("Quality and safety", src, "disagree", f"Return on capital {r:.0%} is below 8%: a weak business.")
    if z_zone(z, _g(item, "altman_model")) == "distress" and not fin:
        return _check("Quality and safety", src, "disagree", f"Altman Z {z:.1f}: in the distress zone.")
    if None in (r, nd, beta):
        return _check("Quality and safety", src, "neutral", NO_DATA)
    if r >= 0.15 and nd <= 2 and beta <= 1.0:
        return _check("Quality and safety", src, "agree",
                      f"High return on capital ({r:.0%}), modest debt and a calm share price (beta {beta:.1f}).")
    return _check("Quality and safety", src, "neutral",
                  f"Return on capital {r:.0%}, debt {nd:.1f}x EBITDA, beta {beta:.1f}: not all three are strong.")


def panel(item: dict, magic_pct: float | None) -> dict:
    checks = [_magic(magic_pct), _piotroski(item), _quant_value(item), _trend(item), _discount(item), _quality(item)]
    with_data = [c for c in checks if c["why"] not in (NO_DATA, NO_HISTORY)]
    return {"agree": sum(c["verdict"] == "agree" for c in checks), "of": len(with_data), "checks": checks}


def apply(items: list[dict]) -> None:
    """Rank all stocks together on the Magic Formula, then attach each one's panel."""
    ranks = magic_ranks(items)
    for it in items:
        it["magic_pct"] = ranks.get(it.get("ticker"))
        it["methods"] = panel(it, it["magic_pct"])
