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


def fake_funds(monkeypatch, funds):
    """funds: {ticker: (industry weights, [(ticker, name, weight), ...])}. Returns the tickers looked up."""
    looked_up = []

    class FakeTicker:
        def __init__(self, ticker):
            looked_up.append(ticker)
            if ticker in funds:
                sectors, rows = funds[ticker]
                table = None if rows is None else pd.DataFrame(
                    [{"Name": n, "Holding Percent": w} for _, n, w in rows], index=[t for t, _, _ in rows])
                self.funds_data = type("Fund", (), {"sector_weightings": sectors, "top_holdings": table})

        def __getattr__(self, name):
            raise data.YFDataException("No Fund data found.")

    monkeypatch.setattr(data.yf, "Ticker", FakeTicker)
    return looked_up


def test_fund_makeup_looks_inside_funds_of_funds(monkeypatch):
    # Like XEQT.TO: half in a fund that holds another fund, and the same company in two places.
    looked_up = fake_funds(monkeypatch, {
        "ALL": ({"technology": 0.3, "energy": 0.1}, [("A", "A ETF", 0.5), ("B", "B Index Fund", 0.5)]),
        "A": ({}, [("A2", "A2 ETF", 1.0)]),
        "A2": ({}, [("AAPL", "Apple Inc", 0.10), ("RY", "Royal Bank", 0.04)]),
        "B": ({}, [("AAPL", "Apple Inc", 0.20)]),
    })
    makeup = data.get_fund_makeup("ALL")
    assert makeup["biggest_sector"] == 0.3
    assert makeup["top_ten"] == pytest.approx(0.05 + 0.02 + 0.10)
    assert sorted(looked_up) == ["A", "A2", "ALL", "B"]


def test_fund_makeup_is_unknown_when_the_inner_fund_is(monkeypatch):
    fake_funds(monkeypatch, {"ALL": ({"technology": 0.3}, [("X", "X ETF", 0.6), ("AAPL", "Apple Inc", 0.4)])})
    assert data.get_fund_makeup("ALL") == {"biggest_sector": 0.3, "top_ten": None}


def test_bond_fund_makeup_is_unknown(monkeypatch):
    fake_funds(monkeypatch, {"BOND": ({}, [])})
    assert data.get_fund_makeup("BOND") == {"biggest_sector": None, "top_ten": None}


def test_incomplete_fund_data_is_an_error(monkeypatch):
    fake_funds(monkeypatch, {"FUND": ({}, None)})
    with pytest.raises(ValueError, match="incomplete data for FUND"):
        data.get_fund_makeup("FUND")


def test_a_fund_that_holds_itself_does_not_loop_forever(monkeypatch):
    fake_funds(monkeypatch, {"LOOP": ({}, [("LOOP", "Loop ETF", 1.0)])})
    assert data.get_fund_makeup("LOOP")["top_ten"] is None


@pytest.mark.parametrize("ticker, early", [
    ("7203.T", True), ("0700.HK", True), ("SHEL.L", True), ("sap.de", True),
    ("AAPL", False), ("BRK-B", False), ("^GSPC", False), ("RY.TO", False), ("NVDA.NE", False),
])
def test_which_exchanges_close_before_new_york(ticker, early):
    assert data.closes_before_new_york(ticker) is early


def test_a_name_opens_the_main_listing_instead_of_over_the_counter_shares():
    def match(symbol, name, exchange):
        return {"symbol": symbol, "name": name, "exchange": exchange}

    rolls = [match("RYCEY", "Rolls-Royce Holdings plc", "OQX"), match("RYCEF", "Rolls-Royce Holdings plc", "OQX"),
             match("RR.L", "Rolls-Royce Holdings plc", "London"), match("RRU.DE", "Rolls-Royce Holdings plc", "XETRA")]
    assert [m["symbol"] for m in data.rank_matches("rolls royce", rolls)] == ["RR.L", "RYCEY", "RYCEF", "RRU.DE"]
    assert data.rank_matches("RYCEY", rolls)[0]["symbol"] == "RYCEY"  # someone who types the ticker wants it
    toyota = [match("TM", "Toyota Motor Corporation", "NYSE"), match("7203.T", "Toyota Motor Corporation", "Tokyo")]
    assert data.rank_matches("toyota", toyota)[0]["symbol"] == "TM"
    alone = [match("TINY", "Tiny Mining Corp", "OTC Markets"), match("BIG.L", "Big Mining plc", "London")]
    assert data.rank_matches("tiny mining", alone)[0]["symbol"] == "TINY"
    assert data.rank_matches("no such company", []) == []
