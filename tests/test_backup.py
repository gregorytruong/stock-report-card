"""Checks the saved copy of company data that's used when Yahoo won't send it."""

import json
import re
from pathlib import Path

import pandas as pd
import pytest

import src.backup as backup
import src.data as data
from scripts import update_backup
from src.data import MARKET_TICKER, is_fund
from src.presets import PRESETS

ROOT = Path(__file__).resolve().parents[1]
SAVED = json.loads(backup.BACKUP_FILE.read_text(encoding="utf-8"))


def test_every_suggested_stock_has_a_backup():
    suggested = {t for group in PRESETS.values() for t in group} | {MARKET_TICKER}
    assert suggested <= set(SAVED)
    for ticker, entry in SAVED.items():
        assert entry["info"]["quoteType"] and entry["info"]["longName"], ticker
        assert bool(entry["makeup"]) == is_fund(entry["info"]), ticker


def test_backup_keeps_every_field_the_app_reads():
    code = "".join((ROOT / f).read_text(encoding="utf-8") for f in ("app.py", "src/metrics.py", "src/data.py"))
    used = set(re.findall(r'info(?:\.get\(|\[)"(\w+)"', code)) - {"savedOn"}
    assert len(used) > 10
    assert used <= set(backup.INFO_FIELDS)


def test_old_or_missing_backups_are_not_used():
    saved = pd.Timestamp(SAVED["NVDA"]["saved"])
    assert backup.load_backup("NVDA", today=saved + pd.Timedelta(days=backup.MAX_BACKUP_AGE_DAYS)) == SAVED["NVDA"]
    assert backup.load_backup("NVDA", today=saved + pd.Timedelta(days=backup.MAX_BACKUP_AGE_DAYS + 1)) is None
    assert backup.load_backup("NOPE", today=saved) is None


@pytest.mark.parametrize("content", [None, "not json"])
def test_a_broken_backup_file_is_the_same_as_none(monkeypatch, tmp_path, content):
    file = tmp_path / "backup.json"
    if content:
        file.write_text(content)
    monkeypatch.setattr(backup, "BACKUP_FILE", file)
    assert backup.load_backup("NVDA") is None


def test_price_based_numbers_move_with_the_price():
    # Saved on a Saturday, so Friday's price of 100 counts. It's 150 now.
    prices = pd.Series([90.0, 100.0, 120.0, 150.0], index=pd.to_datetime(
        ["2026-01-01", "2026-01-02", "2026-01-05", "2026-01-06"]))
    info = {"trailingPE": 20.0, "marketCap": 1000, "forwardPE": "Infinity", "profitMargins": 0.2}
    assert backup.at_todays_price(info, prices, "2026-01-03") == {
        "trailingPE": pytest.approx(30), "marketCap": pytest.approx(1500), "forwardPE": "Infinity",
        "profitMargins": 0.2}
    assert backup.at_todays_price(info, prices, "2025-01-01") == info  # no price from back then


def test_update_keeps_the_old_copy_when_yahoo_refuses(monkeypatch, tmp_path, capsys):
    file = tmp_path / "backup.json"
    file.write_text(json.dumps({"AAA": {"saved": "2026-01-01", "info": {}, "makeup": None}}))

    def fake_info(ticker):
        if ticker == "AAA":
            raise ValueError("busy")
        return {"quoteType": "EQUITY", "longName": ticker, "unused": 1}

    monkeypatch.setattr(update_backup, "BACKUP_FILE", file)
    monkeypatch.setattr(update_backup, "PRESETS", {"Group": ["AAA", "BBB"]})
    monkeypatch.setattr(update_backup, "get_company_info", fake_info)
    assert update_backup.main() == 1
    result = json.loads(file.read_text())
    assert result["AAA"]["saved"] == "2026-01-01"
    assert result["BBB"]["info"] == {"quoteType": "EQUITY", "longName": "BBB"}
    assert "Saved 2 fresh, 1 failed" in capsys.readouterr().out


def test_yahoo_errors_are_explained_in_plain_words(monkeypatch):
    class Refused:
        def __init__(self, ticker):
            pass

        def __getattr__(self, name):
            raise RuntimeError("HTTP Error 401: Unauthorized")

    monkeypatch.setattr(data.yf, "Ticker", Refused)
    for load in (data.get_company_info, data.get_fund_makeup):
        with pytest.raises(ValueError, match="incomplete data for VFV.TO, probably because it's busy"):
            load("VFV.TO")
