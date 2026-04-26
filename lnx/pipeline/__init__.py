"""Pipeline modules — phase orchestration and reporting.

Phases:
    1. extract   — pull raw data from LinkedIn (lnx.api wrapper)
    2. batch     — split inputs into per-agent prompt files
    3. merge     — collect per-batch agent outputs into a single dataset
    4. score     — canonical-name dedup, prestige overrides, composite scoring
    5. report    — Markdown table generators

Phases 2-4 are agent-driven (sub-agents read the per-batch prompts produced
by `batch`); the orchestrator (`lnx.refresh`) prints clear "PHASE N NEEDS
AGENTS" markers when it hits one and waits for the user's Claude session to
dispatch.
"""

from __future__ import annotations
