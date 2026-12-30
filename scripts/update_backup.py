"""Saves a fresh copy of the suggested stocks' company data to data/backup.json.

Run it from the project folder: python -m scripts.update_backup
If Yahoo won't send a stock, the copy that's already saved is kept.
"""

import json
import sys

import pandas as pd

from src.backup import BACKUP_FILE, make_entry
from src.data import MARKET_TICKER, get_company_info, get_fund_makeup, is_fund
from src.presets import PRESETS


def main() -> int:
    old = json.loads(BACKUP_FILE.read_text(encoding="utf-8")) if BACKUP_FILE.exists() else {}
    new, failed = {}, []
    for ticker in sorted({MARKET_TICKER, *(t for group in PRESETS.values() for t in group)}):
        try:
            info = get_company_info(ticker)
            new[ticker] = make_entry(info, get_fund_makeup(ticker) if is_fund(info) else None, pd.Timestamp.now())
        except ValueError as error:
            failed.append(ticker)
            print(error)
            if ticker in old:
                new[ticker] = old[ticker]
    BACKUP_FILE.parent.mkdir(exist_ok=True)
    BACKUP_FILE.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved {len(new) - len([t for t in failed if t in old])} fresh, {len(failed)} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
