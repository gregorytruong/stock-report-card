"""Checks the saved copy of company data that's used when Yahoo won't send it."""

import json
import re
from pathlib import Path

import pandas as pd
import pytest

import src.backup as backup
import src.data as data
from scripts import update_backup
from src.data import MARKET_TICKER, is_fund, is_preferred
from src.grading import build_report_card
from src.industries import find_peers
from src.metrics import collect_metrics
from src.overseas import OVERSEAS
from src.presets import PRESETS

PRICES = pd.Series([100.0, 110.0, 105.0, 120.0], index=pd.bdate_range("2026-12-01", periods=4))
ROOT = Path(__file__).resolve().parents[1]
SAVED = json.loads(backup.BACKUP_FILE.read_text(encoding="utf-8"))


def test_backup_covers_the_biggest_companies():
    assert len(SAVED) >= 500
    assert {"KR", "COST", "JPM", "DIS", "NFLX", "V", "BRK-B"} <= set(SAVED)
    assert not [t for t in SAVED if is_preferred(t)]


def test_overseas_companies_have_a_backup_in_their_own_currency():
    """A wrong currency would mean the ticker is a foreign company's second listing."""
    currencies = {"TO": "CAD", "T": "JPY", "L": "GBp", "HK": "HKD", "AX": "AUD", "SW": "CHF", "NS": "INR",
                  "KS": "KRW", "TW": "TWD", "ST": "SEK", "CO": "DKK"}
    exceptions = {"CPG.L": "USD"}  # Compass really is priced in dollars
    assert len(OVERSEAS) == len(set(OVERSEAS)) >= 200
    for ticker in OVERSEAS:
        info = SAVED[ticker]["info"]
        currency = exceptions.get(ticker) or currencies.get(ticker.rpartition(".")[2], "EUR")
        assert info["currency"] == currency, ticker
        assert info["quoteType"] == "EQUITY" and info.get("sector"), ticker
        card = build_report_card(collect_metrics(info, PRICES, PRICES), peers=find_peers(info))
        assert card["overall_grade"] and card["peers"], ticker


def test_every_suggested_stock_has_a_backup():
    suggested = {t for group in PRESETS.values() for t in group} | {MARKET_TICKER}
    assert suggested <= set(SAVED)
    for ticker, entry in SAVED.items():
        info = entry["info"]
        assert info["quoteType"] and (info.get("longName") or info.get("shortName")), ticker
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


def test_update_keeps_old_copies_and_tries_again(monkeypatch, tmp_path, capsys):
    """AAA never works, BBB works the second time, CCC works, DDD was saved this week, OLD isn't wanted."""
    today, yesterday, eight_days_ago = (f"{pd.Timestamp.now() - pd.Timedelta(days=d):%Y-%m-%d}" for d in (0, 1, 8))
    file = tmp_path / "backup.json"
    saved_on = {"AAA": "2026-01-01", "CCC": eight_days_ago, "DDD": yesterday, "OLD": today}
    file.write_text(json.dumps({t: {"saved": day, "info": {}, "makeup": None} for t, day in saved_on.items()}))
    asked = []

    def fake_info(ticker):
        asked.append(ticker)
        if ticker == "AAA" or (ticker == "BBB" and asked.count("BBB") == 1):
            raise ValueError("busy")
        return {"quoteType": "EQUITY", "longName": ticker, "unused": 1}

    monkeypatch.setattr(update_backup, "BACKUP_FILE", file)
    monkeypatch.setattr(update_backup, "MARKET_TICKER", "DDD")
    monkeypatch.setattr(update_backup, "PRESETS", {"Group": ["AAA", "BBB"]})
    monkeypatch.setattr(update_backup, "biggest_companies", lambda: ["BBB", "CCC"])
    monkeypatch.setattr(update_backup, "OVERSEAS", ["NEW"])
    monkeypatch.setattr(update_backup, "get_company_info", fake_info)
    monkeypatch.setattr(update_backup, "WAIT", 0)
    assert update_backup.main() == 1
    result = json.loads(file.read_text())
    assert set(result) == {"AAA", "BBB", "CCC", "DDD", "NEW"}
    assert result["AAA"]["saved"] == "2026-01-01" and result["BBB"]["saved"] == today
    assert result["CCC"]["info"] == {"quoteType": "EQUITY", "longName": "CCC"}
    assert "DDD" not in asked and asked.count("CCC") == 1
    assert "Saved 4 fresh and kept 1 old" in capsys.readouterr().out


def test_update_waits_when_yahoo_refuses_the_list_of_companies(monkeypatch, tmp_path, capsys):
    file = tmp_path / "backup.json"
    file.write_text("{}")
    tries = []

    def refuse():
        tries.append(1)
        raise RuntimeError("HTTP Error 401")

    monkeypatch.setattr(update_backup, "BACKUP_FILE", file)
    monkeypatch.setattr(update_backup, "biggest_companies", refuse)
    monkeypatch.setattr(update_backup, "WAIT", 0)
    assert update_backup.main() == 1
    assert len(tries) == update_backup.TRIES and file.read_text() == "{}"
    assert "Nothing was changed" in capsys.readouterr().out


def test_biggest_companies_leaves_out_preferred_shares(monkeypatch):
    symbols = ["JPM", "JPM-PC", "BRK-B", "WFC-P", *[f"T{n}" for n in range(300)]]

    def fake_screen(query, size, offset, **sorting):
        return {"quotes": [{"symbol": s} for s in symbols[offset:offset + size]]}

    monkeypatch.setattr(update_backup.yf, "screen", fake_screen)
    found = update_backup.biggest_companies()
    assert found[:3] == ["JPM", "BRK-B", "T0"] and len(found) == 302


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
