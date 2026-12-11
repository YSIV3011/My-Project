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


def test_sell_premium_widens_with_uncertainty_as_morningstar_does():
    # 29% above the estimated value, well short of the optimistic value
    v = val(base=14, bear=14, bull=30, price=18)
    assert judge(snap(price=18), v, weight=0.05, p=P, band="low").action == "SELL"       # low: sell above +25%
    assert judge(snap(price=18), v, weight=0.05, p=P, band="medium").action == "TRIM"    # medium: sell above +35%
    assert judge(snap(price=18), v, weight=0.05, p=P).action == "TRIM"                   # unknown: medium


def test_no_trim_on_a_hair_trigger_just_above_value():
    v = val(base=14, bear=11, bull=30, price=14.4)                                         # 3% above
    assert judge(snap(price=14.4), v, weight=0.05, p=P).action == "HOLD"


def test_trim_when_near_fair_value():
    v = judge(snap(price=15), val(bear=11, price=15), weight=0.05, p=P)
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
    v = judge(snap(price=6, altman_z=1.2, fscore=2), val(base=14, bear=4.5, price=6), weight=0.05, p=P)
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


def test_review_for_funds_and_reits_but_banks_get_a_verdict():
    assert judge(snap(price=9), val(price=9), weight=0.05, p=P, sic=6798).action == "REVIEW"
    assert judge(snap(price=9), val(price=9), weight=0.05, p=P, sic=6022).action != "REVIEW"


def test_sector_kinds():
    from valuehunter.sectors import kind
    assert kind(6022) == "book" and kind(6331) == "book" and kind(6211) == "book"
    assert kind(6324) == "operating" and kind(6411) == "operating"     # health plans, insurance brokers
    assert kind(6798) == "skip" and kind(3571, investment_company=True) == "skip"
    assert kind(7372) == "operating" and kind(None) == "operating"


def test_moderate_profile_is_stricter_on_size():
    v = judge(snap(price=9), val(base=14, bear=8, price=9), weight=0.15, p=PROFILES["moderate"])
    assert v.action == "TRIM"


def test_sell_when_bear_case_loss_beyond_limit_and_upside_too_small():
    # bear case -50%, upside +40%: beyond the 35% loss limit and gain < 2x loss
    v = judge(snap(price=10), val(base=14, bear=5, bull=18, price=10), weight=0.05, p=P)
    assert v.action == "SELL"
    assert "35%" in v.reasons[0]


def test_trim_when_bear_case_loss_beyond_limit_but_upside_large():
    # bear case -40%, upside +150%: a big asymmetric bet, so keep it but small
    v = judge(snap(price=10), val(base=25, bear=6, bull=30, price=10), weight=0.05, p=P)
    assert v.action == "TRIM"
    assert "35%" in v.reasons[0]


def test_no_add_when_bear_case_loss_beyond_limit():
    v = judge(snap(price=9), val(base=30, bear=5, bull=35, price=9), weight=0.05, p=P)
    assert v.action != "ADD"


def test_loss_limit_is_configurable():
    from valuehunter.config import profile
    p = profile("aggressive", max_loss=0.60)
    v = judge(snap(price=10), val(base=14, bear=5, bull=18, price=10), weight=0.05, p=p)
    assert v.action != "SELL" or "35%" not in v.reasons[0]


def test_warns_when_almost_too_cheap():
    v = judge(snap(price=2), val(base=14, bear=1.9, bull=18, price=2), weight=0.05, p=P)
    assert any("too cheap" in w for w in v.warnings)


def test_expensive_compounder_is_trimmed_not_sold():
    v = val(base=10, bear=7, bull=11, price=12)
    v.implied_return, v.ronic = 0.085, 0.25
    assert judge(snap(price=12), v, weight=0.05, p=P).action == "TRIM"
    v.implied_return = 0.06                      # too little return left: sell
    assert judge(snap(price=12), v, weight=0.05, p=P).action == "SELL"
    v.implied_return, v.ronic = 0.085, 0.12      # ordinary business at the same price: sell
    assert judge(snap(price=12), v, weight=0.05, p=P).action == "SELL"


def test_never_add_while_burning_cash():
    v = judge(snap(owner_earnings=-50.0), val(base=20.0, bear=9.5), 0.02, P)
    assert v.action != "ADD"
    assert any("cash" in r.lower() for r in v.reasons + v.warnings)


def test_distress_uses_the_cutoff_of_the_model_used():
    s = snap(altman_z=1.5, altman_model="Z''", fscore=2)
    v = judge(s, val(base=11.0, bear=9.5), 0.05, P, sic=4911)
    assert v.action != "SELL" or "distress" not in " ".join(v.reasons).lower()
