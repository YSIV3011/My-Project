import json

from valuehunter.portfolio import load
from valuehunter.sync import annotate, read_docs, write_holdings


def test_db_docs_round_trip_to_engine_csv(tmp_path):
    src = tmp_path / "docs.jsonl"
    src.write_text("\n".join([
        json.dumps({"id": "ACME", "data": {"ticker": "ACME", "shares": 100, "cost": 12.5, "thesis": "cheap, net cash"}}),
        json.dumps({"id": "BRK-B", "data": {"ticker": "BRK-B", "shares": 3, "cost": None}}),
        "not json",
    ]))
    out = tmp_path / "h.csv"
    assert write_holdings(read_docs(src), out) == 2
    holdings, cash = load(out)
    by = {h.ticker: h for h in holdings}
    assert by["ACME"].cost == 12.5 and by["ACME"].thesis == "cheap, net cash"
    assert by["BRK-B"].shares == 3 and by["BRK-B"].cost is None


def test_read_docs_accepts_json_array(tmp_path):
    src = tmp_path / "docs.json"
    src.write_text(json.dumps([{"ticker": "X", "shares": 1}]))
    assert read_docs(src)[0]["ticker"] == "X"


def test_annotate_adds_research_notes(tmp_path):
    rev = tmp_path / "r.json"
    rev.write_text(json.dumps({"portfolio": {"positions": [{"ticker": "AAA"}]}, "opportunities": [{"ticker": "BBB"}]}))
    notes = tmp_path / "n.json"
    notes.write_text(json.dumps({"aaa": ["CEO resigned in November"], "BBB": ["Guidance cut"]}))
    assert annotate(rev, notes) == 2
    r = json.loads(rev.read_text())
    assert r["portfolio"]["positions"][0]["research"] == ["CEO resigned in November"]


def test_annotate_verdicts_set_aside_opportunities_but_never_holdings(tmp_path):
    rev = tmp_path / "r.json"
    rev.write_text(json.dumps({"portfolio": {"positions": [{"ticker": "AAA"}]},
                               "opportunities": [{"ticker": "BBB"}, {"ticker": "CCC"}, {"ticker": "DDD"}]}))
    notes = tmp_path / "n.json"
    notes.write_text(json.dumps({
        "AAA": {"verdict": "set_aside", "notes": ["Spun off its main business"]},
        "BBB": {"verdict": "set_aside", "notes": ["Lost its biggest customer"]},
        "CCC": {"verdict": "caution", "notes": ["Guidance cut"]},
    }))
    assert annotate(rev, notes) == 3
    r = json.loads(rev.read_text())
    assert r["portfolio"]["positions"][0]["research_verdict"] == "set_aside"
    assert [o["ticker"] for o in r["opportunities"]] == ["CCC", "DDD"]
    assert r["opportunities"][0]["research_verdict"] == "caution"
    assert r["set_aside"][0]["ticker"] == "BBB" and r["set_aside"][0]["research"] == ["Lost its biggest customer"]


def test_last_holdings_keeps_shares_and_cash_but_drops_prices(tmp_path):
    import json
    from valuehunter.portfolio import load
    from valuehunter.sync import last_holdings
    review = {"portfolio": {"cash": 1500.0, "positions": [
        {"ticker": "ACME", "shares": 100, "cost": 41.2, "price": 47.85, "account": "IBKR"},
        {"ticker": "BETA", "shares": 3.5, "cost": None, "price": 10.0, "account": ""}]}}
    src = tmp_path / "review.json"
    src.write_text(json.dumps(review))
    out = tmp_path / "holdings.csv"
    assert last_holdings(src, out) == 2
    holdings, cash = load(out)
    got = {h.ticker: h for h in holdings}
    assert got["ACME"].shares == 100 and got["ACME"].cost == 41.2 and got["ACME"].price is None
    assert got["BETA"].shares == 3.5
    assert cash == 1500.0
