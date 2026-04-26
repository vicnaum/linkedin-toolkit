"""Phase 5 — canonical-name dedup, prestige overrides, salary parsing, composite scoring.

All deterministic. Same inputs → same outputs. Tested in `tests/`.

Public surface:
    canonical_name(s)             — normalize "Ether.fi" / "ether.fi" / "Ether.fi (...)"
    parse_salary(text)            — best-effort regex parse → (min_usd, max_usd, currency)
    apply_prestige_tier(record)   — overlay tier from config/tier_overrides.json
    composite_score(record)       — final ranking score (float)
    dedupe_opportunities(records) — merge by canonical_name, keep best per company
"""

from __future__ import annotations

import copy
import re
import time
from dataclasses import dataclass

from lnx import config


# ── Canonical names ─────────────────────────────────────────────

# Common suffixes / parentheticals to strip when comparing names.
_NAME_NOISE = re.compile(
    r"\s*\((?:formerly|aka|sui|the\s*[\w\s]+)\)\s*",
    re.IGNORECASE,
)
_LEGAL_SUFFIXES = re.compile(
    r"\s*(?:,?\s*(?:inc|llc|ltd|gmbh|sa|labs?|foundation|protocol|finance|network|dao))+\s*\.?$",
    re.IGNORECASE,
)
_PUNCT = re.compile(r"[.,'’\"!?]")
_WHITESPACE = re.compile(r"\s+")


# Manual aliases — collapse known variants into the canonical form.
_ALIASES: dict[str, str] = {
    "etherfi": "Ether.fi",
    "ether fi": "Ether.fi",
    "ether.fi": "Ether.fi",
    "mysten labs": "Mysten Labs",
    "mysten": "Mysten Labs",
    "sui": "Mysten Labs",
    "sky ses": "MakerDAO SES",
    "maker ses": "MakerDAO SES",
    "makerdao ses": "MakerDAO SES",
    "uniswap labs": "Uniswap",
    "uniswap": "Uniswap",
    "polygon labs": "Polygon",
    "polygon": "Polygon",
    "op labs": "Optimism",
    "optimism": "Optimism",
    "offchain labs": "Arbitrum",
    "arbitrum": "Arbitrum",
    "ava labs": "Avalanche",
    "avalanche": "Avalanche",
    "parity technologies": "Parity",
    "parity": "Parity",
    "input output": "IOG",
    "iog": "IOG",
    "iohk": "IOG",
    "consensys": "Consensys",
    "0x labs": "0x",
    "0x": "0x",
    "compound labs": "Compound",
    "compound": "Compound",
    "curve finance": "Curve",
    "curve": "Curve",
    "matter labs": "zkSync",
    "zksync": "zkSync",
    "morpho labs": "Morpho",
    "morpho": "Morpho",
    "spark protocol": "Spark",
    "spark": "Spark",
    "drift protocol": "Drift",
    "drift": "Drift",
    "monad labs": "Monad",
    "monad": "Monad",
    "eigen labs": "EigenLayer",
    "eigenlayer": "EigenLayer",
    "aave labs": "Aave",
    "aave": "Aave",
    "lido dao": "Lido",
    "lido": "Lido",
    "ramp network": "Ramp",
    "ramp": "Ramp",
    "ai16z": "a16z",
    "andreessen horowitz": "a16z",
    "a16z crypto": "a16z",
}


def _normalize(s: str) -> str:
    """Lowercase, strip noise, punctuation, trailing legal suffixes."""
    if not s:
        return ""
    out = _NAME_NOISE.sub(" ", s)
    out = _LEGAL_SUFFIXES.sub("", out)
    out = _PUNCT.sub("", out)
    out = _WHITESPACE.sub(" ", out).strip().lower()
    return out


def canonical_name(name: str) -> str:
    """Map any variant of a company name to a canonical display string.

    Examples:
        "ether.fi"          -> "Ether.fi"
        "Ether.fi"          -> "Ether.fi"
        "Mysten Labs (Sui)" -> "Mysten Labs"
        "0x Labs"           -> "0x"
        "Random LLC"        -> "Random"
    """
    if not name:
        return ""
    norm = _normalize(name)
    if norm in _ALIASES:
        return _ALIASES[norm]
    # Fall back to title-case of the input with noise stripped, but preserve
    # the original casing where possible (e.g. "Aave" stays "Aave", not "AAVE").
    cleaned = _NAME_NOISE.sub(" ", name)
    cleaned = _LEGAL_SUFFIXES.sub("", cleaned)
    cleaned = _WHITESPACE.sub(" ", cleaned).strip()
    return cleaned or name.strip()


# ── Salary parsing ──────────────────────────────────────────────

_SALARY_RE_DOLLAR_RANGE = re.compile(
    r"\$\s*([\d,]+(?:\.\d+)?)\s*(k|K)?\s*[-–to]+\s*\$?\s*([\d,]+(?:\.\d+)?)\s*(k|K)?",
)
_SALARY_RE_DOLLAR_SINGLE = re.compile(
    r"(?:up\s*to|upto|from|max(?:imum)?)?\s*\$\s*([\d,]+(?:\.\d+)?)\s*(k|K)?",
    re.IGNORECASE,
)
_SALARY_RE_K_BARE = re.compile(
    r"(?<![\$\d])([\d]{2,3})\s*(k|K)\b",
)
_SALARY_RE_PLN_HOURLY = re.compile(
    r"([\d,.]+)\s*[-–]?\s*([\d,.]+)?\s*PLN\s*/\s*h",
    re.IGNORECASE,
)


def _to_usd(amount: float, k: bool) -> float:
    return amount * 1000.0 if k else amount


# Below this floor, a parsed salary is almost certainly noise (e.g. "$50" is
# a coupon, "$5" is a typo). We require either a `k`/`K` suffix, a contextual
# keyword nearby (salary, comp, package, base, ...), or a USD value above the
# floor before accepting a bare-number match.
_SALARY_MIN_USD = 30000

_SALARY_CONTEXT_KEYWORDS = re.compile(
    r"(?:salary|compensation|comp|package|TC|total\s*comp|base|rate|pay|annum|year(?:ly)?|/yr|/year)",
    re.IGNORECASE,
)


def _has_context(text: str, match_start: int, match_end: int, window: int = 40) -> bool:
    """True if a salary-related keyword sits within `window` chars of the match."""
    lo = max(0, match_start - window)
    hi = min(len(text), match_end + window)
    return bool(_SALARY_CONTEXT_KEYWORDS.search(text[lo:hi]))


def parse_salary(text: str) -> tuple[float | None, float | None, str | None]:
    """Best-effort salary extraction from free-text recruiter messages.

    Returns (min_usd, max_usd, currency). Currency is "USD" if recognised, "PLN"
    for hourly Polish-zloty rates (converted via a coarse 250 PLN/hr ≈ 130k/yr
    heuristic — not authoritative). Returns (None, None, None) when nothing
    matches.

    Implements a noise floor (`_SALARY_MIN_USD`): a bare dollar amount under
    the floor is rejected unless a `k`/`K` suffix or a salary keyword sits
    nearby. Without this, stray amounts ("$50 amazon gift card") parse as
    salaries.
    """
    if not text:
        return None, None, None

    # Range form: "$200-300k" / "$200k-$300k"
    m = _SALARY_RE_DOLLAR_RANGE.search(text)
    if m:
        lo = float(m.group(1).replace(",", ""))
        hi = float(m.group(3).replace(",", ""))
        # Treat "k" markers loosely: if either marker is present OR both numbers
        # are obviously suffix-less small numbers (like "200-300"), assume k.
        lo_k = bool(m.group(2)) or lo < 1000
        hi_k = bool(m.group(4)) or hi < 1000
        lo_usd, hi_usd = _to_usd(lo, lo_k), _to_usd(hi, hi_k)
        if hi_usd >= _SALARY_MIN_USD or _has_context(text, m.start(), m.end()):
            return lo_usd, hi_usd, "USD"

    # Single dollar amount: "$300k" / "up to $500k"
    m = _SALARY_RE_DOLLAR_SINGLE.search(text)
    if m:
        amt = float(m.group(1).replace(",", ""))
        has_k = bool(m.group(2))
        usd = _to_usd(amt, has_k)
        if has_k or usd >= _SALARY_MIN_USD or _has_context(text, m.start(), m.end()):
            return usd, usd, "USD"

    # Bare 'k' suffix without dollar sign: "240k", "400k base"
    m = _SALARY_RE_K_BARE.search(text)
    if m:
        amt = float(m.group(1))
        usd = _to_usd(amt, True)
        return usd, usd, "USD"

    # PLN hourly: "240 PLN/h", "240-270 PLN/h"
    m = _SALARY_RE_PLN_HOURLY.search(text)
    if m:
        lo = float(m.group(1).replace(",", "."))
        hi = float(m.group(2).replace(",", ".")) if m.group(2) else lo
        # Coarse conversion: 250 PLN/h ≈ 130k/yr USD (≈2080 hrs * 250 PLN / 4 PLN-per-USD)
        lo_usd = lo * 2080 / 4.0
        hi_usd = hi * 2080 / 4.0
        return lo_usd, hi_usd, "PLN"

    return None, None, None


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


