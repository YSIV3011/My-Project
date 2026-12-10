from valuehunter.sec import SecClient, SecError


def test_companies_parses_exchange_file_and_caches(tmp_path):
    calls = []

    def fetch(url):
        calls.append(url)
        return {"fields": ["cik", "name", "ticker", "exchange"],
                "data": [[1, "Alpha Inc", "alp", "Nasdaq"], [2, "Beta Corp", "BET", "NYSE"]]}

    c = SecClient(cache_dir=tmp_path, fetch=fetch)
    assert c.companies()["ALP"] == {"cik": 1, "name": "Alpha Inc", "exchange": "Nasdaq"}
    c.companies()
    assert len(calls) == 1  # second call served from disk


def test_frame_returns_empty_list_when_sec_has_no_such_frame(tmp_path):
    def fetch(url):
        raise SecError("not found")

    assert SecClient(cache_dir=tmp_path, fetch=fetch).frame("Nope", "USD", "CY2025") == []


def test_companyfacts_url_pads_cik(tmp_path):
    seen = []
    SecClient(cache_dir=tmp_path, fetch=lambda u: seen.append(u) or {}).companyfacts(320193)
    assert seen[0].endswith("/CIK0000320193.json")
