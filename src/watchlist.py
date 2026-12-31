"""Each visitor's own watchlist, kept in their browser. Nothing is stored on the server.

The browser has the only real copy. When someone saves or removes a stock, the app sends that
one change, the browser makes it, and then it sends the whole list back. Sending changes
instead of lists means two open tabs can't overwrite each other.
"""

import re
import uuid

import streamlit as st

MAX_TICKERS = 20  # the Compare page loads them all at once
TICKER = re.compile(r"[A-Z0-9^][A-Z0-9.^=-]{0,14}")

# data.change is the last change made in this visit, or null. data.known is what the browser sent
# last, so it only sends the list again when something is different. A first-time visitor has
# nothing to send, which saves them a needless refresh.
JS = """
export default function ({ data, setStateValue }) {
  const KEY = "stockReportCardWatchlist";
  const { change, known, max } = data;
  let tickers = [], works = true;
  try {
    const saved = JSON.parse(window.localStorage.getItem(KEY) || "[]");
    tickers = Array.isArray(saved) ? saved.filter((t) => typeof t === "string") : [];
  } catch (e) { works = !(e instanceof DOMException); }  // blocked storage, not just a broken list
  if (change && (!known || known.done !== change.id)) {
    tickers = tickers.filter((t) => t !== change.ticker);
    if (change.save) tickers = [...tickers, change.ticker].slice(-max);
    try { window.localStorage.setItem(KEY, JSON.stringify(tickers)); } catch (e) { works = false; }
  }
  const now = { tickers, works, done: change ? change.id : null };
  const same = known && known.works === works && known.done === now.done
    && JSON.stringify(known.tickers) === JSON.stringify(tickers);
  if (!same && (known || change || tickers.length)) setStateValue("saved", now);
}
"""


def clean(tickers) -> list[str]:
    """Keep only things that look like tickers. The list comes from the browser, where anyone can edit it."""
    if not isinstance(tickers, (list, tuple)):
        return []
    good = [t for t in tickers if isinstance(t, str) and TICKER.fullmatch(t)]
    return list(dict.fromkeys(good))[:MAX_TICKERS]


def make_change(ticker: str, save: bool) -> dict:
    return {"id": uuid.uuid4().hex, "ticker": ticker, "save": save}


def combine(known: dict | None, change: dict | None, earlier: list[str]) -> list[str]:
    """The list to show right now.

    known is what the browser sent last. Until it confirms the latest change, or if it can't save
    anything (like in some private windows), the change is made to the earlier list instead.
    """
    if known and known.get("works") and (not change or known.get("done") == change["id"]):
        return clean(known.get("tickers"))
    if not change:
        return earlier
    tickers = [t for t in earlier if t != change["ticker"]]
    return clean([*tickers, change["ticker"]] if change["save"] else tickers)


def ask_browser(change: dict | None, known: dict | None) -> dict | None:
    """Send the latest change to the browser and get back what it sent last (None if nothing yet)."""
    component = st.components.v2.component("watchlist", js=JS)
    result = component(key="watchlist_store", height=0, on_saved_change=lambda: None,
                       data={"change": change, "known": known, "max": MAX_TICKERS})
    return result.saved
