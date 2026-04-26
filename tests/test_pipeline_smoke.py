"""Smoke test: full Phase 5 (score + report) with synthetic data."""

import json
from pathlib import Path

from lnx.pipeline import score, report


def _make_opp(*, conv_urn, company, comp_min, comp_max, fit, equity=False, last_at=None):
    return {
        "conversation_urn": conv_urn,
        "person": {"name": "Recruiter", "type": "internal_recruiter", "is_internal_hire": True},
        "opportunity": {
            "company": company,
            "company_known_score": 0,
            "role_title": "Senior Solidity Engineer",
            "comp_base_min_usd": comp_min,
            "comp_base_max_usd": comp_max,
            "equity_or_tokens": equity,
        },
        "score": {"tier": "A", "fit_score_0_10": fit, "act_now_score_0_10": fit, "gut_feel": "ok"},
        "messages": {"first_at": last_at, "last_at": last_at, "victor_replied": False,
                     "raw_recruiter_message_excerpt": "Hi"},
    }


def test_phase5_end_to_end(tmp_path: Path):
    opps = [
        _make_opp(conv_urn="A", company="Coinbase",  comp_min=250000, comp_max=300000, fit=9, equity=True),
        _make_opp(conv_urn="B", company="ether.fi",  comp_min=200000, comp_max=250000, fit=8),
        _make_opp(conv_urn="C", company="Ether.fi",  comp_min=220000, comp_max=280000, fit=7, equity=True),
        _make_opp(conv_urn="D", company="Oiler",     comp_min=150000, comp_max=180000, fit=5),
    ]
    companies = [
        {"company": "Coinbase",  "tier": 5, "status": "open_listed",
         "homepage": "https://coinbase.com", "careers_url": "https://coinbase.com/careers",
         "what_they_do": "Crypto exchange.", "what_youd_build": "Wallet contracts.",
         "open_roles": [{"title": "Senior Solidity Engineer", "url": "https://...", "verified": True}]},
        {"company": "Ether.fi",  "tier": 3, "status": "open_other",
         "what_they_do": "Liquid restaking.", "what_youd_build": "Restaking primitives."},
        {"company": "Oiler",     "tier": 1, "status": "dead",
         "what_they_do": "Defunct.", "what_youd_build": ""},
    ]
    contacts = [
        {"publicId": "alice", "name": "Alice Doe", "category": "useful_peer",
         "current_company": "Coinbase", "current_title": "Eng",
         "current_company_tier": 5, "fit_score_0_10": 9,
         "expertise_tags": ["solidity"], "outbound_pathway": None},
    ]

    # apply tier overrides + dedupe
    for r in opps:
        score.apply_prestige_tier(r)
    opps = score.dedupe_opportunities(opps)

    # Coinbase + Oiler + Ether.fi(merged) = 3 unique
    canon_names = {(r.get("opportunity") or {}).get("company") for r in opps}
    assert "Ether.fi" in canon_names or "Coinbase" in canon_names
    assert len(opps) == 3

    # write all reports
    paths = report.write_all(
        opportunities=opps, companies=companies, contacts=contacts, output=tmp_path
    )
    assert paths["opportunities_table"].exists()
    assert paths["shortlist"].exists()
    assert paths["salary_trends"].exists()
    assert paths["companies"].exists()
    assert paths["contacts"].exists()

    # Coinbase should appear in OPPORTUNITIES_TABLE
    table = paths["opportunities_table"].read_text()
    assert "Coinbase" in table
    # Oiler is dead → should be excluded from shortlist
    shortlist = paths["shortlist"].read_text()
    assert "Oiler" not in shortlist
    # Coinbase open + tokens should rank highly in shortlist
    assert "Coinbase" in shortlist


def test_dedupe_stable_with_no_overlapping_companies(tmp_path: Path):
    opps = [
        _make_opp(conv_urn="A", company="Foo", comp_min=200000, comp_max=200000, fit=7),
        _make_opp(conv_urn="B", company="Bar", comp_min=150000, comp_max=150000, fit=6),
    ]
    deduped = score.dedupe_opportunities(opps)
    assert len(deduped) == 2


def test_report_status_match_is_case_insensitive(tmp_path: Path):
    """Regression: opportunity record had company='ether.fi' while company
    record had 'Ether.fi'. canonical_name preserves casing, so the lookup
    must be case-insensitive or the status badge falls back to '—'.
    """
    opps = [_make_opp(conv_urn="A", company="ether.fi", comp_min=200000, comp_max=250000, fit=8)]
    companies = [
        {"company": "Ether.fi", "tier": 3, "status": "open_listed",
         "homepage": "https://ether.fi", "what_they_do": "Restaking.",
         "what_youd_build": "Vaults."},
    ]
    score.apply_prestige_tier(opps[0])
    deduped = score.dedupe_opportunities(opps)
    paths = report.write_all(opportunities=deduped, companies=companies, contacts=[], output=tmp_path)
    table = paths["opportunities_table"].read_text()
    # The status badge should resolve to the open-listed glyph, not the
    # fallback "—" we'd see if the index lookup missed.
    assert "OPEN" in table
