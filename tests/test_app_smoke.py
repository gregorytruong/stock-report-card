"""Runs the real app.py end to end with made-up market data and checks nothing crashes.

These tests click through every page the way a visitor would: different kinds of
stocks (normal, money-losing, a fund, non-US, delisted, unknown), the Compare page
and the Methodology page. Yahoo Finance is replaced with fake data, so they run
offline and give the same result every time.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import src.data as data

APP = str(Path(__file__).resolve().parents[1] / "app.py")
TODAY = pd.Timestamp.now().normalize()

COMPANIES = {
    "AAPL": {"longName": "Apple Inc.", "shortName": "Apple", "sector": "Technology",
             "industry": "Consumer Electronics", "currency": "USD", "marketCap": 3.4e12,
             "revenueGrowth": 0.06, "earningsGrowth": 0.1, "profitMargins": 0.25,
             "returnOnEquity": 1.5, "trailingPE": 33.0, "forwardPE": 29.0,
             "priceToSalesTrailing12Months": 8.7},
    # Losing money: Yahoo leaves trailingPE blank and EPS is negative.
    "LOSS": {"longName": "Losing Money Corp", "sector": "Consumer Cyclical", "currency": "USD",
             "marketCap": 2e9, "revenueGrowth": -0.2, "earningsGrowth": -0.9, "profitMargins": -0.3,
             "returnOnEquity": -0.4, "trailingPE": None, "trailingEps": -2.1, "forwardPE": -15.0},
    # A fund: no sector, no company fundamentals at all.
    "SPYX": {"longName": "Some Index Fund", "currency": "USD", "quoteType": "ETF", "netExpenseRatio": 0.09,
             "fundFamily": "Some Family", "totalAssets": 5e9},
    # A bond fund: Yahoo doesn't list companies or industries.
    "BONDX": {"longName": "Some Bond Fund", "currency": "USD", "quoteType": "ETF", "netExpenseRatio": 0.09},
    # Non-US stock priced in Canadian dollars.
    "ATZ.TO": {"longName": "Aritzia Inc.", "sector": "Consumer Cyclical", "industry": "Apparel Retail",
               "currency": "CAD", "marketCap": 6e9, "revenueGrowth": 0.1, "profitMargins": 0.05,
               "trailingPE": 45.0},
    "NVDA": {"longName": "NVIDIA Corporation", "sector": "Technology", "industry": "Semiconductors",
             "currency": "USD", "marketCap": 4e12, "revenueGrowth": 0.6, "profitMargins": 0.5, "trailingPE": 50.0},
    # Trades in US dollars but reports sales in Taiwan dollars.
    "TSM": {"longName": "TSMC", "currency": "USD", "financialCurrency": "TWD", "marketCap": 1.8e12,
            "totalRevenue": 4.8e12, "priceToSalesTrailing12Months": 0.375, "profitMargins": 0.4},
    # Priced in pence, with the market cap in pounds.
    "SHEL.L": {"longName": "Shell plc", "currency": "GBp", "marketCap": 2.1e11, "profitMargins": 0.1},
    # A Canadian S&P 500 fund: SPY's price converted to Canadian dollars.
    "VFV.TO": {"longName": "S&P 500 Fund", "currency": "CAD", "quoteType": "ETF", "netExpenseRatio": 0.09},
    # A London fund that copies the S&P 500, but a day later.
    "LATE.L": {"longName": "Day Late Fund", "currency": "GBP", "quoteType": "ETF", "netExpenseRatio": 0.09},
    # Listed only a year ago.
    "NEWCO": {"longName": "New Company", "currency": "USD", "profitMargins": 0.1},
    # Yahoo sometimes returns keys with empty values.
    "BLANK": {"longName": None, "shortName": None, "currency": None, "sector": None},
}


def fake_history(ticker, period="5y"):
    days = {"1y": 252, "3y": 756, "5y": 1260, "10y": 2520}[period]
    if ticker == "NOPE":
        raise ValueError(f"No price data found for '{ticker}'. Try searching by company name.")
    if ticker == "VFV.TO":
        spy = fake_history("SPY", period)
        return (spy * fake_usd_rates("CAD").reindex(spy.index)).rename(ticker)
    if ticker == "LATE.L":
        return fake_history("SPY", period).shift(1).dropna().rename(ticker)
    if ticker == "NEWCO":
        days = min(days, 300)
    end = TODAY - pd.Timedelta(days=200) if ticker == "GONE" else TODAY  # GONE stopped trading
    rng = np.random.default_rng(sum(map(ord, ticker)))
    prices = pd.Series(100 * np.cumprod(1 + rng.normal(0.0004, 0.015, days)),
                       index=pd.bdate_range(end=end, periods=days), name=ticker)
    data.validate_prices(prices, ticker)
    return prices


def fake_usd_rates(currency, period="5y"):
    """The Canadian dollar slowly loses value; pounds and Taiwan dollars don't move."""
    days = pd.bdate_range(end=TODAY, periods=2600)
    start, end = {"CAD": (1.2, 1.5), "GBP": (0.8, 0.8), "TWD": (32.0, 32.0)}[currency]
    return pd.Series(np.linspace(start, end, len(days)), index=days)


@pytest.fixture(autouse=True)
def fake_yahoo(monkeypatch):
    monkeypatch.setattr(data, "get_price_history", fake_history)
    monkeypatch.setattr(data, "get_usd_rates", fake_usd_rates)
    monkeypatch.setattr(data, "get_company_info", lambda t: dict(COMPANIES.get(t, {})))
    monkeypatch.setattr(data, "get_fund_makeup", lambda t: {"biggest_sector": None, "top_ten": None}
                        if t == "BONDX" else {"biggest_sector": 0.36, "top_ten": 0.37})
    monkeypatch.setattr(data, "search_tickers", lambda q, limit=8: [])
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def run_app(**query) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    for key, value in query.items():
        at.query_params[key] = value
    return at.run()


def unescape(text):
    """Undo the app's Markdown escaping, so tests can check the words a visitor sees."""
    return re.sub(r"\\(.)", r"\1", text)


def errors(at):
    return [unescape(e.value) for e in at.error]


@pytest.mark.parametrize("ticker", ["AAPL", "LOSS", "SPYX", "BONDX", "ATZ.TO", "BLANK"])
@pytest.mark.parametrize("period", ["1Y", "5Y", "10Y"])
def test_report_card_loads(ticker, period):
    at = run_app(q=ticker, period=period)
    assert not at.exception, at.exception
    assert not errors(at)
    assert at.query_params["q"] == [ticker] or at.query_params["q"] == ticker


def test_delisted_stock_shows_a_clear_message():
    at = run_app(q="GONE")
    assert not at.exception
    assert any("hasn't traded since" in e for e in errors(at))


def test_unknown_ticker_shows_a_clear_message():
    at = run_app(q="NOPE")
    assert not at.exception
    assert any("No price data found" in e for e in errors(at))


def test_typing_a_new_search_reloads_the_card():
    at = run_app(q="AAPL")
    at.text_input(key="query").set_value("LOSS").run()
    assert not at.exception
    assert not errors(at)


def test_compare_page_ranks_stocks_and_skips_bad_ones():
    at = run_app(page="Compare")
    at.text_input(key="compare_input").set_value("AAPL, LOSS, SPYX, ATZ.TO, GONE, NOPE").run()
    assert not at.exception
    skipped = " ".join(w.value for w in at.warning)
    assert "GONE" in skipped and "NOPE" in skipped
    stocks, funds = at.dataframe[0].value, at.dataframe[1].value
    assert set(stocks["Ticker"]) == {"AAPL", "LOSS", "ATZ.TO"}
    assert list(stocks["Score"]) == sorted(stocks["Score"], reverse=True)  # best first
    assert list(funds["Ticker"]) == ["SPYX"]  # and SPY, the benchmark, isn't ranked


def test_compare_page_with_one_stock():
    at = run_app(page="Compare")
    at.text_input(key="compare_input").set_value("AAPL").run()
    assert not at.exception


def test_methodology_page():
    at = run_app(page="Methodology")
    assert not at.exception
    assert any("How the grading works" in h.value for h in at.header)


def test_markdown_in_the_url_is_shown_as_plain_text():
    at = run_app(q="[Log in again](https://evil.example)")
    assert not at.exception
    warning = at.warning[0].value
    assert "\\[Log in again\\]\\(https\\:\\/\\/evil\\.example\\)" in warning  # escaped, so no live link
    assert '"[Log in again](https://evil.example)"' in unescape(warning)  # and the visitor sees exactly what they typed


def test_bare_web_address_is_escaped():
    at = run_app(q="log in at www.evil.example")
    assert "www\\.evil\\.example" in at.warning[0].value


def test_theme_in_the_url_wins():
    at = run_app(q="AAPL", theme="light")
    assert not at.exception
    assert at.toggle[0].value is False  # the Dark mode switch is off in light mode


def test_compare_page_ranks_funds_apart_from_stocks():
    at = run_app(page="Compare")
    at.text_input(key="compare_input").set_value("SPYX, AAPL, BONDX").run()
    assert not at.exception
    stocks, funds = at.dataframe[0].value, at.dataframe[1].value
    assert list(stocks["Ticker"]) == ["AAPL"] and "Growth" in stocks and "Fees" not in stocks
    assert set(funds["Ticker"]) == {"SPYX", "BONDX"} and "Fees" in funds and "Growth" not in funds


def test_compare_page_ranks_spy_only_when_asked():
    at = run_app(page="Compare")
    at.text_input(key="compare_input").set_value("SPY, AAPL").run()
    assert "SPY" in " ".join(" ".join(d.value["Ticker"]) for d in at.dataframe)


def test_compare_page_when_every_ticker_is_bad():
    at = run_app(page="Compare")
    at.text_input(key="compare_input").set_value("NOPE").run()
    assert not at.exception


def test_fund_report_card_uses_fund_subjects():
    html = page_html(run_app(q="SPYX"))
    assert all(name in html for name in ("Fees", "Diversification", "Returns", "Risk"))
    assert "Profitability" not in html and "No overall score" not in html
    assert "Fund size" in html and "$5.00B" in html and "Some Family" in html


def test_bond_fund_gets_subject_grades_but_no_overall():
    html = page_html(run_app(q="BONDX"))
    assert "normal for bond and gold funds" in html and "No overall score" in html


def test_terms_and_privacy_page_loads():
    at = run_app(page="Terms & privacy")
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Nothing here is financial advice" in text
    assert "What the app collects" in text


def test_opens_on_a_watchlist_stock_with_its_note():
    at = run_app()
    assert not at.exception
    assert at.text_input(key="query").value == "NVDA"
    assert any("On the creator's list" in c.value for c in at.caption)


def test_methodology_explains_why_i_built_it():
    at = run_app(page="Methodology")
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "TFSA" in text and "Why these cutoffs" in text


@pytest.mark.parametrize("window", ["1M", "6M", "1Y", "Full period"])
def test_price_chart_range_buttons(window):
    at = run_app(q="AAPL")
    at.session_state["chart_range"] = window
    at.session_state["last_chart_range"] = window  # what clicking the button records
    at.run()
    assert not at.exception
    assert at.session_state["chart_range"] == window
    assert len(at.get("plotly_chart")) >= 2  # the price chart plus the performance charts


def test_top_tabs_switch_pages():
    at = run_app()
    at.session_state["page"] = "Methodology"
    at.run()
    assert not at.exception
    assert any("Why I built this" in h.value for h in at.header)


def test_chart_range_survives_visiting_another_page():
    at = run_app(q="AAPL")
    at.session_state["chart_range"] = "6M"
    at.session_state["last_chart_range"] = "6M"
    at.run()
    at.session_state["page"] = "Compare"
    at.run()
    at.session_state["page"] = "Report card"
    at.run()
    assert not at.exception
    assert at.session_state["chart_range"] == "6M"


def test_clicking_the_open_tab_or_period_again_keeps_it():
    at = run_app(page="Compare")
    assert at.session_state["last_page"] == "Compare"  # remembered from the link, not only from a click
    at.session_state["page"] = None  # what Streamlit stores when the open tab is clicked again
    at.session_state["period_label"] = None
    at.run()
    assert not at.exception
    assert any("Compare stocks" in h.value for h in at.header)
    assert at.query_params["period"] in ("5Y", ["5Y"])


def page_html(at):
    return " ".join(h.proto.body for h in at.get("html"))


def test_canadian_sp500_fund_matches_the_sp500():
    # It used to "beat" the index it tracks, because CAD returns were compared with USD ones.
    at = run_app(q="VFV.TO")
    assert not at.exception
    assert "+0.0% vs S&amp;P 500 in CAD" in page_html(at)


def test_compare_page_puts_every_stock_in_us_dollars():
    at = run_app(page="Compare")
    at.text_input(key="compare_input").set_value("VFV.TO").run()
    spy = fake_history("SPY")
    expected = (spy.iloc[-1] / spy.iloc[0]) ** (365.25 / (spy.index[-1] - spy.index[0]).days) - 1
    assert at.dataframe[0].value["Yearly return"].iloc[0] == pytest.approx(expected)


def test_price_to_sales_converts_the_sales_currency():
    table = run_app(q="TSM").dataframe[0].value.set_index("Metric")
    assert table.loc["Price-to-sales", "Value"] == "12.00"  # 1.8T / (4.8T / 32), not Yahoo's 0.375


def test_london_stock_shows_its_market_cap_in_pounds():
    html = page_html(run_app(q="SHEL.L"))
    assert "Market cap (GBP)" in html and "Market cap (GBp)" not in html


def test_new_listing_says_how_far_back_its_return_goes():
    html = page_html(run_app(q="NEWCO"))
    assert "Yearly return · since" in html and "Yearly return · 5Y" not in html


def test_grade_comes_before_the_numbers_and_charts():
    html = page_html(run_app(q="AAPL"))
    assert html.index("rc-overall") < html.index("rc-stats")


def test_time_period_survives_visiting_a_page_without_it():
    at = run_app(q="AAPL", period="10Y")
    for page in ("Methodology", "Compare", "Report card"):
        at.session_state["page"] = page
        at.run()
    assert not at.exception
    assert at.session_state["period_label"] == "10Y"


@pytest.mark.parametrize(("query", "label"), [("NVDA", "Not the one you meant? Other matches"), ("nvidia", "Matches")])
def test_other_matches_can_be_picked(monkeypatch, query, label):
    found = [{"symbol": s, "name": "NVIDIA", "exchange": ""} for s in ("NVDA", "AAPL")]
    monkeypatch.setattr(data, "search_tickers", lambda q, limit=8: found)
    at = run_app(q=query)
    box = next(b for b in at.selectbox if b.label == label)
    assert "NVIDIA Corporation" in page_html(at)
    box.set_value(1).run()
    assert not at.exception
    assert "Apple Inc." in page_html(at)


def refuse_company_data(monkeypatch):
    def refuse(ticker):
        raise ValueError("Yahoo is busy")
    monkeypatch.setattr(data, "get_company_info", refuse)


def test_backup_is_used_and_labeled_when_yahoo_refuses(monkeypatch):
    refuse_company_data(monkeypatch)
    for ticker in ("NVDA", "VFV.TO"):
        at = run_app(q=ticker)
        assert not at.exception and not at.error
        assert "No overall score" not in page_html(at)
        assert any("uses a copy saved on" in c.value for c in at.caption)


def test_no_backup_note_when_yahoo_works():
    at = run_app(q="NVDA")
    assert not any("copy saved" in c.value for c in at.caption)


def test_stocks_without_a_backup_still_show_the_error(monkeypatch):
    refuse_company_data(monkeypatch)
    at = run_app(q="ATZ.TO")
    assert not at.exception
    assert "Yahoo is busy" in at.error[0].value


def test_compare_page_names_the_stocks_that_use_the_backup(monkeypatch):
    refuse_company_data(monkeypatch)
    at = run_app(page="Compare")
    at.text_input(key="compare_input").set_value("AAPL, KO, ATZ.TO").run()
    assert not at.exception
    assert set(at.dataframe[0].value["Ticker"]) == {"AAPL", "KO"}
    note = next(c.value for c in at.caption if "copy saved" in c.value)
    assert "for AAPL, KO." in note  # and not SPY, which nobody typed in
    at.text_input(key="compare_input").set_value("KO").run()
    assert "for KO." in next(c.value for c in at.caption if "copy saved" in c.value)


def test_report_card_says_which_industry_it_was_compared_with():
    at = run_app(q="NVDA")
    assert any("companies in its industry, Semiconductors" in c.value for c in at.caption)
    assert "Industry" in at.dataframe[0].value
    fund = run_app(q="SPYX")
    assert not any("in its industry" in c.value for c in fund.caption)
    assert "Industry" not in fund.dataframe[0].value


@pytest.mark.parametrize("ticker", ["LATE.L", "VFV.TO"])
def test_index_funds_abroad_have_a_beta_of_one(ticker):
    """London closes before New York, so it reacts a day late. Toronto closes at the same time."""
    html = re.sub(r"<[^>]+>|\s+", " ", page_html(run_app(q=ticker)))
    assert float(re.search(r"Beta\s+([\d.]+)", html).group(1)) == pytest.approx(1.0, abs=0.05)
