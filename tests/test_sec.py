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


class _Down:
    headers: dict = {}

    def __init__(self, exc):
        self.exc = exc

    def get(self, url, timeout):
        raise self.exc


def test_network_errors_become_sec_errors(tmp_path, monkeypatch):
    import pytest
    import requests

    monkeypatch.setattr("valuehunter.sec.time.sleep", lambda s: None)
    c = SecClient(cache_dir=tmp_path)
    c._session = _Down(requests.ConnectionError("read timed out"))
    with pytest.raises(SecError):
        c._http_get("https://example.invalid/x.json")
    with pytest.raises(SecError):
        c._fetch_text("https://example.invalid/x.txt")
