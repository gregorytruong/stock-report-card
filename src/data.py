"""Downloads stock data from Yahoo Finance using the yfinance library."""

import re
from collections import Counter

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFDataException

# SPY is a fund that tracks the S&P 500, so we use it to represent "the market".
MARKET_TICKER = "SPY"

# Some exchanges quote prices in a hundredth of the currency: London uses pence (GBp),
# so 3,836 GBp is 38.36 GBP. Yahoo gives market caps in the full currency.
MINOR_CURRENCIES = {"GBp": "GBP", "GBX": "GBP", "ZAc": "ZAR", "ILA": "ILS"}

# At least one of these is always there when Yahoo sends a company's full data.
COMPANY_FIELDS = ("sector", "totalRevenue", "profitMargins", "returnOnEquity", "revenueGrowth")

# What Yahoo calls ETFs and mutual funds.
FUND_TYPES = ("ETF", "MUTUALFUND")

# Some funds just hold other funds: VFV.TO is 100% VOO, and XEQT.TO is five iShares funds.
FUND_NAME = re.compile(r"\b(ETF|Fund|Index|Idx)\b", re.IGNORECASE)
MIN_WEIGHT_TO_LOOK_INSIDE = 0.04  # don't spend a download on a fund that's under 4% of the total
MAX_FUND_LAYERS = 3
MAX_UNKNOWN_WEIGHT = 0.1  # if more than this can't be looked into, the top 10 can't be trusted

# Need at least ~3 months of trading days for the risk math to mean anything.
MIN_TRADING_DAYS = 60
# If the last trade is older than this, the stock has probably stopped trading.
MAX_DAYS_SINCE_LAST_TRADE = 14


# Yahoo ticker endings for exchanges that close at about the same time as New York: Canada,
# Mexico and Brazil. US stocks have no ending.
NEW_YORK_HOURS = {"TO", "V", "NE", "CN", "MX", "SA"}


def closes_before_new_york(ticker: str) -> bool:
    """True for stocks on overseas exchanges, like 7203.T (Tokyo) or SHEL.L (London)."""
    _, dot, ending = ticker.upper().rpartition(".")
    return bool(dot) and ending not in NEW_YORK_HOURS


def validate_prices(prices: pd.Series, ticker: str, today: pd.Timestamp | None = None) -> None:
    """Raise a clear error when there isn't enough usable price data.

    Catches stocks that stopped trading (buyouts, delistings) and brand-new
    listings, which would otherwise break the math with errors like division by zero.
    """
    today = today or pd.Timestamp.now()
    last_trade = prices.index[-1]
    if (today - last_trade).days > MAX_DAYS_SINCE_LAST_TRADE:
        raise ValueError(
            f"{ticker} hasn't traded since {last_trade:%b %d, %Y}. The company may have "
            "been bought out or removed from the stock exchange."
        )
    if len(prices) < MIN_TRADING_DAYS:
        raise ValueError(
            f"Only {len(prices)} days of price data for {ticker}. It may be too newly "
            f"listed to analyze (needs at least {MIN_TRADING_DAYS})."
        )


def get_price_history(ticker: str, period: str = "5y") -> pd.Series:
    """Return daily closing prices for a ticker, indexed by date.

    auto_adjust=True adjusts old prices for stock splits and dividends,
    so a 4-for-1 split doesn't look like a 75% crash.
    """
    history = yf.Ticker(ticker).history(period=period, auto_adjust=True)
    if history.empty:
        raise ValueError(f"No price data found for '{ticker}'. Try searching by company name.")

    # Drop missing or broken (zero or negative) closes so they can't turn into $nan or infinity.
    prices = history["Close"].dropna()
    prices = prices[prices > 0]
    if prices.empty:
        raise ValueError(f"No usable price data for '{ticker}'.")
    # Remove timezone info so dates from different tickers line up cleanly.
    prices.index = prices.index.tz_localize(None)
    prices.name = ticker
    validate_prices(prices, ticker)
    return prices


def main_currency(currency: str | None) -> str:
    """The full currency behind a price quote: "GBp" (pence) -> "GBP". Defaults to USD."""
    return MINOR_CURRENCIES.get(currency, currency) or "USD"


def get_usd_rates(currency: str, period: str = "5y") -> pd.Series:
    """How many units of a currency one US dollar buys, at the end of each day."""
    history = yf.Ticker(f"USD{currency}=X").history(period=period)
    rates = history["Close"].dropna() if not history.empty else pd.Series(dtype=float)
    rates = rates[rates > 0]
    if rates.empty:
        raise ValueError(f"No exchange rate found for {currency}. Try again in a minute.")
    rates.index = rates.index.tz_localize(None)
    # Yahoo has the odd one-day typo (the rand "moved" 22% once). Swap those for the typical rate that week.
    typical = rates.rolling(5, center=True, min_periods=1).median()
    rates = rates.where((rates / typical - 1).abs() < 0.05, typical)
    # Yahoo's rate for a date is from the start of that day (London time), so the rate when
    # the stock market closed is the next row. Checked with VFV.TO, a Canadian S&P 500 fund:
    # without this its beta comes out near 0.75, with it 0.96.
    return rates.shift(-1).fillna(rates.iloc[-1])


def _busy_error(ticker: str) -> ValueError:
    return ValueError(f"Yahoo Finance sent back incomplete data for {ticker}, probably because "
                      "it's busy. Try again later.")


def get_company_info(ticker: str) -> dict:
    """Return Yahoo Finance's company summary (name, sector, P/E, margins, etc.).

    When Yahoo is busy it can leave out most of the data without saying so. That has to
    be an error, or a real company would be shown (and cached) as having no data.
    """
    try:
        info = yf.Ticker(ticker).info or {}
    except Exception as error:  # like "HTTP Error 401: Unauthorized", which means nothing to a visitor
        raise _busy_error(ticker) from error
    is_company = info.get("quoteType") == "EQUITY"
    if not info.get("quoteType") or (is_company and all(info.get(f) is None for f in COMPANY_FIELDS)):
        raise _busy_error(ticker)
    return info


def is_fund(info: dict) -> bool:
    return info.get("quoteType") in FUND_TYPES


def is_preferred(ticker: str) -> bool:
    """Preferred shares end in -P and usually a letter, like JPM-PC. (BRK-B is a normal share.)"""
    return bool(re.search(r"-P[A-Z]?$", ticker))


def _fund_contents(ticker: str) -> tuple[dict, list]:
    """A fund's industry weights and its biggest holdings as (ticker, name, weight), as Yahoo lists them."""
    try:
        fund = yf.Ticker(ticker).funds_data
        sectors, holdings = fund.sector_weightings, fund.top_holdings
    except YFDataException:  # Yahoo has no fund page for it
        return {}, []
    except Exception as error:
        raise _busy_error(ticker) from error
    if holdings is None:
        raise _busy_error(ticker)
    return sectors or {}, [(t, row["Name"], row["Holding Percent"]) for t, row in holdings.iterrows()]


def get_fund_makeup(ticker: str) -> dict:
    """How spread out a fund is: the share in its biggest industry and in its 10 biggest companies.

    Looks inside funds that hold other funds. Otherwise VFV.TO would seem to have all its
    money in one thing (VOO), when it really owns 500 companies. Either number is None when
    Yahoo doesn't say, which is normal for bond and gold funds.
    """
    sectors, holdings = _fund_contents(ticker)
    companies, unknown, seen = Counter(), 0.0, {}
    to_check = [(t, name, weight, 1) for t, name, weight in holdings]
    while to_check:
        t, name, weight, layer = to_check.pop()
        if not FUND_NAME.search(name):
            companies[name] += weight
            continue
        if weight >= MIN_WEIGHT_TO_LOOK_INSIDE and layer < MAX_FUND_LAYERS:
            if t not in seen:
                seen[t] = _fund_contents(t)[1]
            inside = seen[t]
        else:
            inside = []
        if inside:
            to_check += [(t2, name2, weight * w2, layer + 1) for t2, name2, w2 in inside]
        else:
            unknown += weight
    top_ten = sum(weight for _, weight in companies.most_common(10))
    return {
        "biggest_sector": max(sectors.values(), default=0) or None,
        "top_ten": top_ten if companies and unknown <= MAX_UNKNOWN_WEIGHT else None,
    }


def search_tickers(query: str, limit: int = 8) -> list[dict]:
    """Look up stocks by company name or ticker, e.g. "aritzia" -> ATZ.TO.

    Stocks outside the US have a suffix for their exchange (.TO = Toronto,
    .L = London), which is why searching by name is easier than guessing.
    """
    quotes = yf.Search(query, max_results=limit).quotes
    return [
        {
            "symbol": q["symbol"],
            "name": q.get("longname") or q.get("shortname") or q["symbol"],
            "exchange": q.get("exchDisp", ""),
        }
        for q in quotes
        if q.get("quoteType") in ("EQUITY", "ETF") and q.get("symbol")
    ]


def _looks_like_ticker(query: str, matches: list[dict] = ()) -> bool:
    """AAPL, ea, ATZ.TO and BRK-B look like tickers; "aritzia", "tesla" and "ford" look like names.

    A short lowercase word like "ea" counts as a ticker, unless a search result's
    company name starts with it ("ford" -> Ford Motor Company, "nike" -> Nike, Inc.).
    """
    text = query.strip()
    if not text or " " in text or len(text) > 10:
        return False
    if text.isupper() or any(c in text for c in ".-^=") or any(c.isdigit() for c in text):
        return True
    if len(text) > 4:
        return False
    word = text.lower()
    return not any(re.match(rf"{re.escape(word)}\b", m.get("name", ""), re.IGNORECASE) for m in matches)


# What Yahoo's search calls the US over-the-counter markets.
OTC_MARKETS = {"OTC Markets", "OQX", "OQB", "OID", "PNK"}


def rank_matches(query: str, matches: list[dict]) -> list[dict]:
    """Put an exact ticker match first, and always offer the query itself as a ticker.

    Yahoo's search hides stocks that stopped trading (like EA), so we always let
    the user try the query directly. It goes first only when it looks like a
    ticker; for a company name like "aritzia" the real search results go first.

    A name should open the company's main listing. For "rolls-royce" Yahoo puts RYCEY first,
    which trades over the counter in the US, so RR.L (London) is moved ahead of it.
    """
    symbol = query.strip().upper()
    ticker_like = _looks_like_ticker(query, matches)
    if symbol and " " not in symbol and len(symbol) <= 10 and symbol not in {m["symbol"].upper() for m in matches}:
        raw = {"symbol": symbol, "name": "", "exchange": ""}
        matches = [raw, *matches] if ticker_like or not matches else [*matches, raw]
    if matches and not ticker_like and matches[0]["exchange"] in OTC_MARKETS:
        main = [m for m in matches if m["name"] == matches[0]["name"] and m["exchange"] not in OTC_MARKETS][:1]
        matches = main + [m for m in matches if m not in main]
    return sorted(matches, key=lambda m: m["symbol"].upper() != symbol or not ticker_like)
