"""Phase 5 — canonical-name dedup, prestige overrides, composite scoring.

All deterministic. Same inputs → same outputs. Tested in `tests/`.

Public surface:
    canonical_name(s)             — light normalization for dedup grouping
    apply_prestige_tier(record)   — overlay tier from config/tier_overrides.json
    composite_score(record)       — final ranking score (float)
    dedupe_opportunities(records) — merge by canonical_name, keep best per company

NOTE on what this module does NOT do:

Salary parsing and aggressive name aliasing used to live here as fragile
regex / hand-curated alias tables. Both moved to the Phase 2 sub-agent
(see `lnx/prompts/classify_opportunities.md`):
  - The agent reads recruiter messages directly and emits structured
    `comp_base_min_usd` / `comp_base_max_usd` / `comp_currency` /
    `equity_or_tokens` fields. No regex involved.
  - The agent emits canonical company names directly per the prompt's
    "merge variants" rule. We trust the agent for that judgment.

This module's `canonical_name` is now intentionally minimal: it lowercases,
strips a small set of dashes/punctuation, and removes trailing legal
suffixes (Inc/LLC/Labs/...). Two records with cosmetic-only differences
("Foo Inc" vs "Foo") still merge in `dedupe_opportunities`. Anything more
opinionated is the agent's job.
"""

from __future__ import annotations

import copy
import re
import time
from dataclasses import dataclass

from lnx import config


# ── Canonical names ─────────────────────────────────────────────

# Generic noise parentheticals — "(formerly X)", "(aka X)", "(the X)" —
# purely cosmetic; harmless to drop for dedup grouping. Brand-specific
# parentheticals like "(Sui)" or "(L2)" are preserved; the Phase 2 agent
# is responsible for canonicalizing those.
_NAME_NOISE = re.compile(
    r"\s*\((?:formerly|aka|the)\s[^)]*\)\s*",
    re.IGNORECASE,
)
_LEGAL_SUFFIXES = re.compile(
    r"\s*(?:,?\s*(?:inc|llc|ltd|gmbh|sa|labs?|foundation|protocol|finance|network|dao))+\s*\.?$",
    re.IGNORECASE,
)
# Strip cosmetic punctuation: quotes, exclamations, unicode dashes.
# Deliberately NOT stripping `.` or `,` — "ether.fi", "0x.com", and similar
# need their dots preserved for tier-list lookup.
_PUNCT = re.compile(r"['’\"!?–—]")
_WHITESPACE = re.compile(r"\s+")


def canonical_name(name: str) -> str:
    """Light normalization for dedup grouping.

    Strips generic parentheticals (formerly X / aka X / the X), trailing
    legal suffixes (Inc/LLC/Labs/...), unicode dashes (— –) and a small set
    of cosmetic punctuation; collapses whitespace. Preserves the input's
    casing — `dedupe_opportunities` lowercases at the grouping step.

    Aggressive aliasing (Sui→Mysten Labs, etc.) is the Phase 2 agent's job;
    see `lnx/prompts/classify_opportunities.md`. This function only handles
    cosmetic / mechanical differences.

    Examples:
        "Foo Inc."             -> "Foo"
        "Foo (formerly Bar)"   -> "Foo"
        "Foo—Bar"              -> "FooBar"        (em-dash stripped)
        "ether.fi"             -> "ether.fi"      (dots preserved)
        "Random Startup"       -> "Random Startup"

    Note: order matters. _LEGAL_SUFFIXES runs before _PUNCT, so
    "Mysten—Labs" becomes "Mysten" (the trailing 'Labs' is stripped as a
    legal suffix), not "MystenLabs".
    """
    if not name:
        return ""
    cleaned = _NAME_NOISE.sub(" ", name)
    cleaned = _LEGAL_SUFFIXES.sub("", cleaned)
    cleaned = _PUNCT.sub("", cleaned)
    cleaned = _WHITESPACE.sub(" ", cleaned).strip()
    return cleaned or name.strip()


# ── Prestige tier overlay ───────────────────────────────────────

def apply_prestige_tier(record: dict, *, tier_overrides: dict | None = None) -> dict:
    """Overlay `company_known_score` from the curated tier list.

    Mutates and returns the record. Tier 5 wins over agent-supplied scores.
    Lower tiers only override if the agent gave 0 / null.
    """
    overrides = tier_overrides or config.tier_overrides()
    # Pull the company name from whichever shape the record uses:
    #   opportunity records  -> opportunity.company
    #   contact records      -> current_company
    #   company records      -> company
    company = canonical_name(
        (record.get("opportunity") or {}).get("company")
        or record.get("current_company")
        or record.get("company")
        or ""
    )
    if not company:
        return record

    company_lc = company.lower()
    tier_score = None
    for tier_name, tier_value in [
        ("TIER_5", 5), ("TIER_4", 4), ("TIER_3", 3), ("TIER_2", 2), ("TIER_1", 1),
    ]:
        for entry in overrides.get(tier_name, []):
            if entry.lower() == company_lc:
                tier_score = tier_value
                break
        if tier_score is not None:
            break

    if tier_score is None:
        return record

    # Mutate in place
    if "opportunity" in record:
        existing = (record["opportunity"].get("company_known_score") or 0)
        # TIER_5/4 wins; lower only fills nulls
        if tier_score >= 4 or existing < tier_score:
            record["opportunity"]["company_known_score"] = tier_score
    elif "current_company_tier" in record:
        existing = record.get("current_company_tier") or 0
        if tier_score >= 4 or existing < tier_score:
            record["current_company_tier"] = tier_score
    elif "tier" in record:
        existing = record.get("tier") or 0
        if tier_score >= 4 or existing < tier_score:
            record["tier"] = tier_score
    return record


# ── Composite score ─────────────────────────────────────────────

@dataclass
class ScoreInputs:
    prestige: float          # 1..5
    comp_min_usd: float | None
    comp_max_usd: float | None
    has_equity_or_tokens: bool
    fit_score_0_10: float
    status: str              # open_listed / open_other / ...
    last_activity_ms: int | None
    internal_contact_count: int


def _comp_tier_score(min_usd: float | None, max_usd: float | None, scoring: dict) -> float:
    if not min_usd:
        return scoring["comp_tiers"]["D"]["score"]
    # Use the higher of min/max for positioning (recruiters often quote ranges)
    bench = max_usd or min_usd
    for tier_letter in ("S", "A", "B", "C", "D"):
        tier = scoring["comp_tiers"][tier_letter]
        if bench >= tier["min_usd"]:
            return float(tier["score"])
    return float(scoring["comp_tiers"]["D"]["score"])


def _recency_score(last_activity_ms: int | None, scoring: dict) -> float:
    if not last_activity_ms:
        return 0.0
    age_days = max(0, (int(time.time() * 1000) - last_activity_ms) / (1000 * 86400))
    fresh = scoring["recency_decay_days"]["fresh_days"]
    stale = scoring["recency_decay_days"]["stale_days"]
    if age_days <= fresh:
        return 1.0
    if age_days >= stale:
        return 0.0
    return max(0.0, 1.0 - (age_days - fresh) / max(1.0, stale - fresh))


def composite_score(inputs: ScoreInputs, *, scoring: dict | None = None) -> float:
    """Final ranking score. Higher = surface earlier in reports."""
    s = scoring or config.scoring()
    weights = s["weights"]

    comp = _comp_tier_score(inputs.comp_min_usd, inputs.comp_max_usd, s)
    if inputs.has_equity_or_tokens:
        comp += s["comp_tiers"]["equity_or_tokens_bonus"]

    raw = (
        weights["prestige"] * inputs.prestige
        + weights["comp"] * comp
        + weights["recency"] * _recency_score(inputs.last_activity_ms, s)
        + weights["internal_contact"] * inputs.internal_contact_count * s["internal_contact_bonus_per_match"]
        + weights["fit_score"] * (inputs.fit_score_0_10 / s["fit_score_normalizer"]) * 5.0
    )

    multiplier = s["status_multiplier"].get(inputs.status, 1.0)
    return max(0.0, raw * multiplier)


def score_opportunity(record: dict, *, scoring: dict | None = None, status: str | None = None,
                      internal_contacts: int = 0) -> float:
    """Convenience — extract ScoreInputs from an opportunity record and score."""
    opp = record.get("opportunity") or {}
    sc = record.get("score") or {}
    msgs = record.get("messages") or {}
    inputs = ScoreInputs(
        prestige=float(opp.get("company_known_score") or 1),
        comp_min_usd=opp.get("comp_base_min_usd"),
        comp_max_usd=opp.get("comp_base_max_usd"),
        has_equity_or_tokens=bool(opp.get("equity_or_tokens")),
        fit_score_0_10=float(sc.get("fit_score_0_10") or 0),
        status=status or record.get("status") or "stealth_or_no_site",
        last_activity_ms=msgs.get("last_at"),
        internal_contact_count=internal_contacts,
    )
    return composite_score(inputs, scoring=scoring)


# ── Dedup ───────────────────────────────────────────────────────

def dedupe_opportunities(records: list[dict]) -> list[dict]:
    """Merge multiple opportunity records for the same company into one.

    Strategy: group by `canonical_name(company)`. Within a group:
      - Keep the highest tier (`company_known_score`)
      - Keep the highest comp range (max of all min/max)
      - Union `equity_or_tokens` (any True wins)
      - Keep the highest fit/act_now scores
      - Concatenate gut_feels
      - Track all conversation_urns under `_merged_from`

    Records without a usable company name pass through unchanged (no merge).
    """
    groups: dict[str, list[dict]] = {}
    untagged: list[dict] = []
    for r in records:
        company = canonical_name((r.get("opportunity") or {}).get("company") or "")
        if not company:
            untagged.append(r)
            continue
        groups.setdefault(company.lower(), []).append(r)

    merged: list[dict] = []
    for company_lc, recs in groups.items():
        if len(recs) == 1:
            r = recs[0]
            r.setdefault("_merged_from", [r.get("conversation_urn")])
            merged.append(r)
            continue
        # Pick the record with highest fit_score as the base
        recs.sort(key=lambda r: ((r.get("score") or {}).get("fit_score_0_10") or 0), reverse=True)
        base = copy.deepcopy(recs[0])
        opp = base.setdefault("opportunity", {})

        for r in recs[1:]:
            o = r.get("opportunity") or {}
            # Highest tier wins
            if (o.get("company_known_score") or 0) > (opp.get("company_known_score") or 0):
                opp["company_known_score"] = o["company_known_score"]
            # Comp: max of the maxes / min of the mins
            for field, op in (("comp_base_min_usd", min), ("comp_base_max_usd", max)):
                a = opp.get(field)
                b = o.get(field)
                if a is None and b is not None:
                    opp[field] = b
                elif a is not None and b is not None:
                    opp[field] = op(a, b)
            opp["equity_or_tokens"] = bool(opp.get("equity_or_tokens")) or bool(o.get("equity_or_tokens"))
            # Highest fit / act_now
            sc_a = base.setdefault("score", {})
            sc_b = r.get("score") or {}
            for k in ("fit_score_0_10", "act_now_score_0_10"):
                if (sc_b.get(k) or 0) > (sc_a.get(k) or 0):
                    sc_a[k] = sc_b[k]
            # Tier upgrade
            if {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}.get(sc_b.get("tier", "D"), 0) > \
               {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}.get(sc_a.get("tier", "D"), 0):
                sc_a["tier"] = sc_b["tier"]
            # Concatenate gut feels
            gf_a = sc_a.get("gut_feel") or ""
            gf_b = sc_b.get("gut_feel") or ""
            if gf_b and gf_b not in gf_a:
                sc_a["gut_feel"] = (gf_a + " | " + gf_b).strip(" |")

        base["_merged_from"] = [r.get("conversation_urn") for r in recs]
        merged.append(base)

    return merged + untagged


