"""Read holdings from a CSV in almost any broker's layout."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

SYNONYMS = {
    "ticker": ["ticker", "symbol", "financialinstrument", "instrument", "stock"],
    "shares": ["shares", "quantity", "qty", "position", "units"],
    "cost": ["cost", "avgcost", "averagecost", "avgprice", "averageprice", "costbasispershare", "costpershare"],
    "cost_total": ["costbasis", "totalcost", "costbasistotal"],
    "price": ["price", "last", "lastprice", "markprice", "mark", "close", "currentprice"],
    "account": ["account", "accountname"],
    "thesis": ["thesis", "note", "notes"],
}
CASH_TICKERS = {"CASH", "USD", "$CASH", "MONEYMARKET", "CASH&CASHINVESTMENTS"}


@dataclass
class Holding:
    ticker: str
    shares: float
    cost: float | None = None      # per share
    price: float | None = None     # optional price from the broker file
    account: str = ""
    thesis: str = ""


def norm_ticker(t: str) -> str:
    """BRK.B, BRK/B and "BRK B" all become BRK-B, the form SEC and the price feeds use."""
    return re.sub(r"[./ ]+", "-", t.strip().upper())


def _key(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", h.lower())


def _num(s: str | None) -> float | None:
    if s is None:
        return None
    s = s.strip().replace(",", "").replace("$", "")
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        return float(s)
    except ValueError:
        return None


def load(path: str | Path) -> tuple[list[Holding], float]:
    """Returns (holdings, cash). Rows for the same ticker are merged."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        cols = {}
        for field, names in SYNONYMS.items():
            for h in reader.fieldnames or []:
                if _key(h) in names and field not in cols:
                    cols[field] = h
        if "ticker" not in cols or "shares" not in cols:
            raise ValueError(f"{path}: need a ticker/symbol column and a shares/quantity column; "
                             f"found {reader.fieldnames}")
        merged: dict[str, Holding] = {}
        cash = 0.0
        for row in reader:
            t = norm_ticker(row.get(cols["ticker"]) or "")
            qty = _num(row.get(cols["shares"]))
            if not t or qty is None:
                continue
            if _key(t) in {_key(c) for c in CASH_TICKERS}:
                cash += qty
                continue
            cost = _num(row.get(cols["cost"])) if "cost" in cols else None
            if cost is None and "cost_total" in cols and qty:
                total = _num(row.get(cols["cost_total"]))
                cost = None if total is None else total / qty
            price = _num(row.get(cols["price"])) if "price" in cols else None
            h = merged.get(t)
            if h is None:
                merged[t] = Holding(t, qty, cost, price, (row.get(cols.get("account", ""), "") or "").strip(),
                                    (row.get(cols.get("thesis", ""), "") or "").strip())
            else:
                if cost is not None and h.cost is not None and h.shares + qty:
                    h.cost = (h.cost * h.shares + cost * qty) / (h.shares + qty)
                h.shares += qty
                h.price = h.price or price
    return list(merged.values()), cash
