"""Financial calculations: returns, risk, and the metrics used for grading."""

import math

import numpy as np
import pandas as pd

# The stock market is open about 252 days a year.
TRADING_DAYS_PER_YEAR = 252

# Yahoo's profit margin should match its own net income / revenue. If the two are further
# apart than this, at least one is wrong, so the margin isn't graded.
MAX_MARGIN_GAP = 0.05

# A fund needs about a year of prices before its returns are graded.
MIN_DAYS_TO_GRADE_RETURNS = 350


def daily_returns(prices: pd.Series) -> pd.Series:
    """Percent change from one day to the next (0.01 means +1%)."""
    return prices.pct_change().dropna()


def annualized_return(prices: pd.Series) -> float:
    """Average yearly growth rate over the whole period (also called CAGR).

    Example: $100 -> $200 over 5 years is about 14.9% per year, not 20%,
    because growth compounds. With less than a year of prices it's just the total return,
    since stretching a good month out to a whole year would give a silly number.
    """
    years = (prices.index[-1] - prices.index[0]).days / 365.25
    return (prices.iloc[-1] / prices.iloc[0]) ** (1 / max(years, 1)) - 1


def convert_prices(prices: pd.Series, from_rates: pd.Series | None = None,
                   to_rates: pd.Series | None = None) -> pd.Series:
    """Convert prices between currencies. Rates are units per US dollar; None means US dollars."""
    for rates, to_usd in ((from_rates, True), (to_rates, False)):
        if rates is not None:
            rates = rates.reindex(prices.index, method="ffill").bfill()  # fill days with no rate
            prices = prices / rates if to_usd else prices * rates
    return prices


def annualized_volatility(prices: pd.Series) -> float:
    """How much the price jumps around, scaled to a yearly number.

    It is the standard deviation of daily returns times sqrt(252).
    Around 15-20% is typical for the S&P 500; 50%+ is a very bumpy stock.
    """
    return daily_returns(prices).std() * np.sqrt(TRADING_DAYS_PER_YEAR)


def drawdown_series(prices: pd.Series) -> pd.Series:
    """For each day, how far the price is below its highest point so far."""
    running_peak = prices.cummax()
    return prices / running_peak - 1


def max_drawdown(prices: pd.Series) -> float:
    """The worst peak-to-bottom drop (-0.40 means it fell 40% at its worst)."""
    return drawdown_series(prices).min()


def beta(stock_prices: pd.Series, market_prices: pd.Series, closes_early: bool = False) -> float:
    """How much the stock tends to move when the market moves.

    1.0 = moves with the market, 2.0 = moves twice as much, 0.5 = half as much.
    Calculated as covariance(stock, market) / variance(market) of daily returns.
    Days when only one of the two markets was open are dropped before working out the
    returns, so each pair of returns covers the same stretch of time.

    closes_early is for exchanges that close before New York. Tokyo is shut while New York
    trades, so it reacts to a US move the next day. Then the stock is compared with the market's
    moves on the same day and the day before, and the two betas are added up (a "Dimson beta").
    Without this, Toyota's beta in Tokyo came out at 0.14, but 0.74 for its shares in New York.
    """
    prices = pd.concat([stock_prices, market_prices], axis=1, join="inner").dropna()
    returns = prices.pct_change().dropna()
    returns.columns = ["stock", "market"]
    if closes_early:
        returns["day_before"] = returns["market"].shift(1)
        returns = returns.dropna()
        moves = returns[["market", "day_before"]]
        covariances = moves.apply(returns["stock"].cov)
        return float(np.linalg.solve(moves.cov(), covariances).sum())
    return returns["stock"].cov(returns["market"]) / returns["market"].var()


def growth_of_10k(prices: pd.Series) -> pd.Series:
    """What $10,000 invested on the first day would be worth on each later day."""
    return prices / prices.iloc[0] * 10_000


def _number(value):
    """Yahoo sometimes sends numbers as text (like "Infinity") or as NaN. Return a float, or None."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(value) or math.isinf(value) else value


def _clean_pe(value):
    """A P/E ratio only makes sense when the company has profits.

    Negative or missing earnings means the company is losing money, which we
    treat as the worst possible valuation (infinity).
    """
    try:
        value = float(value)  # "Infinity" as text becomes math.inf
    except (TypeError, ValueError):
        return None
    if math.isnan(value):
        return None
    return math.inf if value <= 0 else value


def _price_metrics(prices: pd.Series, market_prices: pd.Series, closes_early: bool) -> dict:
    """The numbers we calculate ourselves from the price history, for stocks and funds alike."""
    return {
        "volatility": annualized_volatility(prices),
        "max_drawdown": max_drawdown(prices),
        "beta": beta(prices, market_prices, closes_early),
        "annual_return": annualized_return(prices),
        "market_annual_return": annualized_return(market_prices),
    }


def _price_to_sales(info: dict, sales_rate: float):
    """Market cap / yearly sales, with both in the same currency.

    Yahoo divides them without converting, so TSMC (market cap in US dollars, sales in
    Taiwan dollars) shows 0.37 instead of about 12.
    """
    if sales_rate == 1:
        return _number(info.get("priceToSalesTrailing12Months"))
    market_cap, sales = _number(info.get("marketCap")), _number(info.get("totalRevenue"))
    return market_cap / (sales * sales_rate) if market_cap and sales else None


def _margin_conflicts(info: dict) -> bool:
    """True when Yahoo's profit margin doesn't match its own net income and revenue."""
    margin, income, sales = (_number(info.get(k)) for k in ("profitMargins", "netIncomeToCommon", "totalRevenue"))
    if margin is None or income is None or not sales:
        return False
    return abs(margin - income / sales) > MAX_MARGIN_GAP


def collect_metrics(info: dict, prices: pd.Series, market_prices: pd.Series, sales_rate: float = 1.0,
                    closes_early: bool = False) -> dict:
    """Gather every number used by the report card into one dictionary.

    prices and market_prices must be in the same currency. sales_rate converts the currency
    the company reports sales in to the one its market cap is in (1 when they're the same).
    closes_early is for exchanges that close before New York (see beta).
    """
    margin_conflicts = _margin_conflicts(info)
    trailing_pe = _clean_pe(info.get("trailingPE"))
    if trailing_pe is None and (_number(info.get("trailingEps")) or 0) < 0:
        trailing_pe = math.inf  # Yahoo leaves P/E blank when earnings are negative

    return {
        # Growth and profitability come straight from Yahoo's company data.
        "revenue_growth": _number(info.get("revenueGrowth")),
        "earnings_growth": _number(info.get("earningsGrowth")),
        "profit_margin": None if margin_conflicts else _number(info.get("profitMargins")),
        "return_on_equity": _number(info.get("returnOnEquity")),
        # Valuation
        "trailing_pe": trailing_pe,
        "forward_pe": _clean_pe(info.get("forwardPE")),
        "price_to_sales": _price_to_sales(info, sales_rate),
        **_price_metrics(prices, market_prices, closes_early),
        # Metrics left out because Yahoo's own numbers disagree.
        "conflicts": ["profit_margin"] if margin_conflicts else [],
    }


def collect_fund_metrics(info: dict, makeup: dict, prices: pd.Series, market_prices: pd.Series,
                         closes_early: bool = False) -> dict:
    """The same as collect_metrics, but for funds. makeup comes from get_fund_makeup."""
    fee = _number(info.get("netExpenseRatio"))  # Yahoo sends 0.09 for 0.09%
    numbers = _price_metrics(prices, market_prices, closes_early)
    long_enough = (prices.index[-1] - prices.index[0]).days >= MIN_DAYS_TO_GRADE_RETURNS
    return {
        "fee": None if fee is None else fee / 100,
        **makeup,
        "graded_return": numbers["annual_return"] if long_enough else None,
        **numbers,
    }
