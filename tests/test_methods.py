from valuehunter.methods import magic_ranks, panel


def stock(**kw):
    base = {"ticker": "S", "fscore": 6, "roic": 0.20, "altman_z": 3.5, "mos": 0.40, "sic": 3570,
            "metrics": {"ev_ebit": 8.0, "net_debt_ebitda": 1.0},
            "uncertainty": {"band": "medium", "required": 0.30},
            "signals": {"trend": {"momentum_12_1": 0.10, "ma200": 10.0, "downtrend": False, "turned": True,
                                  "beta": 0.8},
                        "accounts": {"beneish": -2.5, "accruals": 0.02}}}
    for k, v in kw.items():
        if k in ("ev_ebit", "net_debt_ebitda"):
            base["metrics"][k] = v
        elif k in ("beneish", "accruals"):
            base["signals"]["accounts"][k] = v
        elif k in ("momentum_12_1", "downtrend", "turned", "beta", "ma200"):
            base["signals"]["trend"][k] = v
        else:
            base[k] = v
    return base


def check(p, name):
    return next(c for c in p["checks"] if c["name"] == name)


def test_magic_formula_ranks_cheap_high_return_companies_first():
    items = [stock(ticker="A", ev_ebit=5.0, roic=0.40), stock(ticker="B", ev_ebit=10.0, roic=0.20),
             stock(ticker="C", ev_ebit=20.0, roic=0.05), stock(ticker="D", ev_ebit=None)]
    r = magic_ranks(items)
    assert r["A"] == 1.0 and r["C"] == 0.0 and "D" not in r
    assert check(panel(items[0], r["A"]), "Magic Formula")["verdict"] == "agree"
    assert check(panel(items[2], r["C"]), "Magic Formula")["verdict"] == "disagree"


def test_piotroski():
    assert check(panel(stock(fscore=8), None), "Piotroski F-score")["verdict"] == "agree"
    assert check(panel(stock(fscore=2), None), "Piotroski F-score")["verdict"] == "disagree"


def test_quantitative_value_rejects_possible_manipulation():
    assert check(panel(stock(), None), "Quantitative Value")["verdict"] == "agree"
    assert check(panel(stock(beneish=-1.2), None), "Quantitative Value")["verdict"] == "disagree"


def test_trend_check():
    assert check(panel(stock(), None), "Trend")["verdict"] == "agree"
    assert check(panel(stock(downtrend=True, turned=False), None), "Trend")["verdict"] == "disagree"
    short = check(panel(stock(ma200=None), None), "Trend")
    assert short["verdict"] == "neutral" and "history" in short["why"]


def test_discount_for_uncertainty():
    assert check(panel(stock(mos=0.35), None), "Discount for uncertainty")["verdict"] == "agree"
    assert check(panel(stock(mos=-0.10), None), "Discount for uncertainty")["verdict"] == "disagree"


def test_quality_and_safety():
    assert check(panel(stock(), None), "Quality and safety")["verdict"] == "agree"
    assert check(panel(stock(roic=0.05), None), "Quality and safety")["verdict"] == "disagree"
    assert check(panel(stock(altman_z=1.2), None), "Quality and safety")["verdict"] == "disagree"
    bank = check(panel(stock(altman_z=0.3, sic=6022, roic=0.12), None), "Quality and safety")
    assert bank["verdict"] == "neutral"


def test_summary_counts_only_checks_with_data():
    p = panel({"ticker": "ETF"}, None)
    assert p["agree"] == 0 and p["of"] == 0 and len(p["checks"]) == 6
    full = panel(stock(), 0.9)
    assert full["of"] == 6 and full["agree"] == 5            # Piotroski 6/9 is neutral
    assert all(c["source"] for c in full["checks"])


def test_apply_sets_rank_and_panel_on_every_stock():
    from valuehunter.methods import apply
    items = [stock(ticker="A", ev_ebit=5.0, roic=0.40), stock(ticker="B", ev_ebit=20.0, roic=0.05),
             {"ticker": "ETF"}]
    apply(items)
    assert items[0]["magic_pct"] == 1.0 and items[1]["magic_pct"] == 0.0 and items[2]["magic_pct"] is None
    assert all(it["methods"]["of"] >= 0 for it in items)
    assert items[0]["methods"]["agree"] > items[1]["methods"]["agree"]
