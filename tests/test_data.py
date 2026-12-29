"""Checks how data from Yahoo is cleaned up, using fake Yahoo replies."""

import pandas as pd
import pytest

import src.data as data


def fake_ticker(monkeypatch, info=None, closes=None):
    class FakeTicker:
        def __init__(self, ticker):
            self.info = info

        def history(self, **kwargs):
            if closes is None:
                return pd.DataFrame()
            days = pd.bdate_range("2026-01-05", periods=len(closes), tz="Europe/London")
            return pd.DataFrame({"Close": closes}, index=days)

    monkeypatch.setattr(data.yf, "Ticker", FakeTicker)


@pytest.mark.parametrize("info", [None, {}, {"quoteType": "EQUITY", "trailingPE": 15.2}])
def test_incomplete_company_data_is_an_error(monkeypatch, info):
    fake_ticker(monkeypatch, info=info)
    with pytest.raises(ValueError, match="incomplete data for NVDA"):
        data.get_company_info("NVDA")


@pytest.mark.parametrize("info", [{"quoteType": "ETF"}, {"quoteType": "EQUITY", "sector": "Energy"}])
def test_funds_and_companies_with_few_numbers_still_load(monkeypatch, info):
    fake_ticker(monkeypatch, info=info)
    assert data.get_company_info("X") == info


def test_exchange_rates_use_the_next_row(monkeypatch):
    fake_ticker(monkeypatch, closes=[1.30, 1.31, 1.32])
    assert list(data.get_usd_rates("CAD")) == [1.31, 1.32, 1.32]


def test_one_day_exchange_rate_typo_is_removed(monkeypatch):
    fake_ticker(monkeypatch, closes=[18.0, 18.1, 14.0, 18.1, 18.2])
    assert data.get_usd_rates("ZAR").min() >= 18.0


def test_missing_exchange_rate_is_a_clear_error(monkeypatch):
    fake_ticker(monkeypatch)
    with pytest.raises(ValueError, match="No exchange rate found for XYZ"):
        data.get_usd_rates("XYZ")


def test_main_currency():
    assert [data.main_currency(c) for c in ("GBp", "CAD", "USD", None)] == ["GBP", "CAD", "USD", "USD"]
