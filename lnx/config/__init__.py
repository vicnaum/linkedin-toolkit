"""Static configuration loaded from JSON files.

All config is JSON so the user can edit any of it without touching code:

    lnx/config/tier_overrides.json   — curated prestige tiers (TIER_5..TIER_1)
    lnx/config/agencies.json         — known recruiting agency names
    lnx/config/scoring.json          — composite-score weights
    lnx/config/dead_drop.json        — companies to always exclude

Use `from lnx.config import load_config` to read them. Each function returns
a fresh dict — mutate freely.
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
