"""Turns raw metrics into 0-100 scores and A-F letter grades."""

import math

import numpy as np

from src.industries import METRICS as INDUSTRY_METRICS

# Each rule is: (label, metric key, worst value, best value, display format).
# A metric at its "worst" value scores 0, at its "best" scores 100, and values
# in between are scaled in a straight line. When worst > best (like P/E),
# lower numbers are better. The cutoffs are rough rules of thumb from common
# analyst benchmarks, not official standards. Profitability and P/E are also compared with the
# company's industry, and that counts for half of their score (see score_against_peers).
CATEGORIES = {
    "Growth": [
        ("Revenue growth (quarter vs. a year ago)", "revenue_growth", 0.00, 0.25, "pct"),
        ("Earnings growth (quarter vs. a year ago)", "earnings_growth", -0.10, 0.30, "pct"),
    ],
    "Profitability": [
        ("Profit margin", "profit_margin", 0.00, 0.25, "pct"),
        ("Return on equity", "return_on_equity", 0.00, 0.30, "pct"),
    ],
    "Valuation": [
        ("P/E ratio (past 12 months)", "trailing_pe", 40, 12, "ratio"),
        ("P/E ratio (next 12 months)", "forward_pe", 35, 10, "ratio"),
        ("Price-to-sales", "price_to_sales", 15, 1, "ratio"),
    ],
    "Risk": [
        ("Volatility (yearly)", "volatility", 0.60, 0.15, "pct"),
        ("Worst drop from peak", "max_drawdown", -0.70, -0.15, "pct"),
        ("Beta vs S&P 500", "beta", 2.0, 0.8, "ratio"),
    ],
}

# Funds have no sales or profit of their own, so they get different subjects. Risk is the same.
FUND_CATEGORIES = {
    "Fees": [
        ("Yearly fee (expense ratio)", "fee", 0.0100, 0.0010, "fee"),
    ],
    "Diversification": [
        ("Share in its biggest industry", "biggest_sector", 0.60, 0.20, "pct"),
        ("Share in its 10 biggest companies", "top_ten", 0.70, 0.20, "pct"),
    ],
    "Returns": [
        ("Average yearly return", "graded_return", 0.00, 0.12, "pct"),
    ],
    "Risk": CATEGORIES["Risk"],
}

# Funds need all four: the cutoffs are meant for stock funds, and a gold or bond fund (which
# has no companies to spread across) would otherwise get an A without anyone checking that.
# For each kind: its categories, how many need data for an overall grade, and which ones
# matter so much that at least one of them has to be there.
KINDS = {
    "stock": (CATEGORIES, 2, ("Growth", "Profitability")),
    "fund": (FUND_CATEGORIES, 4, tuple(FUND_CATEGORIES)),
}

# One plain-English sentence per category and grade, so the comment always fits the letter.
SUMMARIES = {
    "Growth": {
        "A": "Sales and profits are growing quickly.",
        "B": "Growing at a healthy pace.",
        "C": "Growing at a moderate pace.",
        "D": "Weak growth: sales or profits aren't rising much.",
        "F": "Barely growing, or shrinking.",
    },
    "Profitability": {
        "A": "Keeps a large share of its sales as profit.",
        "B": "Solidly profitable.",
        "C": "Decently profitable.",
        "D": "Profits are on the low side.",
        "F": "Keeps little of its sales as profit, or is losing money.",
    },
    "Valuation": {
        "A": "The price looks cheap compared to what the company earns.",
        "B": "The price looks reasonable compared to what the company earns.",
        "C": "The price is a little high compared to what the company earns.",
        "D": "The price looks expensive compared to what the company earns.",
        "F": "Very expensive: investors are paying a lot for each dollar of profit, "
             "usually because they expect big future growth.",
    },
    "Fees": {
        "A": "Very cheap to own.",
        "B": "Cheap to own.",
        "C": "Fees are middling. Similar funds may cost less.",
        "D": "Fees are on the high side.",
        "F": "Expensive to own. High fees eat into your money every year.",
    },
    "Diversification": {
        "A": "Spread across many companies and industries.",
        "B": "Well spread out, with a tilt toward its biggest holdings.",
        "C": "A big share sits in one industry or a few large companies.",
        "D": "Concentrated: a lot rides on one industry or a few companies.",
        "F": "Very concentrated in one industry or a few companies.",
    },
    "Returns": {
        "A": "Strong returns over this time period.",
        "B": "Good returns over this time period.",
        "C": "Decent returns over this time period.",
        "D": "Low returns over this time period.",
        "F": "Little or no growth over this time period.",
    },
    "Risk": {
        "A": "The price has been relatively steady.",
        "B": "The price has been fairly steady.",
        "C": "A normal amount of ups and downs.",
        "D": "Bigger price swings than most stocks.",
        "F": "Big price swings and deep drops. Expect a bumpy ride.",
    },
}
NO_DATA_SUMMARY = "Yahoo Finance doesn't have this data."
NO_HOLDINGS_SUMMARY = ("Yahoo Finance doesn't list its companies (normal for bond and gold funds), "
                       "so there's no overall grade.")
LOSING_MONEY_SUMMARY = "The company is losing money, so there are no profits to back up the price."


def score_metric(value, worst, best):
    """Scale a value to 0-100 between its worst and best cutoffs."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if math.isinf(value):
        return 0.0
    score = (value - worst) / (best - worst) * 100
    return max(0.0, min(100.0, score))


def score_against_peers(value, metric, peers):
    """How much of its industry a company beats, from 0 to 100. None when there's nothing to compare.

    Losing money always scores 0, even in an industry where most companies lose money.
    """
    spread = (peers or {}).get(metric)
    if value is None or not spread or metric not in INDUSTRY_METRICS:
        return None
    if value <= 0 or math.isinf(value):
        return 0.0
    share_below = float(np.interp(value, spread, np.linspace(0, 100, len(spread))))
    return 100 - share_below if INDUSTRY_METRICS[metric] else share_below  # a lower P/E is better


def letter_grade(score):
    if score is None:
        return "N/A"
    score = round(score)  # the page shows whole numbers, so 64.6 is shown as 65 and has to be a B
    if score >= 80:
        return "A"
    if score >= 65:
        return "B"
    if score >= 50:
        return "C"
    if score >= 35:
        return "D"
    return "F"


def summary_for(category, score):
    if score is None:
        return NO_HOLDINGS_SUMMARY if category == "Diversification" else NO_DATA_SUMMARY
    return SUMMARIES[category][letter_grade(score)]


def _is_losing_money(metrics):
    """True when neither P/E ratio has any profit behind it (see _clean_pe in metrics.py)."""
    trailing, forward = metrics.get("trailing_pe"), metrics.get("forward_pe")
    return trailing == math.inf and forward in (None, math.inf)


def format_value(value, kind):
    if value is None:
        return "No data"
    if math.isinf(value):
        return "N/A (losing money)"
    return {"pct": f"{value:.1%}", "fee": f"{value:.2%}"}.get(kind, f"{value:.2f}")


def _average(scores):
    scores = [s for s in scores if s is not None]
    return sum(scores) / len(scores) if scores else None


def build_report_card(metrics: dict, kind: str = "stock", peers: dict | None = None) -> dict:
    """Score every category and the stock or fund overall. kind is "stock" or "fund".

    peers is the company's industry (see find_peers). Without it, only the fixed cutoffs count.

    Returns {"categories": {name: {...}}, "overall_score": float, "overall_grade": str, "peers": {...}}.
    """
    all_rules, min_categories, key_categories = KINDS[kind]
    categories = {}
    for name, rules in all_rules.items():
        details = []
        for label, key, worst, best, display in rules:
            value = metrics.get(key)
            detail = {
                "Metric": label,
                "Value": "Conflicting data" if key in metrics.get("conflicts", ())
                else format_value(value, display),
                "Score": _average([score_metric(value, worst, best), score_against_peers(value, key, peers)]),
            }
            if peers:
                spread = peers.get(key) if key in INDUSTRY_METRICS else None
                detail["Industry"] = format_value(spread[len(spread) // 2], display) if spread else "–"
            details.append(detail)
        category_score = _average(d["Score"] for d in details)
        summary = summary_for(name, category_score)
        if name == "Valuation" and _is_losing_money(metrics):
            summary = LOSING_MONEY_SUMMARY
        categories[name] = {
            "score": category_score,
            "grade": letter_grade(category_score),
            "summary": summary,
            "details": details,
        }

    # A fair overall grade needs enough categories, including one that really matters. If a
    # stock could be graded on risk alone, something calm but unknown would beat real companies.
    scored = [c["score"] for c in categories.values() if c["score"] is not None]
    has_key_data = any(categories[name]["score"] is not None for name in key_categories)
    enough = len(scored) >= min_categories and has_key_data
    overall_score = _average(scored) if enough else None
    return {
        "categories": categories,
        "overall_score": overall_score,
        "overall_grade": letter_grade(overall_score),
        "peers": {k: peers[k] for k in ("name", "group", "companies")} if peers else None,
    }
