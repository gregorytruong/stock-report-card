"""Checks that companies are compared with their own industry."""

import json
import math

import numpy as np
import pandas as pd
import pytest

import src.industries as industries
from scripts import update_industries
from src.grading import build_report_card, score_against_peers
from src.industries import METRICS, find_peers
from src.presets import PRESETS

DATA = json.loads(industries.INDUSTRIES_FILE.read_text(encoding="utf-8"))
# 0%, 1%, ... 10% margins, and P/Es of 10, 12, ... 30.
PEERS = {"name": "Grocery Stores", "group": "industry", "companies": 11,
         "profit_margin": [n / 100 for n in range(11)], "trailing_pe": list(range(10, 31, 2))}


def test_saved_numbers_are_complete_and_in_order():
    assert len(DATA["sectors"]) == 11 and len(DATA["industries"]) > 80
    assert "Shell Companies" not in DATA["industries"]
    for group in [*DATA["sectors"].values(), *DATA["industries"].values()]:
        assert group["companies"] >= update_industries.MIN_COMPANIES
        for metric in METRICS.keys() & group.keys():
            assert len(group[metric]) == 11 and group[metric] == sorted(group[metric])
    # A few things that are true of these industries in any year.
    margin = {name: group["profit_margin"][5] for name, group in DATA["industries"].items()
              if "profit_margin" in group}
    assert margin["Grocery Stores"] < 0.05 < margin["Software - Application"] < margin["Banks - Regional"]


def test_every_suggested_company_has_peers():
    backup = json.loads((industries.INDUSTRIES_FILE.parent / "backup.json").read_text(encoding="utf-8"))
    for ticker in {t for group in PRESETS.values() for t in group}:
        info = backup[ticker]["info"]
        assert info["quoteType"] == "ETF" or find_peers(info), ticker


@pytest.mark.parametrize("name", ["Software - Application", "Software—Application", "Software \u2013 Application"])
def test_industry_is_found_however_yahoo_writes_the_dash(name):
    assert find_peers({"industry": name, "sector": "Technology"})["group"] == "industry"


def test_small_or_unknown_industries():
    peers = find_peers({"industry": "Something Tiny", "sector": "Technology"})
    assert (peers["name"], peers["group"]) == ("Technology", "sector")
    assert find_peers({}) is None
    assert find_peers({"industry": None, "sector": "Nonsense"}) is None


def test_missing_file_means_no_comparison(monkeypatch, tmp_path):
    monkeypatch.setattr(industries, "INDUSTRIES_FILE", tmp_path / "nothing.json")
    assert find_peers({"industry": "Semiconductors", "sector": "Technology"}) is None


@pytest.mark.parametrize("metric, value, expected", [
    ("profit_margin", 0.07, 70), ("profit_margin", 0.075, 75), ("profit_margin", 0.5, 100),
    ("profit_margin", -0.01, 0), ("profit_margin", None, None),
    ("trailing_pe", 14, 80), ("trailing_pe", 5, 100), ("trailing_pe", 90, 0), ("trailing_pe", math.inf, 0),
    ("forward_pe", 14, None),  # these peers have no forward P/E
    ("volatility", 0.2, None), ("price_to_sales", 1, None),  # never compared
])
def test_score_against_peers(metric, value, expected):
    score = score_against_peers(value, metric, PEERS)
    assert score == (None if expected is None else pytest.approx(expected))


def test_losing_less_than_a_losing_industry_still_scores_zero():
    assert score_against_peers(-0.05, "profit_margin", {"profit_margin": list(np.linspace(-0.5, 0, 11))}) == 0


def test_half_the_score_comes_from_the_industry():
    metrics = {"profit_margin": 0.05, "revenue_growth": 0.125}
    alone = build_report_card(metrics)
    compared = build_report_card(metrics, peers=PEERS)
    # A 5% margin is 20 on the fixed cutoffs (0% to 25%), and beats 50% of these peers.
    assert alone["categories"]["Profitability"]["score"] == pytest.approx(20)
    assert compared["categories"]["Profitability"]["score"] == pytest.approx(35)
    assert compared["categories"]["Growth"]["score"] == alone["categories"]["Growth"]["score"]
    margin, equity = compared["categories"]["Profitability"]["details"]
    assert margin["Industry"] == "5.0%" and equity["Industry"] == "–"
    assert "Industry" not in alone["categories"]["Profitability"]["details"][0]


def test_summarize_uses_smaller_companies_only_when_it_has_to():
    def rows(industry, sector, sizes):
        return [{"industry": industry, "sector": sector, "market_cap": size, "profit_margin": n / 100,
                 "return_on_equity": 0.1, "trailing_pe": -5 if n else 12, "forward_pe": 10 + n}
                for n, size in enumerate(sizes)]
    table = pd.DataFrame(rows("Big", "One", [5e9] * 9 + [4e8] * 9) + rows("Mixed", "Two", [5e9] * 3 + [4e8] * 6)
                         + rows("Tiny", "Two", [5e9] * 3))
    result = update_industries.summarize(table)
    assert result["industries"].keys() == {"Big", "Mixed"}
    assert result["industries"]["Big"]["companies"] == 9 and result["industries"]["Mixed"]["companies"] == 9
    assert result["industries"]["Big"]["profit_margin"][5] == pytest.approx(0.04)
    assert "trailing_pe" not in result["industries"]["Big"]  # only one has profits
