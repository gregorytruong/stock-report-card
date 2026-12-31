"""Checks collect_metrics and the display helpers on made-up data."""

import math

import numpy as np
import pandas as pd
import pytest

from src.grading import CATEGORIES, build_report_card, format_value, summary_for
from src.metrics import (
    annualized_return,
    annualized_volatility,
    beta,
    collect_fund_metrics,
    collect_metrics,
    convert_prices,
    growth_of_10k,
)
from src.ui import format_large_number, format_price


def make_prices(values, start="2020-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="D"), dtype=float)


def wobbly_prices(seed, days=300):
    rng = np.random.default_rng(seed)
    return make_prices(100 * np.cumprod(1 + rng.normal(0, 0.01, days)))


def test_flat_price_has_no_volatility():
    assert annualized_volatility(make_prices([50.0] * 30)) == pytest.approx(0.0)


def test_growth_of_10k_starts_at_10k_and_tracks_price():
    growth = growth_of_10k(make_prices([20.0, 30.0, 10.0]))
    assert list(growth) == pytest.approx([10_000, 15_000, 5_000])


def test_collect_metrics_treats_losses_as_worst_pe():
    info = {"trailingPE": None, "trailingEps": -1.2, "forwardPE": -8.0}
    metrics = collect_metrics(info, wobbly_prices(1), wobbly_prices(2))
    assert math.isinf(metrics["trailing_pe"])
    assert math.isinf(metrics["forward_pe"])


def test_collect_metrics_passes_company_data_through():
    info = {"revenueGrowth": 0.12, "profitMargins": 0.25, "trailingPE": 22.5}
    metrics = collect_metrics(info, wobbly_prices(1), wobbly_prices(2))
    assert metrics["revenue_growth"] == 0.12
    assert metrics["profit_margin"] == 0.25
    assert metrics["trailing_pe"] == 22.5
    assert metrics["earnings_growth"] is None  # missing data stays missing


def test_stock_compared_to_itself_has_beta_of_one():
    prices = wobbly_prices(3)
    assert collect_metrics({}, prices, prices)["beta"] == pytest.approx(1.0)


def test_format_value():
    assert format_value(0.1234, "pct") == "12.3%"
    assert format_value(18.456, "ratio") == "18.46"
    assert format_value(None, "pct") == "No data"
    assert format_value(math.inf, "ratio") == "N/A (losing money)"


def test_every_grade_has_its_own_comment():
    for category in CATEGORIES:
        comments = [summary_for(category, score) for score in (90, 70, 55, 40, 10)]  # A, B, C, D, F
        assert len(set(comments)) == 5
    assert "doesn't have this data" in summary_for("Risk", None)


def test_comment_changes_exactly_where_the_grade_does():
    # A 47 is a D, but used to say the price "looks fair".
    assert "expensive" in summary_for("Valuation", 47) and "expensive" not in summary_for("Valuation", 50)


@pytest.mark.parametrize(("forward", "losing"), [(math.inf, True), (None, True), (20.0, False)])
def test_valuation_comment_for_a_company_losing_money(forward, losing):
    card = build_report_card({"trailing_pe": math.inf, "forward_pe": forward, "price_to_sales": 3.0})
    assert ("losing money" in card["categories"]["Valuation"]["summary"]) == losing


@pytest.mark.parametrize(
    ("value", "currency", "expected"),
    [
        (2.95e12, "USD", "$2.95T"),
        (48.2e9, "USD", "$48.20B"),
        (750e6, "CAD", "750.00M"),
        (12_345, "USD", "$12,345"),
        (None, "USD", "-"),
    ],
)
def test_format_large_number(value, currency, expected):
    assert format_large_number(value, currency) == expected


def test_format_price_shows_non_usd_currency():
    assert format_price(1234.5) == "$1,234.50"
    assert format_price(45.1, "CAD") == "45.10 CAD"


@pytest.mark.parametrize(("raw", "expected"), [("Infinity", math.inf), ("21.5", 21.5), ("abc", None),
                                                (float("nan"), None), (None, None), (-3, math.inf)])
def test_pe_values_from_yahoo_are_cleaned(raw, expected):
    metrics = collect_metrics({"forwardPE": raw}, wobbly_prices(1), wobbly_prices(2))
    assert metrics["forward_pe"] == expected


def test_numbers_sent_as_text_do_not_crash():
    prices = pd.Series(np.linspace(100, 150, 300), index=pd.bdate_range("2025-01-01", periods=300))
    info = {"revenueGrowth": "Infinity", "profitMargins": "0.2", "priceToSalesTrailing12Months": "n/a"}
    metrics = collect_metrics(info, prices, prices)
    assert metrics["revenue_growth"] is None
    assert metrics["profit_margin"] == 0.2
    assert metrics["price_to_sales"] is None


def test_profit_margin_that_contradicts_net_income_is_not_graded():
    # Sony on Yahoo: a -1.0% margin next to net income and sales that work out to +9.6%.
    info = {"profitMargins": -0.01, "netIncomeToCommon": 1252, "totalRevenue": 13017, "returnOnEquity": 0.15}
    metrics = collect_metrics(info, wobbly_prices(1), wobbly_prices(2))
    details = build_report_card(metrics)["categories"]["Profitability"]["details"]
    assert metrics["profit_margin"] is None
    assert details[0]["Value"] == "Conflicting data" and details[0]["Score"] is None


def test_profit_margin_that_matches_net_income_is_kept():
    info = {"profitMargins": 0.0813, "netIncomeToCommon": 4311, "totalRevenue": 53016}
    assert collect_metrics(info, wobbly_prices(1), wobbly_prices(2))["profit_margin"] == 0.0813


def test_price_to_sales_in_two_currencies_needs_market_cap_and_sales():
    info = {"priceToSalesTrailing12Months": 0.37}
    assert collect_metrics(info, wobbly_prices(1), wobbly_prices(2), sales_rate=0.03)["price_to_sales"] is None


def test_convert_prices_there_and_back():
    prices, rates = make_prices([10.0, 20.0, 30.0]), make_prices([1.0, 2.0], start="2020-01-02")
    assert list(convert_prices(prices, to_rates=rates)) == [10, 20, 60]  # the first day uses the first rate
    assert list(convert_prices(prices, from_rates=rates, to_rates=rates)) == list(prices)


def test_beta_counts_the_next_day_for_exchanges_that_close_early():
    """A made-up Tokyo stock that moves 1.5 times as much as New York, mostly a day later."""
    rng = np.random.default_rng(5)
    moves = rng.normal(0, 0.01, 1000)
    market = make_prices(100 * np.cumprod(1 + moves))
    stock = make_prices(100 * np.cumprod(1 + 0.3 * moves + 1.2 * np.roll(moves, 1) + rng.normal(0, 0.003, 1000)))
    assert beta(stock, market) == pytest.approx(0.3, abs=0.1)  # what it used to say
    assert beta(stock, market, closes_early=True) == pytest.approx(1.5, abs=0.05)
    assert collect_metrics({}, stock, market, closes_early=True)["beta"] == pytest.approx(1.5, abs=0.05)
    makeup = {"biggest_sector": None, "top_ten": None}
    assert collect_fund_metrics({}, makeup, stock, market, closes_early=True)["beta"] == pytest.approx(1.5, abs=0.05)


def test_beta_ignores_days_when_only_one_market_was_open():
    market = wobbly_prices(4)
    assert beta(market.drop(market.index[50:200:10]), market) == pytest.approx(1.0)


def test_under_a_year_of_prices_is_not_stretched_to_a_year():
    assert annualized_return(make_prices(np.linspace(100, 130, 90))) == pytest.approx(0.30)


def test_fund_fee_is_a_percent_and_short_history_is_not_graded():
    makeup = {"biggest_sector": 0.3, "top_ten": None}
    old = collect_fund_metrics({"netExpenseRatio": 0.2}, makeup, wobbly_prices(1, 400), wobbly_prices(2, 400))
    new = collect_fund_metrics({}, makeup, wobbly_prices(1, 100), wobbly_prices(2, 100))
    assert old["fee"] == pytest.approx(0.002) and old["graded_return"] == old["annual_return"]
    assert new["fee"] is None and new["graded_return"] is None
    assert old["biggest_sector"] == 0.3
