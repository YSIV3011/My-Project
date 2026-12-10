import pytest

from valuehunter.sectors import broad


@pytest.mark.parametrize("sic,name", [
    (6324, "Health Care"), (5961, "Consumer Discretionary"), (7372, "Information Technology"),
    (2834, "Health Care"), (1311, "Energy"), (4512, "Industrials"), (8200, "Consumer Discretionary"),
    (6798, "Real Estate"), (6022, "Financials"), (4911, "Utilities"), (2080, "Consumer Staples"),
    (3674, "Information Technology"), (4813, "Communication Services"), (None, "Other")])
def test_broad_sector(sic, name):
    assert broad(sic) == name
