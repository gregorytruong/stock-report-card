# Stock Report Card

[![Tests](https://github.com/gregorytruong/stock-report-card/actions/workflows/tests.yml/badge.svg)](https://github.com/gregorytruong/stock-report-card/actions/workflows/tests.yml)
[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://stock-report-card.streamlit.app)

**Live demo: [stock-report-card.streamlit.app](https://stock-report-card.streamlit.app)**

Type in a company or a fund, get a report card. The app pulls the stock from Yahoo Finance (US or
not: Aritzia on the Toronto exchange works too) and grades it **A to F** in four subjects:
**growth, profitability, valuation and risk**. Each grade comes with a one-line comment,
and the risk numbers are measured against the S&P 500.

I built it to practice the kind of breakdown an equity analyst writes up: pick a few
numbers that matter, set clear cutoffs, and explain the result in plain English. It doesn't
try to predict prices.

## Why I built this

I wanted to open a TFSA and stop leaving my money in a savings account where it barely
grew. Before putting money into a stock, I wanted a quick way to tell whether the company
behind it was actually any good. So I picked four things analysts look at, set a cutoff for
each, and made the app explain every grade in plain English. The app opens on my own list,
which is the mix of stocks and index funds I actually follow.

## What's in it

- **Report card:** an overall grade, a grade and comment for each subject, and every
  metric behind them if you want to check the math.
- **Growth of $10,000:** what $10k in the stock would be worth today next to the same
  amount in the S&P 500.
- **Drops from peak:** how far the stock fell below its high, day by day.
- **Compare:** rank a list of tickers, with a risk vs. return chart.
- **My watchlist:** save up to 20 stocks and funds. The list stays in your own browser, so there's
  no account, but it doesn't follow you to another device.
- **Creator's list:** Nvidia, Micron, Vistra, Oklo and three index funds, each with a note on
  why it's there. The Methodology page explains why I picked each cutoff.
- **Dark and light mode**, and links that keep your stock, page and time period.

## How the grading works

| Category | Metrics | What it tells you |
|---|---|---|
| Growth | Revenue growth, earnings growth | Is the business getting bigger? |
| Profitability | Profit margin, return on equity | Does it actually make money? |
| Valuation | P/E (trailing + forward), price-to-sales | Is the stock cheap or expensive for what it earns? |
| Risk | Volatility, max drawdown, beta | How bumpy is the ride? |

Funds have no sales or profit of their own, so they get different subjects, and the Compare
page ranks them separately:

| Category | Metrics | What it tells you |
|---|---|---|
| Fees | Expense ratio | How much does it cost to own? |
| Diversification | Share in its biggest industry and 10 biggest companies | Is the money spread out? |
| Returns | Average yearly return | How has it done? |
| Risk | Same as for stocks | How bumpy is the ride? |

For funds that hold other funds (like VFV and XEQT), the app looks inside those to find the
real companies.

Each metric is scaled to a **0-100 score** between a "worst" and "best" cutoff.
For companies, half of the profit margin, return on equity and P/E scores come from ranking
them against their own industry, so a grocery chain isn't graded like a software company.
Categories average their metrics, and the overall grade averages the categories.
Risk metrics are calculated from 5 years of daily prices; the other metrics come
from Yahoo Finance company data.
Exchanges in Asia and Europe close before New York, so beta for stocks there counts the
S&P 500's move on the same day and the day before.

## Tech stack

- **Python** with **pandas** and **NumPy** for the calculations
- **yfinance** to pull market data from Yahoo Finance
- **Streamlit** for the web app, **Plotly** for interactive charts
- **pytest** for unit tests that check the financial math

## Project structure

```
app.py               Web app: layout, charts, tabs
src/data.py          Downloads prices and company info
src/backup.py        Saved company data for when Yahoo won't send it
src/industries.py    What's normal in each industry
src/watchlist.py     Each visitor's own watchlist, kept in their browser
src/overseas.py      Big companies outside the US that have a saved copy
src/presets.py       The suggested stocks and funds
src/metrics.py       Financial math (returns, volatility, drawdown, beta)
src/grading.py       Converts metrics into scores and letter grades
src/ui.py            Both themes, the report card layout and chart styling
.streamlit/          App theme (colors and fonts)
tests/               Unit tests on made-up data with known answers
```

## Run it yourself

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
streamlit run app.py
```

Run the tests with `pytest` and the linter with `ruff check .`.
Both run automatically on every push and pull request via GitHub Actions.

## Deploy it for free

The app runs on [Streamlit Community Cloud](https://streamlit.io/cloud) with no changes:

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with your GitHub account.
2. Click **Create app**, pick this repository, branch `main`, and main file `app.py`.
3. Under **Advanced settings**, choose Python 3.13, then click **Deploy**.

Streamlit installs `requirements.txt` and reads the theme from `.streamlit/config.toml`.
Every push to `main` redeploys the site automatically. Yahoo Finance sometimes rate-limits
shared cloud servers; the app caches data for an hour to keep requests low, and shows a
clear error if a download fails.

When Yahoo refuses company data, the suggested stocks and funds, the 500 biggest companies on US
exchanges and about 200 big ones on exchanges like Toronto, Tokyo and London use the copy in
`data/backup.json`, and the page shows the date it was saved. Copies older than 120 days aren't used. To save a fresh copy, then commit it:

```bash
python -m scripts.update_backup
```

## Limitations and next steps

- The cutoffs are general rules of thumb, and Yahoo's industries can mix quite different
  companies. Growth and risk aren't compared by industry.
- The industry numbers in `data/industries.json` don't update by themselves. To refresh them,
  run `python -m scripts.update_industries` and commit the result (it changes grades a little).
- Non-US stocks are compared with the S&P 500 in their own currency, using Yahoo's daily
  exchange rates. The Compare page converts everything to US dollars.
- Yahoo Finance data can be missing for some tickers (ETFs have no profit margin, for example).
- Good grades don't mean the price will go up. Nothing here is financial advice; see the
  Terms & privacy page in the app.
