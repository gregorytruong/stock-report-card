"""Turns raw metrics into 0-100 scores and A-F letter grades."""

import math

# Each rule is: (label, metric key, worst value, best value, display format).
# A metric at its "worst" value scores 0, at its "best" scores 100, and values
# in between are scaled in a straight line. When worst > best (like P/E),
# lower numbers are better. The cutoffs are rough rules of thumb from common
# analyst benchmarks, not official standards.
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

# The overall grade needs data in at least this many of the four categories.
MIN_CATEGORIES_FOR_OVERALL = 2
BUSINESS_CATEGORIES = ("Growth", "Profitability")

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
    "Risk": {
        "A": "The price has been relatively steady.",
        "B": "The price has been fairly steady.",
        "C": "A normal amount of ups and downs.",
        "D": "Bigger price swings than most stocks.",
        "F": "Big price swings and deep drops. Expect a bumpy ride.",
    },
}
NO_DATA_SUMMARY = "Yahoo Finance doesn't have this data (common for funds and very young companies)."
LOSING_MONEY_SUMMARY = "The company is losing money, so there are no profits to back up the price."


def score_metric(value, worst, best):
    """Scale a value to 0-100 between its worst and best cutoffs."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if math.isinf(value):
        return 0.0
    score = (value - worst) / (best - worst) * 100
    return max(0.0, min(100.0, score))


def letter_grade(score):
    if score is None:
        return "N/A"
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
    return NO_DATA_SUMMARY if score is None else SUMMARIES[category][letter_grade(score)]


def _is_losing_money(metrics):
    """True when neither P/E ratio has any profit behind it (see _clean_pe in metrics.py)."""
    trailing, forward = metrics.get("trailing_pe"), metrics.get("forward_pe")
    return trailing == math.inf and forward in (None, math.inf)


def format_value(value, kind):
    if value is None:
        return "No data"
    if math.isinf(value):
        return "N/A (losing money)"
    return f"{value:.1%}" if kind == "pct" else f"{value:.2f}"


def _average(scores):
    scores = [s for s in scores if s is not None]
    return sum(scores) / len(scores) if scores else None


def build_report_card(metrics: dict) -> dict:
    """Score every category and the stock overall.

    Returns {"categories": {name: {...}}, "overall_score": float, "overall_grade": str}.
    """
    categories = {}
    for name, rules in CATEGORIES.items():
        details = []
        for label, key, worst, best, kind in rules:
            value = metrics.get(key)
            details.append(
                {
                    "Metric": label,
                    "Value": "Conflicting data" if key in metrics.get("conflicts", ())
                    else format_value(value, kind),
                    "Score": score_metric(value, worst, best),
                }
            )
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

    # A fair overall grade needs at least two categories with data, and one of them must
    # be Growth or Profitability. Funds (like SPY) only have Risk and sometimes a P/E, and
    # grading them on that alone would let them outrank real companies.
    scored = [c["score"] for c in categories.values() if c["score"] is not None]
    has_business_data = any(categories[name]["score"] is not None for name in BUSINESS_CATEGORIES)
    enough = len(scored) >= MIN_CATEGORIES_FOR_OVERALL and has_business_data
    overall_score = _average(scored) if enough else None
    return {
        "categories": categories,
        "overall_score": overall_score,
        "overall_grade": letter_grade(overall_score),
    }
