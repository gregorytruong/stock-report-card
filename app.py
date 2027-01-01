"""Stock Report Card: the web app. Run it with:  streamlit run app.py"""

import json
import re
import sys
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import src

# When an update is deployed, Streamlit runs the new app.py but can keep the old src files in
# memory, which took the site down once (the new app.py asked for a function the old data.py
# didn't have). So if a src file is newer than the loaded copy, forget the old copies here and
# the imports below load the new ones. Saved results go too, since old code made them.
if max(f.stat().st_mtime for f in Path(src.__file__).parent.glob("*.py")) > getattr(src, "LOADED_AT", 0):
    for name in [m for m in sys.modules if m == "src" or m.startswith("src.")]:
        sys.modules.pop(name, None)
    st.cache_data.clear()

from src import ui
from src.backup import at_todays_price, load_backup
from src.data import (
    MARKET_TICKER,
    closes_before_new_york,
    get_company_info,
    get_fund_makeup,
    get_price_history,
    get_usd_rates,
    is_fund,
    main_currency,
    rank_matches,
    search_tickers,
)
from src.grading import CATEGORIES, FUND_CATEGORIES, build_report_card, format_value
from src.industries import find_peers, load_industries
from src.metrics import (
    annualized_return,
    annualized_volatility,
    collect_fund_metrics,
    collect_metrics,
    convert_prices,
    drawdown_series,
    growth_of_10k,
)
from src.presets import CREATORS_LIST, MY_LIST, PRESETS, WATCHLIST
from src.watchlist import MAX_TICKERS, ask_browser, combine, make_change

st.set_page_config(page_title="Stock Report Card", page_icon="assets/favicon.png", layout="wide")


def current_theme() -> str:
    """"dark" or "light". A ?theme= in the URL wins, because Streamlit's own reading of
    the theme can be wrong on the first load right after the switch reloads the page."""
    from_url = st.query_params.get("theme")
    if from_url in ("dark", "light"):
        return from_url
    theme_type = getattr(getattr(st.context, "theme", None), "type", None)
    return theme_type if theme_type in ("dark", "light") else "dark"


def plain(text) -> str:
    """Escape Markdown so text from the URL or Yahoo shows as-is (no sneaky links or formatting).

    Every ASCII punctuation mark gets a backslash, which also breaks up bare web
    addresses like www.example.com so they don't turn into live links.
    """
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", str(text))


def switch_theme(mode: str):
    """Make Streamlit's theme match `mode` by saving it where Streamlit looks, then reloading.

    Streamlit has no Python call to change the theme, but it remembers each
    visitor's pick in the browser's localStorage. The page, ticker and time
    period are kept in the URL, so the reload lands right back where you were.
    It only reloads when the saved theme is different, so it never loops, and it
    also runs when a shared link carries ?theme=, so the colors always match.
    """
    choice = json.dumps("Dark" if mode == "dark" else "Light")
    components.html(f"""<script>
      const w = window.parent;
      const key = `stActiveTheme-${{w.location.pathname}}-v2`;
      const url = new URL(w.location.href);
      url.searchParams.set("theme", {json.dumps(mode)});
      w.history.replaceState(null, "", url.toString());
      try {{
        if (w.localStorage.getItem(key) !== JSON.stringify({choice})) {{
          w.localStorage.setItem(key, JSON.stringify({choice}));
          w.location.reload();  // a plain reload is allowed from here, navigating isn't
        }}
      }} catch (e) {{}}  // storage blocked (private window): keep the page as it is
    </script>""", height=0)


THEME = current_theme()
ui.set_theme(THEME)
st.html(ui.css())

WHY_I_BUILT_THIS = """
I wanted to open a TFSA and stop leaving my money in a savings account where it barely
grew. Before putting money into a stock, I wanted a quick way to tell whether the company
behind it was actually any good. So I picked four things analysts look at, set a cutoff
for each, and made the app explain every grade in plain English.

The "Creator's list" is the mix of stocks and index funds I actually follow.
"""
# Zoom buttons above the price chart, in months back from the latest price (None = the whole time period).
CHART_RANGES = {"1M": 1, "6M": 6, "1Y": 12, "Full period": None}
PERIODS = {"1Y": "1y", "3Y": "3y", "5Y": "5y", "10Y": "10y"}
PAGES = ["Report card", "Compare", "Methodology", "Terms & privacy"]

# The page, search and time period live in the URL (e.g. ?page=Compare&q=TSLA),
# so links can be shared and switching themes doesn't lose your place.
params = st.query_params
if "query" not in st.session_state:
    st.session_state.query = params.get("q", "NVDA")
if "page" not in st.session_state:
    st.session_state.page = params.get("page") if params.get("page") in PAGES else "Report card"
if "period_label" not in st.session_state:
    st.session_state.period_label = params.get("period") if params.get("period") in PERIODS else "5Y"

# Button rows (tabs, time period, chart range) clear themselves when you click the button
# that's already on. Each one remembers its last choice and puts it back instead. The chart
# range also has to be put back by hand after visiting another page, because Streamlit
# forgets a widget's value while it isn't on screen.
DEFAULTS = {"page": "Report card", "period_label": "5Y", "chart_range": "Full period"}
for key, default in DEFAULTS.items():
    st.session_state.setdefault(f"last_{key}", st.session_state.get(key) or default)


def keep_choice(key: str):
    """on_change for a button row: undo a deselect, otherwise remember the new choice."""
    if st.session_state[key] is None:
        st.session_state[key] = st.session_state[f"last_{key}"]
    st.session_state[f"last_{key}"] = st.session_state[key]


def backup_note(saved: dict, name_them: bool = False):
    """Say so when grades use the backup. saved: {ticker: date saved}."""
    if saved:
        names = f" for {', '.join(saved)}" if name_them else ""
        dates = " and ".join(f"{pd.Timestamp(d):%b} {pd.Timestamp(d).day}, {pd.Timestamp(d).year}"
                             for d in sorted(set(saved.values())))
        st.caption(f"Yahoo Finance isn't sending company data right now, so this uses a copy saved on {dates}{names}. "
                   "Prices, returns and risk are up to date.")


# st.cache_data saves what we download from Yahoo for an hour, so we don't
# download the same data every time the page refreshes.
@st.cache_data(ttl=3600, show_spinner=False)
def load_market(period: str):
    return get_price_history(MARKET_TICKER, period)


@st.cache_data(ttl=3600, show_spinner=False)
def load_usd_rates(currency: str, period: str):
    """Units of a currency per US dollar over time, or None for US dollars (nothing to convert)."""
    return None if currency == "USD" else get_usd_rates(currency, period)


@st.cache_data(ttl=3600, show_spinner=False)
def load_prices(ticker: str, period: str):
    return get_price_history(ticker, period)


@st.cache_data(ttl=86400, show_spinner=False)
def load_fund_makeup(ticker: str):
    """Kept for a day: it can take several downloads, and holdings barely change."""
    return get_fund_makeup(ticker)


@st.cache_data(ttl=3600, show_spinner=False)
def load_company_from_yahoo(ticker: str):
    info = get_company_info(ticker)
    return info, load_fund_makeup(ticker) if is_fund(info) else None


@st.cache_data(ttl=600, show_spinner=False)
def load_company(ticker: str):
    """Company data, what a fund holds, and None, or the date it was saved if it's from the backup.

    Yahoo sometimes refuses company data to shared servers like the live site's, while still
    sending prices. The backup covers the suggested stocks, the 500 biggest US-listed companies and
    the ones in src/overseas.py. This is only kept for 10 minutes, so the app soon goes back to
    Yahoo's own data.
    """
    try:
        return *load_company_from_yahoo(ticker), None
    except Exception:
        backup = load_backup(ticker)
        if backup is None:
            raise
        return backup["info"], backup["makeup"], backup["saved"]


@st.cache_data(ttl=600, show_spinner=False)
def load_stock(ticker: str, period: str):
    prices = load_prices(ticker, period)
    info, makeup, saved = load_company(ticker)
    if saved:
        info = {**at_todays_price(info, prices, saved), "savedOn": saved}

    # Compare with the S&P 500 in the stock's own currency, over the same dates. Otherwise a
    # Canadian S&P 500 fund looks like it beats the S&P 500 just because the dollar moved.
    currency = main_currency(info.get("currency"))
    rates = load_usd_rates(currency, period)
    market_prices = load_market(period)
    market_prices = convert_prices(market_prices[market_prices.index >= prices.index[0]], to_rates=rates)

    closes_early = closes_before_new_york(ticker)
    if is_fund(info):
        metrics = collect_fund_metrics(info, makeup, prices, market_prices, closes_early)
    else:
        sales_currency = main_currency(info.get("financialCurrency") or currency)
        sales_rate = 1.0
        if sales_currency != currency:
            per_usd = [1.0 if r is None else r.iloc[-1] for r in (rates, load_usd_rates(sales_currency, period))]
            sales_rate = per_usd[0] / per_usd[1]
        metrics = collect_metrics(info, prices, market_prices, sales_rate, closes_early)
    # The Compare page puts stocks from different countries side by side, so it needs one currency.
    usd_prices = convert_prices(prices, from_rates=rates)
    metrics["annual_return_usd"] = annualized_return(usd_prices)
    metrics["volatility_usd"] = annualized_volatility(usd_prices)
    card = build_report_card(metrics, "fund") if is_fund(info) else build_report_card(metrics, peers=find_peers(info))
    return info, prices, market_prices, metrics, card


@st.cache_data(ttl=86400, show_spinner=False)
def search_cached(query: str):
    return search_tickers(query)


def find_stocks(query: str):
    """Search by company name or ticker, with an exact ticker match first.

    If Yahoo's search is down or errors, we still try the query as a ticker.
    """
    try:
        matches = search_cached(query)
    except Exception:
        matches = []
    return rank_matches(query, matches)


def load_my_list() -> list[str]:
    """The visitor's own watchlist. The browser sends it a moment after the page opens."""
    state = st.session_state
    known = ask_browser(state.get("list_change"), state.get("browser_list"))
    just_arrived = known and not state.get("browser_list") and not state.get("list_change")
    state.browser_list = known
    state.my_list = combine(known, state.get("list_change"), state.get("my_list", []))
    if just_arrived:
        # This run can start before the browser has drawn the first one, and then the boxes would
        # show up empty. Setting them again makes Streamlit send their values again.
        for key in ("page", "query", "compare_input"):
            if key in state:
                state[key] = state[key]
        if state.my_list:  # someone who's been here before: start with their stocks
            state.browse = MY_LIST
            if state.get("compare_input") == ", ".join(PRESETS[CREATORS_LIST]):
                state.compare_input = ", ".join(state.my_list)
    return state.my_list


def change_my_list(ticker: str, save: bool):
    """on_click for the save and remove buttons."""
    st.session_state.list_change = make_change(ticker, save)
    st.toast(f"Saved. Find {plain(ticker)} under Browse, in {MY_LIST}." if save
             else f"Removed {plain(ticker)} from {MY_LIST}.")


def watchlist_button(ticker: str):
    saved = ticker in MY_TICKERS
    full = len(MY_TICKERS) >= MAX_TICKERS and not saved
    st.button("Remove from my watchlist" if saved else "Save to my watchlist", key="save_button",
              disabled=full, on_click=change_my_list, args=(ticker, not saved),
              help=f"Your watchlist is full ({MAX_TICKERS} stocks). Remove one first." if full else None)
    if saved and not (st.session_state.browser_list or {"works": True})["works"]:
        st.caption("Your browser is blocking saved data, so this list will be gone when you close the page.")


def use_preset_ticker():
    """When a quick-pick ticker is clicked, put it in the search box."""
    if st.session_state.quick_pick:
        st.session_state.query = st.session_state.quick_pick


def use_preset_group():
    """When a group is clicked on the Compare page, fill in its tickers."""
    if st.session_state.compare_group:
        st.session_state.compare_input = ", ".join(GROUPS[st.session_state.compare_group])


MY_TICKERS = load_my_list()
GROUPS = {MY_LIST: MY_TICKERS, **PRESETS}

# --------------------------------------------------------- Top navigation
with st.container(key="topbar", horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
    st.html('<h1 class="rc-brand">Stock Report Card</h1>', width="content")
    dark_mode = st.toggle("Dark mode", value=THEME == "dark", width="content")
with st.container(key="topnav"):
    st.segmented_control("Page", PAGES, key="page", on_change=keep_choice, args=("page",),
                         format_func=lambda p: "Terms" if p == "Terms & privacy" else p,  # fits on phones
                         label_visibility="collapsed", width="stretch")
page = st.session_state.page or st.session_state.last_page
period_label = st.session_state.last_period_label
period = PERIODS[period_label]


def period_picker():
    """The one time period setting, used for returns, risk and the charts."""
    st.session_state.period_label = st.session_state.last_period_label  # restore after visiting another page
    st.segmented_control("Returns and risk over the last", list(PERIODS), key="period_label",
                         on_change=keep_choice, args=("period_label",),
                         help="Changes the returns, the worst drop, beta and the Risk grade, plus the "
                              "Returns grade for funds. The other grades always use the latest numbers.")


st.query_params.update(page=page, period=period_label, q=st.session_state.query)


# -------------------------------------------------------------- Report card
def report_card_page():
    st.html(ui.hero_html())
    with st.container(key="searchrow", horizontal=True, vertical_alignment="bottom"):
        st.text_input("Search a company or ticker", key="query", placeholder="e.g. Aritzia or AAPL")
        if "browse" not in st.session_state:
            st.session_state.browse = MY_LIST if MY_TICKERS else CREATORS_LIST
        group = st.selectbox("Browse", list(GROUPS), key="browse", width=160)
    with st.container(key="picks"):
        if GROUPS[group]:
            st.pills("Quick picks", GROUPS[group], key="quick_pick", on_change=use_preset_ticker,
                     label_visibility="collapsed")
        else:
            st.caption("Nothing saved yet. Open a stock and press **Save to my watchlist** under its grades.")

    report, other_matches = st.container(), st.container()  # other_matches sits under the report
    with report:
        show_report(other_matches)


def show_report(other_matches):
    query = st.session_state.query.strip()
    if not query:
        return
    matches = find_stocks(query)
    if not matches:
        st.warning(f'No stocks found for "{plain(query)}". Try the full company name or a ticker.')
        return
    pick = 0
    if len(matches) > 1:
        # An exact ticker is almost always the right one, so the other matches move to the bottom
        # of the page. A name can mean several stocks, so then the choice stays up here.
        exact = matches[0]["symbol"].upper() == query.upper()
        with other_matches if exact else st.container():
            pick = st.selectbox(
                "Not the one you meant? Other matches" if exact else "Matches", range(len(matches)),
                key=f"match_{query}",
                format_func=lambda i: " · ".join(
                    x for x in (matches[i]["symbol"], matches[i]["name"], matches[i]["exchange"]) if x),
            )
    ticker = matches[pick]["symbol"]

    placeholder = st.empty()
    placeholder.html(ui.skeleton_html())  # the shape of the page, until the data arrives
    try:
        info, prices, market_prices, metrics, card = load_stock(ticker, period)
    except Exception as error:
        placeholder.empty()
        st.error(f"Couldn't load {plain(ticker)}: {plain(error)}")
        return
    placeholder.empty()

    day_change = prices.iloc[-1] / prices.iloc[-2] - 1
    fund = is_fund(info)
    parts = ("Fund", info.get("fundFamily")) if fund else (info.get("sector"), info.get("industry"))
    subtitle = " · ".join(x for x in parts if x)
    currency = info.get("currency") or "USD"
    st.html(ui.header_html(info.get("longName") or info.get("shortName") or ticker, ticker, subtitle,
                           prices.iloc[-1], day_change, currency))

    st.html(ui.scorecard_html(card))
    watchlist_button(ticker)
    backup_note({ticker: info["savedOn"]} if "savedOn" in info else {})

    if card["peers"]:
        peers = card["peers"]
        st.caption(f"Profitability and P/E are also compared with {peers['companies']} "
                   f"companies in its {peers['group']}, {plain(peers['name'])}.")

    with st.expander("See every metric behind the grades"):
        rows = [
            {"Category": name, **detail}
            for name, category in card["categories"].items()
            for detail in category["details"]
        ]
        st.dataframe(
            pd.DataFrame(rows), hide_index=True, width="stretch",
            column_order=[c for c in ("Category", "Metric", "Value", "Industry", "Score") if c in rows[0]],
            column_config={"Industry": st.column_config.TextColumn(
                "Industry middle", help="Half the companies in its industry are above this, and half are below."),
                "Score": st.column_config.ProgressColumn(
                min_value=0, max_value=100, format="%.0f")},
        )

    if ticker in WATCHLIST:
        st.caption(f"On the creator's list: {WATCHLIST[ticker]}")

    st.subheader("Performance and risk")
    period_picker()
    excess = round(metrics["annual_return"] - metrics["market_annual_return"], 3) + 0.0  # + 0.0 turns -0.0 into 0.0
    cap_currency = main_currency(currency)  # London prices are in pence, but market caps are in pounds
    foreign = cap_currency != "USD"
    cap_label = ("Fund size" if fund else "Market cap") + (f" ({cap_currency})" if foreign else "")
    cap = info.get("totalAssets") if fund else info.get("marketCap")
    # A stock listed partway through the period only has prices since then, so say so.
    period_start = prices.index[-1] - pd.DateOffset(years=int(period[:-1]))
    is_partial = prices.index[0] > period_start + pd.Timedelta(days=30)
    span = f"since {prices.index[0]:%b %Y}" if is_partial else period_label
    under_a_year = (prices.index[-1] - prices.index[0]).days < 350
    st.html(ui.stats_html([
        (cap_label, ui.format_large_number(cap, cap_currency), None, True),
        (f"{'Total' if under_a_year else 'Yearly'} return · {span}", f"{metrics['annual_return']:.1%}",
         f"{excess:+.1%} vs S&P 500" + (f" in {cap_currency}" if foreign else ""), excess >= 0),
        ("Worst drop", f"{metrics['max_drawdown']:.0%}", None, True),
        ("Beta", f"{metrics['beta']:.2f}",
         "calmer than market" if metrics["beta"] < 1 else "swings more than market", metrics["beta"] < 1),
    ]))

    price_tab, growth_tab, drawdown_tab = st.tabs(["Price", "Growth of $10,000", "Drops from peak"])
    with price_tab:
        st.session_state.chart_range = st.session_state.last_chart_range  # restore after visiting another page
        window = st.segmented_control("Price chart range", list(CHART_RANGES), key="chart_range",
                                      on_change=keep_choice, args=("chart_range",),
                                      label_visibility="collapsed") or st.session_state.last_chart_range
        months = CHART_RANGES[window]
        shown = prices if months is None else prices[prices.index >= prices.index[-1] - pd.DateOffset(months=months)]
        if len(shown) < 2:
            st.caption(f"Not enough trading days for {window}, so this shows the full period.")
            shown = prices
        st.plotly_chart(ui.price_chart(shown, ticker, currency), width="stretch")
    with growth_tab:
        if foreign:
            st.caption(f"Both lines are in {cap_currency}, so changes in the exchange rate don't "
                       "favor either one.")
        st.plotly_chart(
            ui.growth_chart(growth_of_10k(prices), growth_of_10k(market_prices), ticker),
            width="stretch",
        )
    with drawdown_tab:
        st.caption("How far below its highest price the stock was on each day. "
                   "0% means it was at a high.")
        st.plotly_chart(ui.drawdown_chart(drawdown_series(prices)), width="stretch")


# ------------------------------------------------------------------ Compare
def compare_page():
    if "compare_input" not in st.session_state:
        st.session_state.compare_input = ", ".join(MY_TICKERS or PRESETS[CREATORS_LIST])

    st.header("Compare stocks and funds")
    st.text_input("Tickers, separated by commas", key="compare_input",
                  help="Non-US stocks need their exchange suffix, like ATZ.TO for Aritzia. "
                       "Search by name on the Report card page to find it.")
    st.pills("Load a group", [name for name in GROUPS if GROUPS[name]], key="compare_group", on_change=use_preset_group)
    period_picker()

    tickers = [t.strip().upper() for t in st.session_state.compare_input.split(",") if t.strip()]
    rows, saved = [], {}
    with st.spinner("Loading..."):
        for t in dict.fromkeys(tickers + [MARKET_TICKER]):  # dedupe, keep order, add the market
            try:
                info, _, _, metrics, card = load_stock(t, period)
            except Exception as error:
                st.warning(f"Skipped {plain(t)}: {plain(error)}")
                continue
            if "savedOn" in info and (t != MARKET_TICKER or MARKET_TICKER in tickers):
                saved[t] = info["savedOn"]
            # Grades come first so they fit on a phone without scrolling sideways.
            row = {"Ticker": t, "Kind": "Funds" if is_fund(info) else "Stocks", "Overall": card["overall_grade"]}
            row.update({name: c["grade"] for name, c in card["categories"].items()})
            row["Score"] = card["overall_score"]
            row["Company"] = info.get("shortName") or t
            row.update({f"{name} score": c["score"] for name, c in card["categories"].items()})
            row["Yearly return"] = metrics["annual_return_usd"]
            row["Volatility"] = metrics["volatility_usd"]
            rows.append(row)

    if not rows:
        return
    table = pd.DataFrame(rows)
    # SPY is always loaded for the chart, but only ranked when someone typed it in.
    ranked = table[(table["Ticker"] != MARKET_TICKER) | (MARKET_TICKER in tickers)]
    ranked = ranked.sort_values("Score", ascending=False, na_position="last")

    # Stocks and funds are graded on different subjects, so they're ranked separately.
    groups = [(kind, categories, ranked[ranked["Kind"] == kind])
              for kind, categories in (("Stocks", list(CATEGORIES)), ("Funds", list(FUND_CATEGORIES)))]
    groups = [group for group in groups if len(group[2])]
    if not groups:  # every ticker was skipped
        return
    for kind, categories, group in groups:
        st.subheader(kind)
        compare_table(group, categories)
    backup_note(saved, name_them=True)

    st.subheader("Risk vs. return")
    st.caption("Each dot is a stock or fund. Higher is better return, further right is a bumpier ride. "
               "The gray diamond is the S&P 500, so anything above and left of it beat the "
               "market with less risk. Everything here is converted to US dollars, so different "
               "countries can be compared.")
    st.plotly_chart(ui.risk_return_chart(table), width="stretch")

    st.subheader("Strengths at a glance")
    st.caption("Each shape shows four subject scores. The bigger the shape, the better "
               "the all-round grade. Click names in the legend to hide or show them.")
    for tab, (_, categories, group) in zip(st.tabs([kind for kind, _, _ in groups]), groups, strict=True):
        with tab:
            st.plotly_chart(ui.radar_chart(group, categories), width="stretch")


def compare_table(group: pd.DataFrame, categories: list[str]):
    """The top three and the full table for one kind (stocks or funds)."""
    top_three = ui.top_three_html(group)
    if top_three:  # empty when nothing has an overall grade
        st.html(top_three)
    columns = ["Ticker", "Overall", *categories, "Score", "Company", "Yearly return", "Volatility"]
    st.dataframe(
        group[columns].style.map(ui.grade_cell_style, subset=["Overall", *categories]),
        hide_index=True, width="stretch",
        column_config={
            "Ticker": st.column_config.TextColumn(width=72, pinned=True),
            "Overall": st.column_config.TextColumn("All", width=48, help="Overall grade"),
            "Growth": st.column_config.TextColumn(width=58),
            "Profitability": st.column_config.TextColumn("Profit", width=54, help="Profitability"),
            "Valuation": st.column_config.TextColumn("Value", width=54, help="Valuation"),
            "Fees": st.column_config.TextColumn(width=50),
            "Diversification": st.column_config.TextColumn("Spread", width=58, help="Diversification"),
            "Returns": st.column_config.TextColumn(width=60),
            "Risk": st.column_config.TextColumn(width=48),
            "Score": st.column_config.ProgressColumn(width=120, min_value=0, max_value=100, format="%.0f"),
            "Company": st.column_config.TextColumn("Name", width=190),
            "Yearly return": st.column_config.NumberColumn("Yearly return (USD)", format="percent"),
            "Volatility": st.column_config.NumberColumn("Volatility (USD)", format="percent"),
        },
    )


# -------------------------------------------------------------- Methodology
def methodology_page():
    st.header("Why I built this")
    st.markdown(WHY_I_BUILT_THIS)
    st.header("How the grading works")
    st.markdown(
        """
Each metric gets a **score from 0 to 100** based on where it falls between a
"worst" and a "best" cutoff. Each category is the average of its metrics, and
the overall grade is the average of the four categories.

For companies, **half of the profit margin, return on equity and P/E scores** come from comparing
them with their own industry: beating 70% of it scores 70. That way a grocery chain, which
keeps 2 or 3 cents of each dollar, isn't graded as if it sold software.
"""
    )
    st.html(ui.grade_table_html())
    st.caption("If a stock gets an A or B overall but a D or F in one subject, the verdict says so, "
               'like "Strong, but risky".')
    for title, categories in (("Cutoffs for stocks", CATEGORIES), ("Cutoffs for funds", FUND_CATEGORIES)):
        st.subheader(title)
        st.dataframe(pd.DataFrame([
            {"Category": name, "Metric": label,
             "Worst (score 0)": format_value(worst, kind), "Best (score 100)": format_value(best, kind)}
            for name, rules in categories.items()
            for label, _, worst, best, kind in rules
        ]), hide_index=True, width="stretch")
    st.markdown(
        """
**Growth:** did the company sell more and earn more in its latest quarter than in the same
quarter a year earlier?

**Profitability:** how much of each sales dollar becomes profit (margin), and how
well it uses shareholders' money (return on equity).

**Valuation:** how much you pay for each dollar of profit or sales (P/E, P/S). Lower is cheaper.

**Risk:** volatility (daily swings), worst drop from a peak, and beta (how much the
stock moves when the S&P 500 moves). Exchanges in Asia and Europe close before New York, so stocks
there react to part of a US move the next day. Their beta counts both days.

**Why these cutoffs.** Each one is my own call, based on what's normal for a big
US company:

- **Profit margin, best at 25%.** S&P 500 companies have kept about 11 to 13 cents of each
  sales dollar as profit in recent years (less over the long run), so 25% is about double that. Zero or less scores 0.
- **Revenue growth, best at 25% a year.** Most large companies grow in the single digits,
  so 25% is fast. Shrinking scores 0.
- **P/E, best at 12 and worst at 40.** The S&P 500 has averaged around 16 over the long
  run. Under 12 is cheap; over 40 means investors are paying for a lot of growth that
  hasn't happened yet. A company losing money gets the worst score.
- **Volatility, best at 15% a year.** That's close to how much the S&P 500 itself swings
  in a typical year. At 60%, the price can halve or double within a year.

**How industries are compared.** I use US-listed companies worth over $1 billion, or over
$300 million in industries with too few of those. If there still aren't 8, the company is
compared with its whole sector. A dash under "Industry middle" means too few of them had that
number, like a P/E when most of them lose money, so only the fixed cutoffs count.

- **Why only half?** If a whole industry is overpriced, its cheapest stock can still be a bad deal,
  and beating other companies that lose money isn't the same as making money. The fixed
  cutoffs keep the grades honest. Losing money always scores 0.
- **What isn't compared:** growth and risk, because a big price drop hurts the same in any
  industry, and price-to-sales, because the companies that keep the most profit deserve a higher one.

**Funds are graded differently.** An index fund like SPY has no sales or profit of its own.
I first left funds without a grade, because on risk alone they beat every real company. Now
they get their own four subjects, and the Compare page ranks them apart from stocks:

- **Fees, best at 0.10% a year.** Broad index funds cost about that or less. At 1%, a
  $10,000 investment costs about $100 every year, whether it goes up or down.
- **Diversification.** The share in its biggest industry (best at 20%) and in its 10 biggest
  companies (best at 20%). If a fund holds other funds, the app looks inside those. It doesn't
  look at countries, so a fund with only Canadian or US companies doesn't lose marks for that.
- **Returns, best at 12% a year.** That's a little above the S&P 500's long-run average of about
  10%. This depends a lot on the time period you pick, and past returns don't predict future ones.
- **Risk.** The same as for stocks. Most broad funds do well, because owning lots of
  companies smooths out the bumps.

The cutoffs are meant for funds that own stocks. Bond and gold funds have no companies to
spread across, so they get grades for the other subjects but no overall grade.

**Currencies.** Non-US stocks are compared with the S&P 500 in the stock's own currency, so a
change in the exchange rate doesn't look like the stock beating or losing to the market. The
Compare page converts everything to US dollars instead, so its returns can differ a little
from the report card. Grades are the same on both.

**When Yahoo's numbers disagree.** If a company's profit margin doesn't match its own profit
and sales figures, it shows "Conflicting data" and isn't graded.

**Limitations:** the cutoffs are general rules of thumb, and Yahoo's industries can mix
quite different companies. A good grade doesn't mean the price will go up.
"""
    )
    saved = load_industries().get("saved")
    if saved:
        st.caption(f"Industry numbers are from {pd.Timestamp(saved):%B %Y}.")


# ---------------------------------------------------------- Terms & privacy
def terms_page():
    st.header("Terms and privacy")
    st.caption("Last updated December 31, 2026")
    st.markdown(
        """
**What this is.** Stock Report Card is a student project that turns public market data
into letter grades. It's for learning. Nothing here is financial advice, a recommendation
to buy or sell anything, or a promise about how a stock will do.

**Where the numbers come from.** Prices and company data come from Yahoo Finance through
the open-source yfinance library. That data can be late, missing or wrong, and the grades
are only as good as the data behind them. Yahoo's data is meant for personal use, so please
don't scrape this site or resell what it shows.

**What the app collects.** Nothing that identifies you. There are no accounts, no sign-ups
and no ads, and the app doesn't add any tracking or analytics of its own (Streamlit's usage
stats are switched off). What you type in the search box is sent to Yahoo Finance to
look up the stock, and it shows up in the page address so links can be shared. Your
dark or light mode choice and your watchlist are saved in your own browser. The app reads the
watchlist while you're using it, but doesn't keep a copy. Clearing your browser's data deletes it.

**Hosting.** The app runs on Streamlit Community Cloud. Streamlit keeps its own server logs,
and if you're signed in to Streamlit it may show the app owner that you viewed the app. That
part is covered by Streamlit's privacy policy, not this page.

**Questions or problems.** Open an issue on the
[GitHub repository](https://github.com/gregorytruong/stock-report-card/issues).
"""
    )


{"Report card": report_card_page, "Compare": compare_page, "Methodology": methodology_page,
 "Terms & privacy": terms_page}[page]()

# ------------------------------------------------------------------- Footer
st.caption("For learning purposes only. Not financial advice.")
if dark_mode != (THEME == "dark"):
    switch_theme("dark" if dark_mode else "light")
elif st.query_params.get("theme") in ("dark", "light"):
    switch_theme(THEME)  # a shared link with ?theme= : bring Streamlit's own theme in line
