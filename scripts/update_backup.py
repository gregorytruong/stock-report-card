"""Saves a fresh copy of company data to data/backup.json, for when Yahoo refuses to send it.

It covers the suggested stocks and funds, and the 500 biggest companies on US exchanges.
Run it from the project folder: python -m scripts.update_backup
If Yahoo won't send a stock, the copy that's already saved is kept. Run it again later to get
the rest: stocks that were already saved today are skipped.
"""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import yfinance as yf

from src.backup import BACKUP_FILE, make_entry
from src.data import MARKET_TICKER, get_company_info, get_fund_makeup, is_fund, is_preferred
from src.presets import PRESETS

HOW_MANY = 500
TRIES = 3
WAIT = 60  # seconds before trying again, so Yahoo gets a break


def biggest_companies() -> list[str]:
    """Leaves out preferred shares like JPM-PC: they pay fixed dividends, a bit like a bond."""
    query = yf.EquityQuery("and", [
        yf.EquityQuery("eq", ["region", "us"]),
        yf.EquityQuery("is-in", ["exchange", "NMS", "NYQ", "NGM", "ASE"]),
    ])
    tickers, offset = [], 0
    while len(tickers) < HOW_MANY:
        page = yf.screen(query, size=250, offset=offset, sortField="intradaymarketcap", sortAsc=False)["quotes"]
        if not page:
            break
        offset += len(page)
        tickers += [quote["symbol"] for quote in page if not is_preferred(quote["symbol"])]
    return tickers[:HOW_MANY]


def download(ticker: str) -> dict | None:
    """A fresh entry, or None if Yahoo wouldn't send it."""
    try:
        info = get_company_info(ticker)
        return make_entry(info, get_fund_makeup(ticker) if is_fund(info) else None, pd.Timestamp.now())
    except ValueError:
        return None


def main() -> int:
    old = json.loads(BACKUP_FILE.read_text(encoding="utf-8")) if BACKUP_FILE.exists() else {}
    suggested = {MARKET_TICKER, *(t for group in PRESETS.values() for t in group)}
    wanted = sorted(suggested | set(biggest_companies()))
    today = f"{pd.Timestamp.now():%Y-%m-%d}"
    fresh = {t: old[t] for t in wanted if t in old and old[t]["saved"] == today}
    missing = [t for t in wanted if t not in fresh]
    for attempt in range(TRIES if missing else 0):
        if attempt:
            time.sleep(WAIT)
        with ThreadPoolExecutor(2) as pool:
            fresh.update({t: entry for t, entry in zip(missing, pool.map(download, missing), strict=True) if entry})
        missing = [t for t in wanted if t not in fresh]
        if not missing:
            break
    kept = {t: old[t] for t in missing if t in old}
    # One line per stock, so it's easy to see what changed.
    lines = [f"{json.dumps(ticker)}: {json.dumps(entry, ensure_ascii=False)}"
             for ticker, entry in sorted({**fresh, **kept}.items())]
    BACKUP_FILE.parent.mkdir(exist_ok=True)
    BACKUP_FILE.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
    print(f"Saved {len(fresh)} fresh and kept {len(kept)} old. No copy of {len(missing) - len(kept)}.")
    if missing:
        print("Yahoo didn't send:", ", ".join(missing))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
