import pytest

from valuehunter.config import PROFILES
from valuehunter.uncertainty import uncertainty

P = PROFILES["aggressive"]


def test_predictable_large_company_needs_twenty_percent():
    u = uncertainty({"base": 100, "bear": 85, "bull": 115}, {"volatility": 0.25}, 5e9, P)
    assert u["band"] == "low" and u["required"] == pytest.approx(0.20)


def test_wide_range_volatile_small_company_needs_half_off():
    u = uncertainty({"base": 100, "bear": 40, "bull": 160}, {"volatility": 0.65}, 200e6, P)
    assert u["band"] == "very high" and u["required"] == pytest.approx(0.50)
    assert len(u["why"]) >= 3


def test_middle_bands():
    assert uncertainty({"base": 100, "bear": 70, "bull": 125}, {"volatility": 0.30}, 5e9, P)["band"] == "medium"
    assert uncertainty({"base": 100, "bear": 70, "bull": 125}, {"volatility": 0.45}, 5e9, P)["band"] == "high"


def test_missing_price_history_skips_volatility():
    u = uncertainty({"base": 100, "bear": 85, "bull": 115}, None, 5e9, P)
    assert u["band"] == "low" and any("no price history" in w for w in u["why"])
