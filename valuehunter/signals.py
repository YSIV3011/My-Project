"""Evidence beyond the valuation, all from primary sources: what the company has filed lately (8-K items,
takeover and activist filings, late reports), what its insiders are doing with their own money (Form 4),
how trustworthy its accounts look (accruals, dilution, Beneish M-score) and how the price is moving."""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from statistics import mean, pstdev

from .facts import Fundamentals

# ---- filings -------------------------------------------------------------------------------------------

ITEMS = {
    "1.01": ("info", "signed a material agreement"),
    "1.02": ("notable", "ended a material agreement"),
    "1.03": ("red", "bankruptcy or receivership"),
    "1.05": ("notable", "material cybersecurity incident"),
    "2.01": ("notable", "completed an acquisition or sale of assets"),
    "2.03": ("notable", "took on new debt"),
    "2.04": ("red", "debt accelerated or a default triggered"),
    "2.05": ("notable", "announced restructuring or exit costs"),
    "2.06": ("red", "took a material impairment"),
    "3.01": ("red", "got a delisting or listing-rule notice"),
    "3.02": ("notable", "sold unregistered shares"),
    "4.01": ("red", "changed auditor"),
    "4.02": ("red", "said past financial statements can't be relied on (restatement)"),
    "5.01": ("notable", "change in control"),
    "5.02": ("info", "director or officer change"),
}
FORMS = {
    "SC 13D": ("notable", "an investor disclosed a 5%+ stake with intent to influence (13D)"),
    "SCHEDULE 13D": ("notable", "an investor disclosed a 5%+ stake with intent to influence (13D)"),
    "SC TO-T": ("notable", "a tender offer for the shares was launched"),
    "SC TO-I": ("notable", "the company is tendering for its own shares"),
    "SC 14D9": ("notable", "the company responded to a tender offer"),
    "PREM14A": ("notable", "filed a merger proxy (deal pending)"),
    "DEFM14A": ("notable", "filed a definitive merger proxy (shareholder vote on a deal)"),
    "10-12B": ("notable", "registered shares for a spin-off"),
    "NT 10-K": ("red", "filed its annual report late"),
    "NT 10-Q": ("red", "filed a quarterly report late"),
    "10-K/A": ("notable", "amended its annual report"),
    "25-NSE": ("red", "is being delisted"),
    "15-12B": ("red", "is deregistering its shares"),
    "15-12G": ("red", "is deregistering its shares"),
    "S-1": ("notable", "registered new shares for sale"),
    "S-3": ("info", "registered securities it may sell later (shelf)"),
    "424B5": ("info", "sold securities off its shelf"),
}


def doc_url(cik: int, accession: str, document: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{document}"


def filing_events(cik: int, filings: list[dict], today: date, days: int = 120) -> list[dict]:
    """Notable filings in the last `days`, newest first, in plain words."""
    since = (today - timedelta(days=days)).isoformat()
    out = []
    for f in filings:
        when, form = f.get("filingDate") or "", (f.get("form") or "").strip()
        if when < since:
            continue
        hits: list[tuple[str, str]] = []
        if form in ("8-K", "8-K/A"):
            for code in (f.get("items") or "").replace(" ", "").split(","):
                if code in ITEMS:
                    hits.append(ITEMS[code])
        elif form in FORMS:
            hits.append(FORMS[form])
        for sev, text in hits:
            out.append({"date": when, "form": form, "severity": sev, "text": text,
                        "url": doc_url(cik, f["accessionNumber"], f.get("primaryDocument") or "")})
    return out


# ---- insiders ------------------------------------------------------------------------------------------

def _txt(node, path: str) -> str | None:
    el = node.find(path)
    if el is None:
        return None
    v = el.find("value")
    return ((v.text if v is not None else el.text) or "").strip() or None


def parse_form4(xml: str) -> list[dict]:
    """Open-market purchases (P) and sales (S) in one Form 4, with who made them."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    owners = []
    for o in root.findall("reportingOwner"):
        rel = o.find("reportingOwnerRelationship")
        title = None
        if rel is not None:
            title = _txt(rel, "officerTitle") or ("Director" if _txt(rel, "isDirector") in ("1", "true") else None)
            if not title and _txt(rel, "isTenPercentOwner") in ("1", "true"):
                title = "10% owner"
        owners.append({"name": _txt(o, "reportingOwnerId/rptOwnerName") or "?", "title": title or "Insider"})
    plan = _txt(root, "aff10b5One") in ("1", "true")
    out = []
    for t in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        code = _txt(t, "transactionCoding/transactionCode")
        if code not in ("P", "S"):
            continue
        try:
            shares = float(_txt(t, "transactionAmounts/transactionShares") or 0)
            price = float(_txt(t, "transactionAmounts/transactionPricePerShare") or 0)
        except ValueError:
            continue
        for o in owners[:1]:
            out.append({"date": _txt(t, "transactionDate"), "code": code, "shares": shares, "price": price,
                        "value": shares * price, "name": o["name"], "title": o["title"], "plan": plan})
    return out


def form4_url(cik: int, f: dict) -> str:
    doc = f.get("primaryDocument") or ""
    if "/" in doc and doc.split("/", 1)[0].lower().startswith("xsl"):
        doc = doc.split("/", 1)[1]                 # the raw XML sits next to the rendered page
    return doc_url(cik, f["accessionNumber"], doc)


def insider_summary(trades: list[dict]) -> dict:
    buys = [t for t in trades if t["code"] == "P"]
    sells = [t for t in trades if t["code"] == "S"]
    buyers = {t["name"] for t in buys}
    buy_value = sum(t["value"] for t in buys)
    return {
        "buy_value": round(buy_value, 2), "buyers": len(buyers),
        "sell_value": round(sum(t["value"] for t in sells), 2), "sellers": len({t["name"] for t in sells}),
        "planned_sell_value": round(sum(t["value"] for t in sells if t["plan"]), 2),
        "cluster_buy": len(buyers) >= 2 and buy_value >= 50_000,
        "big_buy": any(t["value"] >= 100_000 for t in buys),
        "trades": sorted(trades, key=lambda t: t["date"] or "", reverse=True)[:12],
    }


def insiders(sec, cik: int, filings: list[dict], today: date, days: int = 180, limit: int = 30) -> dict:
    since = (today - timedelta(days=days)).isoformat()
    trades = []
    recent = [f for f in filings if f.get("form") == "4" and (f.get("filingDate") or "") >= since][:limit]
    for f in recent:
        try:
            xml = sec.text(form4_url(cik, f), f"f4_{f['accessionNumber']}")
        except Exception:   # one unreadable filing shouldn't stop the review
            continue
        trades.extend(parse_form4(xml))
    out = insider_summary(trades)
    out["filings_read"] = len(recent)
    return out


# ---- accounts ------------------------------------------------------------------------------------------

def _annual_pair(f: Fundamentals, key: str) -> tuple[float | None, float | None, str | None, str | None]:
    a = f.annual(key)
    if len(a) < 2:
        return None, None, None, None
    (e0, v0), (e1, v1) = a[-2], a[-1]
    return v0, v1, e0, e1


def accounting_flags(f: Fundamentals) -> dict:
    """Accruals (profit running ahead of cash), dilution, and the Beneish M-score for earnings manipulation."""
    out: dict = {"accruals": None, "dilution": None, "beneish": None, "flags": []}
    s0, s1, e0, e1 = _annual_pair(f, "revenue")
    ni = dict(f.annual("net_income"))
    ocf = dict(f.annual("ocf"))
    if e1 and e1 in ni and e1 in ocf:
        ta1, ta0 = f.instant_at("total_assets", e1, 40), f.instant_at("total_assets", e0, 40) if e0 else None
        avg = mean([x for x in (ta0, ta1) if x]) if (ta0 or ta1) else None
        if avg:
            out["accruals"] = (ni[e1] - ocf[e1]) / avg
            if out["accruals"] > 0.10:
                out["flags"].append(f"Profit is running well ahead of cash (accruals {out['accruals']:.0%} of assets)")
    sh0, sh1, _, _ = _annual_pair(f, "diluted_shares_avg")
    if sh0 and sh1:
        out["dilution"] = sh1 / sh0 - 1
        if out["dilution"] > 0.05:
            out["flags"].append(f"Share count up {out['dilution']:.0%} in a year: owners are being diluted")
    if s0 and s1 and e0 and e1 and s0 > 0 and s1 > 0:
        m = _beneish(f, s0, s1, e0, e1, ni.get(e1), ocf.get(e1))
        out["beneish"] = m
        if m is not None and m > -1.78:
            out["flags"].append(f"Beneish M-score {m:.2f} is above -1.78: the accounts have some patterns seen "
                                "before earnings manipulation. Read the filings closely")
    return out


def _beneish(f: Fundamentals, s0, s1, e0, e1, ni1, ocf1) -> float | None:
    def at(key, when):
        return f.instant_at(key, when, 40)

    def dur(key):
        d = dict(f.annual(key))
        return d.get(e0), d.get(e1)

    ta0, ta1 = at("total_assets", e0), at("total_assets", e1)
    if not ta0 or not ta1 or ni1 is None or ocf1 is None:
        return None
    known = 0

    def ratio(fn):
        nonlocal known
        try:
            x = fn()
        except (TypeError, ZeroDivisionError):
            return 1.0
        if x is None or not math.isfinite(x) or x <= 0:
            return 1.0
        known += 1
        return x

    rec0, rec1 = at("receivables", e0), at("receivables", e1)
    gp0, gp1 = dur("gross_profit")
    ca0, ca1 = at("current_assets", e0), at("current_assets", e1)
    pp0, pp1 = at("ppe_net", e0), at("ppe_net", e1)
    dp0, dp1 = dur("d_and_a")
    sg0, sg1 = dur("sga")
    cl0, cl1 = at("current_liabilities", e0), at("current_liabilities", e1)
    ld0, ld1 = at("debt_noncurrent", e0) or 0.0, at("debt_noncurrent", e1) or 0.0
    dsri = ratio(lambda: (rec1 / s1) / (rec0 / s0))
    gmi = ratio(lambda: (gp0 / s0) / (gp1 / s1))
    aqi = ratio(lambda: (1 - (ca1 + pp1) / ta1) / (1 - (ca0 + pp0) / ta0))
    sgi = s1 / s0
    depi = ratio(lambda: (dp0 / (dp0 + pp0)) / (dp1 / (dp1 + pp1)))
    sgai = ratio(lambda: (sg1 / s1) / (sg0 / s0))
    lvgi = ratio(lambda: ((cl1 + ld1) / ta1) / ((cl0 + ld0) / ta0))
    tata = (ni1 - ocf1) / ta1
    if known < 3:
        return None
    return (-4.84 + 0.920 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi + 0.115 * depi
            - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi)


# ---- price trend ---------------------------------------------------------------------------------------

def trend(closes: list[tuple[str, float]], bench: list[tuple[str, float]] | None = None) -> dict | None:
    """Returns, momentum, volatility, drawdown and beta from daily (date, adjusted close) pairs, oldest first."""
    if len(closes) < 60:
        return None
    px = [c for _, c in closes]
    last = px[-1]

    def back(n):
        return px[-1 - n] if len(px) > n else px[0]

    r = {f"ret_{k}": last / back(n) - 1 for k, n in (("1m", 21), ("3m", 63), ("6m", 126), ("12m", 252))}
    r["momentum_12_1"] = back(21) / back(252) - 1           # skip the last month: short-term moves reverse
    hi, lo = max(px[-252:]), min(px[-252:])
    r["off_high"] = last / hi - 1
    r["range_pos"] = (last - lo) / (hi - lo) if hi > lo else None
    rets = [math.log(b / a) for a, b in zip(px[-253:-1], px[-252:]) if a > 0 and b > 0]
    r["volatility"] = pstdev(rets) * math.sqrt(252) if len(rets) > 20 else None
    peak, dd = px[-252:][0], 0.0
    for c in px[-252:]:
        peak = max(peak, c)
        dd = min(dd, c / peak - 1)
    r["max_drawdown"] = dd
    r["beta"] = None
    if bench:
        b = dict(bench)
        pairs = [(c, b[d]) for d, c in closes[-253:] if d in b]
        if len(pairs) > 60:
            xs = [math.log(y1 / y0) for (_, y0), (_, y1) in zip(pairs, pairs[1:])]
            ys = [math.log(x1 / x0) for (x0, _), (x1, _) in zip(pairs, pairs[1:])]
            mx, my = mean(xs), mean(ys)
            var = sum((x - mx) ** 2 for x in xs)
            if var > 0:
                r["beta"] = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var
    r["falling_knife"] = r["ret_3m"] < -0.30 and r["ret_1m"] < -0.10
    # trend gate (value + momentum, Asness, Moskowitz & Pedersen 2013): still falling = below the 200-day
    # average with negative 12-1 month momentum; turned = either one has recovered. A bounce back above
    # the 50-day average alone is not a turn.
    r["ma50"] = mean(px[-50:]) if len(px) >= 50 else None
    r["ma200"] = mean(px[-200:]) if len(px) >= 200 else None
    mom = r.get("momentum_12_1")
    if r["ma200"] is None or mom is None:
        r["downtrend"] = r["turned"] = None
    else:
        r["downtrend"] = last < r["ma200"] and mom < 0
        r["turned"] = not r["downtrend"]
    r["weekly"] = [[d, round(c, 4)] for d, c in closes[-260::5]]
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}
