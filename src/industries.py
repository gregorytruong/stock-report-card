"""What's normal in each industry, so a grocery chain isn't graded like a software company.

The numbers are in data/industries.json. To refresh them: python -m scripts.update_industries
"""

import json
import re
from pathlib import Path

INDUSTRIES_FILE = Path(__file__).resolve().parents[1] / "data" / "industries.json"

# The metrics that are compared with the industry, and whether each one is a price ratio.
# Price-to-sales isn't here on purpose: companies that turn more of their sales into profit
# deserve a higher one, so comparing it would punish the best companies in an industry.
METRICS = {"profit_margin": False, "return_on_equity": False, "trailing_pe": True, "forward_pe": True}


def industry_name(name: str) -> str:
    """Yahoo writes the same industry as "Software - Application" and "Software—Application"."""
    return re.sub(r"\s*[-\u2013\u2014]\s*", " - ", name)


def load_industries() -> dict:
    """Everything in the file, or {} if it's missing or broken (then only the fixed cutoffs count)."""
    try:
        return json.loads(INDUSTRIES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def find_peers(info: dict) -> dict | None:
    """The company's industry, or its whole sector when the industry has too few companies.

    Returns {"name": "Grocery Stores", "group": "industry", "companies": 10, "profit_margin": [...], ...}.
    Each list has the lowest value in the group, the 10th, 20th... 90th percentile, and the highest.
    """
    data = load_industries()
    industry, sector = info.get("industry") or "", info.get("sector") or ""
    peers = data.get("industries", {}).get(industry_name(industry))
    if peers:
        return {"name": industry, "group": "industry", **peers}
    peers = data.get("sectors", {}).get(sector)
    return {"name": sector, "group": "sector", **peers} if peers else None
