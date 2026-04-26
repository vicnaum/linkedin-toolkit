"""Test the deterministic scoring + dedup logic."""

from lnx.pipeline.score import (
    canonical_name,
    composite_score,
    dedupe_opportunities,
    parse_salary,
    apply_prestige_tier,
    score_opportunity,
    ScoreInputs,
)
from lnx import config


# ── canonical_name ─────────────────────────────────────────────

def test_canonical_collapses_etherfi_variants():
    assert canonical_name("ether.fi") == "Ether.fi"
    assert canonical_name("Ether.fi") == "Ether.fi"
    assert canonical_name("etherfi") == "Ether.fi"


def test_canonical_collapses_mysten_sui():
    assert canonical_name("Mysten Labs") == "Mysten Labs"
    assert canonical_name("Mysten Labs (Sui)") == "Mysten Labs"
    assert canonical_name("mysten") == "Mysten Labs"


def test_canonical_strips_legal_suffixes():
    assert canonical_name("Foo Inc.") == "Foo"
    assert canonical_name("Acme LLC") == "Acme"


def test_canonical_uniswap_variants():
    assert canonical_name("Uniswap Labs") == "Uniswap"
    assert canonical_name("uniswap") == "Uniswap"


def test_canonical_passthrough_on_unknown():
    # An unknown name with no suffixes / aliases should be passed through cleanly.
    assert canonical_name("Random Startup") == "Random Startup"


# ── parse_salary ───────────────────────────────────────────────

def test_parse_salary_dollar_range():
    lo, hi, cur = parse_salary("Range is $200-300k base + tokens")
    assert lo == 200000
    assert hi == 300000
    assert cur == "USD"


def test_parse_salary_single_amount():
    lo, hi, cur = parse_salary("Total comp $250k")
    assert lo == hi == 250000
    assert cur == "USD"


def test_parse_salary_up_to():
    lo, hi, cur = parse_salary("up to $500k")
    assert lo == hi == 500000


def test_parse_salary_pln_hourly_range():
    lo, hi, cur = parse_salary("Rate 240-270 PLN/h")
    # 240-270 PLN/h * 2080 / 4 USD per PLN ≈ 124k-140k
    assert cur == "PLN"
    assert 100000 < lo < 150000
    assert 100000 < hi < 200000


def test_parse_salary_returns_none_when_unrecognized():
    lo, hi, cur = parse_salary("Hello recruiter spam without numbers")
    assert lo is None and hi is None and cur is None


# ── apply_prestige_tier ────────────────────────────────────────

def test_prestige_overrides_low_score():
    rec = {"opportunity": {"company": "Coinbase", "company_known_score": 2}}
    apply_prestige_tier(rec)
    assert rec["opportunity"]["company_known_score"] == 5


def test_prestige_does_not_override_when_alias_collapses():
    """ether.fi → Ether.fi should hit TIER_3."""
    rec = {"opportunity": {"company": "ether.fi", "company_known_score": 0}}
    apply_prestige_tier(rec)
    assert rec["opportunity"]["company_known_score"] == 3


def test_prestige_no_op_for_unknowns():
    rec = {"opportunity": {"company": "TotallyUnknownStartup", "company_known_score": 1}}
    apply_prestige_tier(rec)
    assert rec["opportunity"]["company_known_score"] == 1


# ── composite_score ────────────────────────────────────────────

def test_composite_score_open_listed_higher_than_closed():
    """Same opportunity, different status — open should outscore closed."""
    base = ScoreInputs(
        prestige=4,
        comp_min_usd=200000, comp_max_usd=250000,
        has_equity_or_tokens=True,
        fit_score_0_10=8,
        status="open_listed",
        last_activity_ms=None,
        internal_contact_count=0,
    )
    closed = ScoreInputs(**{**base.__dict__, "status": "closed"})
    s_open = composite_score(base)
    s_closed = composite_score(closed)
    assert s_open > s_closed
    assert s_closed > 0  # closed still has some signal


def test_composite_score_dead_company_zero():
    inputs = ScoreInputs(
        prestige=5, comp_min_usd=300000, comp_max_usd=300000,
        has_equity_or_tokens=True, fit_score_0_10=10,
        status="dead", last_activity_ms=None, internal_contact_count=0,
    )
    assert composite_score(inputs) == 0.0


def test_composite_score_internal_contact_boost():
    base = ScoreInputs(
        prestige=4, comp_min_usd=200000, comp_max_usd=200000,
        has_equity_or_tokens=False, fit_score_0_10=7,
        status="open_listed", last_activity_ms=None, internal_contact_count=0,
    )
    boosted = ScoreInputs(**{**base.__dict__, "internal_contact_count": 3})
    assert composite_score(boosted) > composite_score(base)


def test_score_opportunity_smoke():
    """Should run end-to-end without crashing on a realistic record."""
    rec = {
        "conversation_urn": "urn:li:msg_conversation:(...)",
        "person": {"name": "Bob", "type": "internal_recruiter", "is_internal_hire": True},
        "opportunity": {
            "company": "Coinbase",
            "company_known_score": 5,
            "comp_base_min_usd": 250000,
            "comp_base_max_usd": 300000,
            "equity_or_tokens": True,
        },
        "score": {"tier": "S", "fit_score_0_10": 9, "act_now_score_0_10": 9, "gut_feel": "go"},
        "messages": {"last_at": None},
    }
    apply_prestige_tier(rec)
    s = score_opportunity(rec, status="open_listed", internal_contacts=1)
    assert s > 5  # arbitrary lower bound, sanity check


# ── dedupe_opportunities ───────────────────────────────────────

def test_dedupe_merges_etherfi_variants():
    records = [
        {"conversation_urn": "A",
         "opportunity": {"company": "ether.fi", "company_known_score": 3,
                          "comp_base_min_usd": 200000, "comp_base_max_usd": 250000,
                          "equity_or_tokens": False},
         "score": {"tier": "B", "fit_score_0_10": 7, "act_now_score_0_10": 6, "gut_feel": "decent"}},
        {"conversation_urn": "B",
         "opportunity": {"company": "Ether.fi", "company_known_score": 3,
                          "comp_base_min_usd": 220000, "comp_base_max_usd": 280000,
                          "equity_or_tokens": True},
         "score": {"tier": "A", "fit_score_0_10": 9, "act_now_score_0_10": 8, "gut_feel": "great"}},
    ]
    merged = dedupe_opportunities(records)
    assert len(merged) == 1
    m = merged[0]
    # Highest fit_score wins as base (B), then accumulators apply
    assert m["score"]["fit_score_0_10"] == 9
    assert m["score"]["tier"] == "A"
    # Comp: min of mins, max of maxes
    assert m["opportunity"]["comp_base_min_usd"] == 200000
    assert m["opportunity"]["comp_base_max_usd"] == 280000
    # Equity OR'd
    assert m["opportunity"]["equity_or_tokens"] is True
    # Both URNs tracked
    assert set(m["_merged_from"]) == {"A", "B"}


def test_dedupe_passes_through_unique_records():
    records = [
        {"conversation_urn": "A",
         "opportunity": {"company": "Foo", "company_known_score": 2}},
        {"conversation_urn": "B",
         "opportunity": {"company": "Bar", "company_known_score": 3}},
    ]
    merged = dedupe_opportunities(records)
    assert len(merged) == 2


def test_dedupe_handles_records_without_company():
    records = [
        {"conversation_urn": "A", "opportunity": {"company": ""}},
        {"conversation_urn": "B", "opportunity": {}},
    ]
    merged = dedupe_opportunities(records)
    assert len(merged) == 2  # untagged passthrough
