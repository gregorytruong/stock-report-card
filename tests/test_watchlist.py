"""Checks the visitor's own watchlist. The browser is replaced with a pretend one."""

import pytest

import src.watchlist as watchlist
from src.presets import CREATORS_LIST, MY_LIST
from src.watchlist import MAX_TICKERS, clean, combine, make_change
from tests.test_app_smoke import fake_yahoo, page_html, run_app  # noqa: F401 (fake_yahoo runs by itself)


class PretendBrowser:
    """Does what the JavaScript in watchlist.py does."""

    def __init__(self, tickers=(), works=True):
        self.tickers, self.works, self.sent = list(tickers), works, None

    def __call__(self, change, known):
        answer = self.sent  # the app gets what was sent last, then the browser reacts
        if change and (not self.sent or self.sent["done"] != change["id"]):
            self.tickers = [t for t in self.tickers if t != change["ticker"]]
            if change["save"]:
                self.tickers.append(change["ticker"])
        if self.tickers or change or known:
            self.sent = {"tickers": list(self.tickers), "works": self.works, "done": change and change["id"]}
        return answer


@pytest.fixture
def open_app(monkeypatch):
    def open_with(browser, **query):
        monkeypatch.setattr(watchlist, "ask_browser", browser)
        return run_app(**query).run()  # the browser's answer makes the page run again
    return open_with


def test_clean_only_keeps_tickers():
    messy = ["AAPL", "AAPL", "VFV.TO", "BRK-B", "^GSPC", 5, None, "", "<b>hi</b>", "a b", "[x](http://y)", "A" * 16]
    assert clean(messy) == ["AAPL", "VFV.TO", "BRK-B", "^GSPC"]
    assert clean("AAPL") == clean(None) == clean({"a": 1}) == []
    assert len(clean([f"T{n}" for n in range(50)])) == MAX_TICKERS


def test_combine_shows_a_change_before_the_browser_confirms_it():
    add = make_change("KO", save=True)
    before = {"tickers": ["AAPL"], "works": True, "done": None}
    after = {"tickers": ["AAPL", "PEP", "KO"], "works": True, "done": add["id"]}  # PEP came from another tab
    assert combine(None, None, []) == []
    assert combine(before, None, []) == ["AAPL"]
    assert combine(before, add, ["AAPL"]) == ["AAPL", "KO"]
    assert combine(after, add, ["AAPL", "KO"]) == ["AAPL", "PEP", "KO"]
    assert combine(before, make_change("AAPL", save=False), ["AAPL"]) == []


def test_new_visitor_starts_with_the_creators_list(open_app):
    at = open_app(PretendBrowser(), q="AAPL")
    assert not at.exception
    assert at.selectbox(key="browse").value == CREATORS_LIST
    assert at.button(key="save_button").label == "Save to my watchlist"
    at.selectbox(key="browse").set_value(MY_LIST).run()
    assert not at.exception
    assert any("Nothing saved yet" in c.value for c in at.caption)


def test_save_then_remove(open_app):
    browser = PretendBrowser()
    at = open_app(browser, q="AAPL")
    at.button(key="save_button").click().run()
    assert browser.tickers == ["AAPL"]
    assert at.button(key="save_button").label == "Remove from my watchlist"
    assert "Saved" in at.toast[0].value
    at.run()
    assert at.button(key="save_button").label == "Remove from my watchlist"
    assert at.selectbox(key="browse").value == CREATORS_LIST  # saving doesn't interrupt browsing
    at.button(key="save_button").click().run()
    assert browser.tickers == []
    assert at.button(key="save_button").label == "Save to my watchlist"


def test_returning_visitor_starts_with_their_own_list(open_app):
    at = open_app(PretendBrowser(["LOSS", "ATZ.TO"]), q="AAPL")
    assert at.selectbox(key="browse").value == MY_LIST
    assert list(at.pills(key="quick_pick").options) == ["LOSS", "ATZ.TO"]
    assert "Apple" in page_html(at)  # a link to a stock still opens that stock


def test_search_box_is_sent_again_when_the_list_arrives(monkeypatch):
    """The list can arrive before the search box is drawn. Without this it showed up empty."""
    monkeypatch.setattr(watchlist, "ask_browser", PretendBrowser(["AAPL"]))
    at = run_app(q="AAPL")
    at.run()  # the list arrives
    assert at.text_input(key="query").proto.set_value
    at.button(key="save_button").click().run()  # removes the only stock
    assert at.text_input(key="query").value == "AAPL"
    assert at.button(key="save_button").label == "Save to my watchlist"


def test_compare_page_opens_with_their_own_list(open_app):
    at = open_app(PretendBrowser(["LOSS", "ATZ.TO"]), page="Compare")
    assert at.text_input(key="compare_input").value == "LOSS, ATZ.TO"
    assert MY_LIST in at.pills(key="compare_group").options
    new = open_app(PretendBrowser(), page="Compare")
    assert new.text_input(key="compare_input").value.startswith("NVDA, MU")
    assert MY_LIST not in new.pills(key="compare_group").options


def test_full_list_and_blocked_browser_are_explained(open_app):
    at = open_app(PretendBrowser([f"T{n}" for n in range(MAX_TICKERS)]), q="AAPL")
    assert at.button(key="save_button").disabled
    at = open_app(PretendBrowser(works=False), q="AAPL")
    at.button(key="save_button").click().run()
    at.run()
    assert at.button(key="save_button").label == "Remove from my watchlist"  # works until the page closes
    assert any("blocking saved data" in c.value for c in at.caption)
