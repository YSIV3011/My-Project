from types import SimpleNamespace as NS

from valuehunter.config import PROFILES
from valuehunter.verdict import judge

P = PROFILES["aggressive"]


def snap(**kw):
    base = dict(price=10.0, fscore=6, altman_z=3.5, net_debt_ebitda=1.0, owner_earnings=100.0,
                fcf_yield=0.08, roic=0.15, market_cap=1e9)
    return NS(**{**base, **kw})


def val(base=14.0, bear=8.0, bull=18.0, price=10.0, method="earnings"):
    up = base / price - 1
    down = max(0.0, 1 - bear / price)
    return NS(method=method, base=base, bear=bear, bull=bull, margin_of_safety=(base - price) / base,
              upside=up, downside=down, reward_risk=None if down == 0 else up / down, notes=[])


def test_sell_when_price_above_bull_value():
    v = judge(snap(price=20), val(price=20), weight=0.05, p=P)
    assert v.action == "SELL"
    assert "optimistic" in v.reasons[0]


def test_sell_when_well_above_base_value():
    v = judge(snap(price=17), val(price=17), weight=0.05, p=P)
    assert v.action == "SELL"


def test_trim_when_near_fair_value():
    v = judge(snap(price=15), val(price=15), weight=0.05, p=P)
    assert v.action == "TRIM"


def test_trim_when_position_too_big_even_if_cheap():
    v = judge(snap(price=8), val(price=8), weight=0.30, p=P)
    assert v.action == "TRIM"
    assert "30%" in " ".join(v.reasons)


def test_sell_distressed_weak_business_with_little_upside():
    v = judge(snap(price=12, altman_z=1.2, fscore=2), val(price=12), weight=0.05, p=P)
    assert v.action == "SELL"
    assert "distress" in " ".join(v.reasons).lower()


def test_hold_distressed_but_deeply_undervalued_with_warning():
    v = judge(snap(price=6, altman_z=1.2, fscore=2), val(base=14, bear=3, price=6), weight=0.05, p=P)
    assert v.action == "HOLD"
    assert v.warnings


def test_sell_when_downside_dwarfs_upside():
    v = judge(snap(price=10), val(base=11, bear=4, bull=13, price=10), weight=0.05, p=P)
    assert v.action == "SELL"


def test_add_when_cheap_and_sound():
    v = judge(snap(price=9), val(base=14, bear=8, price=9), weight=0.05, p=P)
    assert v.action == "ADD"


def test_hold_when_modestly_cheap():
    v = judge(snap(price=12), val(base=14, bear=10, price=12), weight=0.05, p=P)
    assert v.action == "HOLD"


def test_review_when_no_valuation():
    v = judge(snap(), NS(method="none", base=None, bear=None, bull=None, margin_of_safety=None,
                         upside=None, downside=None, reward_risk=None, notes=["x"]), weight=0.05, p=P)
    assert v.action == "REVIEW"


def test_review_for_banks_and_insurers():
    v = judge(snap(price=9), val(price=9), weight=0.05, p=P, sic=6022)
    assert v.action == "REVIEW"


def test_moderate_profile_is_stricter_on_size():
    v = judge(snap(price=9), val(base=14, bear=8, price=9), weight=0.15, p=PROFILES["moderate"])
    assert v.action == "TRIM"
