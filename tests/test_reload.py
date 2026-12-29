"""Checks that a deployed update replaces the old code still in the server's memory."""

import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import src
import src.data as data

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture(autouse=True)
def restore_modules():
    before = {name: m for name, m in sys.modules.items() if name == "src" or name.startswith("src.")}
    yield
    for name in [m for m in sys.modules if m == "src" or m.startswith("src.")]:
        del sys.modules[name]
    sys.modules.update(before)


def open_terms_page():  # the one page that doesn't download anything
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["page"] = "Terms & privacy"
    return at.run()


def test_old_code_in_memory_is_replaced(monkeypatch):
    monkeypatch.setattr(src, "LOADED_AT", 0)  # loaded long before the files last changed
    monkeypatch.delattr(data, "get_fund_makeup")  # the old version doesn't have this function
    assert not open_terms_page().exception
    assert sys.modules["src.data"] is not data


def test_up_to_date_code_is_left_alone():
    assert not open_terms_page().exception
    assert sys.modules["src.data"] is data
