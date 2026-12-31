"""Works out what's normal in each industry and saves it to data/industries.json.

Run it from the project folder: python -m scripts.update_industries

It covers companies on US exchanges worth over $300 million. Asking Yahoo about each one would
take thousands of downloads, so this uses Yahoo's stock screener instead: "which companies have
a profit margin between 2% and 3%?" gives the margin of a whole group of companies at once.
"""

import json
import re
import sys
import time
from collections import defaultdict

import numpy as np
import pandas as pd
import yfinance as yf
from yfinance.const import SECTOR_INDUSTY_MAPPING

from src.data import is_preferred
from src.industries import INDUSTRIES_FILE, METRICS, industry_name

BIG = 1e9  # compare with companies worth over $1 billion...
SMALL = 3e8  # ...or over $300 million, in industries with too few of those
MIN_COMPANIES = 8  # with fewer than this, one odd company moves the numbers too much
NOT_BUSINESSES = {"Shell Companies"}  # empty companies set up to buy another one later
PAGE = 250  # the most the screener sends at once

# The screener's name for each metric, and the ranges to ask about, in percent. The steps are
# small near zero because in some industries, like grocery stores, every margin is under 6%.
STEPS = [-1e9, -50, -20, -10, -5, -2, *np.arange(0, 6, 0.25), *np.arange(6, 30, 1), *np.arange(30, 61, 3), 80, 100, 1e9]
SCREENER_FIELDS = {
    "profit_margin": "netincomemargin.lasttwelvemonths",
    "return_on_equity": "returnonequity.lasttwelvemonths",
}


def screen(*filters) -> list[dict]:
    """Every company that fits the filters."""
    query = yf.EquityQuery("and", [
        yf.EquityQuery("eq", ["region", "us"]),
        yf.EquityQuery("is-in", ["exchange", "NMS", "NYQ", "NGM", "ASE"]),
        yf.EquityQuery("gte", ["intradaymarketcap", SMALL]),
        *filters,
    ])
    found = []
    while True:
        for attempt in range(4):
            try:
                page = yf.screen(query, size=PAGE, offset=len(found), sortField="intradaymarketcap")
                break
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(5 * (attempt + 1))
        found += page["quotes"]
        if not page["quotes"] or len(found) >= page["total"]:
            return found


def collect() -> pd.DataFrame:
    """One row per company: its sector, industry and metrics."""
    companies = defaultdict(dict)
    for sector, industries in SECTOR_INDUSTY_MAPPING.items():
        for industry in sorted(industries - NOT_BUSINESSES):
            for quote in screen(yf.EquityQuery("eq", ["industry", industry])):
                if is_preferred(quote["symbol"]):
                    continue
                companies[quote["symbol"]] = {
                    "name": quote.get("longName"), "sector": sector, "industry": industry_name(industry),
                    "market_cap": quote.get("marketCap") or 0,
                    "trailing_pe": quote.get("trailingPE"), "forward_pe": quote.get("forwardPE"),
                }
    for metric, field in SCREENER_FIELDS.items():
        for low, high in zip(STEPS, STEPS[1:], strict=False):
            middle = low if high == 1e9 else high if low == -1e9 else (low + high) / 2
            in_range = [yf.EquityQuery("gte", [field, float(low)]), yf.EquityQuery("lt", [field, float(high)])]
            for quote in screen(*in_range):
                if quote["symbol"] in companies:
                    companies[quote["symbol"]][metric] = middle / 100
    table = pd.DataFrame.from_dict(companies, orient="index")
    # Google and others have two kinds of shares. Count each company once.
    return table[table["name"].isna() | ~table["name"].duplicated()]


def spread(values: pd.Series, is_price: bool) -> list[float] | None:
    """The lowest value, the 10th, 20th... 90th percentile, and the highest. None with too few companies.

    A price ratio only means something for a company with profits, so the rest are left out.
    """
    values = pd.to_numeric(values, errors="coerce").dropna()
    if is_price:
        values = values[values > 0]
    if len(values) < MIN_COMPANIES:
        return None
    return [float(f"{v:.3g}") for v in values.quantile(np.linspace(0, 1, 11))]


def summarize(table: pd.DataFrame) -> dict:
    def group(rows):
        big = rows[rows["market_cap"] >= BIG]
        rows = big if len(big) >= MIN_COMPANIES else rows
        spreads = {m: spread(rows[m], is_price) for m, is_price in METRICS.items()}
        return {"companies": len(rows), **{m: s for m, s in spreads.items() if s}}

    return {
        "saved": f"{pd.Timestamp.now():%Y-%m-%d}",
        "sectors": {name: group(rows) for name, rows in table.groupby("sector")},
        "industries": {name: group(rows) for name, rows in table.groupby("industry") if len(rows) >= MIN_COMPANIES},
    }


def main() -> int:
    table = collect()
    if len(table) < 1500 or table[list(SCREENER_FIELDS)].notna().mean().min() < 0.8:
        print(f"Only got {len(table)} companies, or too little data on them. Nothing was saved.")
        return 1
    result = summarize(table)
    text = json.dumps(result, indent=1)
    text = re.sub(r"\[[^\]]*\]", lambda numbers: re.sub(r"\s+", " ", numbers[0]), text)  # each list on one line
    INDUSTRIES_FILE.write_text(text + "\n", encoding="utf-8")
    print(f"Saved {len(result['industries'])} industries and {len(result['sectors'])} sectors "
          f"from {len(table)} companies.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
