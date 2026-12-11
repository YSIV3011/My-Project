import re

from valuehunter.explain import one_line, would_change


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s]


def short(text):
    return all(len(s.split()) <= 30 for s in sentences(text))


def pos(action, price, base, bull, bear, **kw):
    v = {"base": base, "bull": bull, "bear": bear, "margin_of_safety": (base - price) / base,
         "upside": base / price - 1, "downside": 1 - bear / price, "growth": 0.08}
    v.update(kw.pop("valuation", {}))
    return dict({"ticker": "P", "action": action, "price": price, "weight": 0.10, "valuation": v}, **kw)


def test_sell_after_a_peak_names_the_best_case_and_what_would_change_it():
    p = pos("SELL", 120.0, 80.0, 100.0, 60.0, valuation={"implied_return": 0.05})
    line = one_line(p, "position")
    assert line.startswith("Sell:") and "$100.00" in line and short(line)
    wc = would_change(p, "position")
    assert any("price falls below $100.00" in w for w in wc)
    assert any("growth above 8%" in w for w in wc)
    assert all(short(w) for w in wc)


def test_trim_of_a_compounder_gives_its_yearly_return_and_the_cap():
    p = pos("TRIM", 110.0, 100.0, 130.0, 80.0, weight=0.25, valuation={"implied_return": 0.085, "ronic": 0.30})
    line = one_line(p, "position")
    assert line.startswith("Trim:") and "8.5%" in line and "20%" in line and short(line)


def test_trim_for_size_alone():
    p = pos("TRIM", 50.0, 80.0, 100.0, 40.0, weight=0.30)
    line = one_line(p, "position")
    assert line.startswith("Trim:") and "30%" in line and "20%" in line and short(line)


def test_buy_candidate_gives_the_discount_and_the_methods_that_agree():
    idea = {"ticker": "I", "price": 12.0, "mos": 0.40, "valuation": {"base": 20.0, "bull": 26.0, "bear": 9.0},
            "methods": {"agree": 4, "of": 5}}
    line = one_line(idea, "idea")
    assert line.startswith("Buy candidate:") and "40%" in line and "4 of 5" in line and short(line)
    wc = would_change(idea, "idea")
    assert any("price rises above $20.00" in w for w in wc)
    assert any("news check turns negative" in w for w in wc)
    assert any("downtrend" in w for w in wc)


def test_watch_listed_idea_names_the_level_to_wait_for():
    idea = {"ticker": "W", "price": 12.0, "mos": 0.40, "valuation": {"base": 20.0},
            "gate": {"kind": "watch", "reason": "Still falling"},
            "signals": {"trend": {"ma50": 13.5, "ma200": 15.0, "downtrend": True, "turned": False}}}
    line = one_line(idea, "idea")
    assert line.startswith("Watch:") and "$15.00" in line and short(line)
    assert any("$15.00" in w for w in would_change(idea, "idea"))


def test_held_back_idea_says_what_price_would_do():
    idea = {"ticker": "H", "price": 15.0, "mos": 0.25, "valuation": {"base": 20.0},
            "uncertainty": {"band": "high", "required": 0.40},
            "gate": {"kind": "held_back", "reason": "Needs a 40% discount for its high uncertainty, has 25%"}}
    line = one_line(idea, "idea")
    assert line.startswith("Wait:") and short(line)
    assert any("$12.00" in w for w in would_change(idea, "idea"))


def test_every_case_stays_short_and_never_crashes_on_missing_data():
    for action in ("SELL", "TRIM", "ADD", "HOLD", "REVIEW", None):
        item = {"ticker": "X", "action": action, "valuation": None, "reasons": ["Some long reason " * 20]}
        line = one_line(item, "position")
        assert line and short(line)
        assert isinstance(would_change(item, "position"), list)
