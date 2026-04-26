"""Static configuration loaded from JSON files.

All config is JSON so the user can edit any of it without touching code.

    lnx/config/tier_overrides.json
        Curated prestige tiers. Top-level shape:
          {
            "_doc": "...", "_version": "...",
            "TIER_5": [<company_name>, ...],   # top-of-market
            "TIER_4": [...],
            "TIER_3": [...],
            "TIER_2": [...],
            "TIER_1": []
          }
        Match is case-insensitive on canonical company name.

    lnx/config/agencies.json
        Plain array of recruiting-agency substrings. Substring match
        (case-insensitive) on a recruiter's currentCompany / headline
        determines internal vs external classification.

    lnx/config/scoring.json
        Composite-score weights, comp-tier thresholds, status multipliers,
        recency decay window, shortlist cutoffs. See the file for the full
        schema; each section has a `_doc` key.

    lnx/config/dead_drop.json
        Plain array of confirmed-defunct company names to always exclude.

Use `from lnx.config import load_all` to read them all, or the per-config
functions (`tier_overrides()`, `agencies()`, `scoring()`, `dead_drop()`).
Each call re-reads the file (cheap; JSON is small).
"""

from __future__ import annotations

import json
from pathlib import Path

_CONFIG_DIR = Path(__file__).parent


def _load(name: str) -> dict | list:
    return json.loads((_CONFIG_DIR / f"{name}.json").read_text())


def tier_overrides() -> dict:
    return _load("tier_overrides")


def agencies() -> list:
    return _load("agencies")


def scoring() -> dict:
    return _load("scoring")


def dead_drop() -> list:
    return _load("dead_drop")


def load_all() -> dict:
    return {
        "tier_overrides": tier_overrides(),
        "agencies": agencies(),
        "scoring": scoring(),
        "dead_drop": dead_drop(),
    }
