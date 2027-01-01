"""A saved copy of the company data for the suggested stocks, the 500 biggest US-listed
companies and about 200 big overseas ones, for when Yahoo won't send it.

The copy is data/backup.json. To save a fresh one: python -m scripts.update_backup
"""

import json
from pathlib import Path

import pandas as pd

BACKUP_FILE = Path(__file__).resolve().parents[1] / "data" / "backup.json"
# A copy this old has missed at least one earnings report, so no grade is better than that grade.
MAX_BACKUP_AGE_DAYS = 120

# The parts of Yahoo's company data that the app uses.
INFO_FIELDS = (
    "quoteType", "longName", "shortName", "sector", "industry", "currency", "financialCurrency",
    "marketCap", "totalRevenue", "netIncomeToCommon", "revenueGrowth", "earningsGrowth",
    "profitMargins", "returnOnEquity", "trailingPE", "trailingEps", "forwardPE",
    "priceToSalesTrailing12Months", "fundFamily", "totalAssets", "netExpenseRatio",
)
# These go up and down with the stock price.
PRICE_FIELDS = ("marketCap", "trailingPE", "forwardPE", "priceToSalesTrailing12Months")


def make_entry(info: dict, makeup: dict | None, today: pd.Timestamp) -> dict:
    """What the backup keeps for one stock or fund. makeup is None for stocks."""
    return {"saved": f"{today:%Y-%m-%d}", "info": {f: info[f] for f in INFO_FIELDS if info.get(f) is not None},
            "makeup": makeup}


def load_backup(ticker: str, today: pd.Timestamp | None = None) -> dict | None:
    """The saved entry for a ticker, or None if there isn't one or it's too old to trust."""
    try:
        entry = json.loads(BACKUP_FILE.read_text(encoding="utf-8")).get(ticker)
    except (OSError, ValueError):
        return None
    today = today or pd.Timestamp.now()
    if entry is None or (today - pd.Timestamp(entry["saved"])).days > MAX_BACKUP_AGE_DAYS:
        return None
    return entry


def at_todays_price(info: dict, prices: pd.Series, saved: str) -> dict:
    """Move the numbers that depend on the stock price from the day they were saved to today.

    If the stock doubled since then, so did its P/E. prices are adjusted for splits, so a
    split doesn't count as a price change.
    """
    then = prices.asof(pd.Timestamp(saved))
    if pd.isna(then):
        return info
    change = prices.iloc[-1] / then
    return {k: v * change if k in PRICE_FIELDS and isinstance(v, (int, float)) else v for k, v in info.items()}
