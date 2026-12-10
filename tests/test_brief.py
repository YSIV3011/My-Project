from valuehunter.brief import check

MARKET = {"stocks": [{"ticker": "HLD", "held": True}, {"ticker": "IDE", "held": False}]}


def good():
    return {"date": "2026-12-11", "edition": "morning", "headline": "Stocks fell as yields jumped",
            "summary": ["The S&P 500 fell 2%."],
            "drivers": [{"title": "Fed", "what": "Held rates", "why_it_matters": "Higher for longer",
                         "source": {"name": "Reuters", "url": "https://www.reuters.com/x"}}],
            "your_stocks": [{"ticker": "HLD", "what_happened": "Fell with the market", "changes_call": False,
                             "note": ""}],
            "insights": [{"text": "t", "why": "w", "tickers": []}],
            "watch": [{"when": "Wed", "what": "CPI", "why": "Inflation"}]}


def test_a_complete_brief_passes():
    assert check(good(), MARKET) == []


def test_brief_problems_are_caught():
    b = good()
    b["drivers"][0]["source"] = {"name": "Blog", "url": "http://x"}
    assert any("source" in p for p in check(b, MARKET))
    b = good()
    b["your_stocks"] = []
    assert any("HLD" in p for p in check(b, MARKET))
    b = good()
    b["edition"] = "evening"
    assert any("edition" in p for p in check(b, MARKET))
    b = good()
    del b["headline"]
    assert any("headline" in p for p in check(b, MARKET))
