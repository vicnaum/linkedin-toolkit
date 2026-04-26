"""Test the normalized JSON resolver (§ Q-NORMALIZED-RESOLVE, § Q-MULTIPLE-PROFILES)."""

from lnx.api.normalize import (
    build_index,
    clean_invitations,
    normalize_connection_page,
    normalize_profile,
    target_profile,
    walk_positions,
)

PROFILE_TYPE = "com.linkedin.voyager.dash.identity.profile.Profile"
POSITION_TYPE = "com.linkedin.voyager.dash.identity.profile.Position"


def test_build_index_skips_records_without_urn():
    inc = [
        {"entityUrn": "urn:li:fsd_profile:A", "name": "alice"},
        {"name": "no-urn-record"},
        {"entityUrn": "urn:li:fsd_profile:B", "name": "bob"},
    ]
    idx = build_index(inc)
    assert set(idx) == {"urn:li:fsd_profile:A", "urn:li:fsd_profile:B"}


def test_target_profile_uses_data_elements_not_first_match():
    """§ Q-MULTIPLE-PROFILES — when included has multiple Profiles, we resolve
    via data.*elements[0], not by picking the first $type==Profile."""
    json_doc = {
        "data": {"*elements": ["urn:li:fsd_profile:TARGET"]},
        "included": [
            {"$type": PROFILE_TYPE, "entityUrn": "urn:li:fsd_profile:DECOY", "publicIdentifier": "decoy"},
            {"$type": PROFILE_TYPE, "entityUrn": "urn:li:fsd_profile:TARGET", "publicIdentifier": "target"},
        ],
    }
    p = target_profile(json_doc)
    assert p["publicIdentifier"] == "target"


def test_target_profile_falls_back_to_first_when_elements_empty():
    json_doc = {
        "data": {},
        "included": [
            {"$type": PROFILE_TYPE, "entityUrn": "urn:li:fsd_profile:ONLY", "publicIdentifier": "only"},
        ],
    }
    p = target_profile(json_doc)
    assert p["publicIdentifier"] == "only"


def test_walk_positions_only_returns_target_profile_positions():
    """§ Q-POSITION-GRAPH-WALK — never globally filter by $type."""
    json_doc = {
        "data": {"*elements": ["urn:li:fsd_profile:TARGET"]},
        "included": [
            {"$type": PROFILE_TYPE, "entityUrn": "urn:li:fsd_profile:TARGET",
             "*profilePositionGroups": "urn:li:coll:PG_GRP"},
            {"$type": "CollectionResponse", "entityUrn": "urn:li:coll:PG_GRP",
             "*elements": ["urn:li:pg:1"]},
            {"$type": "PositionGroup", "entityUrn": "urn:li:pg:1",
             "*profilePositionInPositionGroup": "urn:li:coll:POS"},
            {"$type": "CollectionResponse", "entityUrn": "urn:li:coll:POS",
             "*elements": ["urn:li:pos:OURS"]},
            {"$type": POSITION_TYPE, "entityUrn": "urn:li:pos:OURS",
             "title": "Senior Engineer"},
            # Decoy: another Position not linked from our profile
            {"$type": POSITION_TYPE, "entityUrn": "urn:li:pos:DECOY",
             "title": "Decoy CEO"},
        ],
    }
    positions = walk_positions(json_doc)
    titles = [p["title"] for p in positions]
    assert titles == ["Senior Engineer"]
    assert "Decoy CEO" not in titles


def test_normalize_connection_page_resolves_via_included():
    raw = {
        "data": {"*elements": ["urn:li:fsd_connection:1"]},
        "included": [
            {"$type": "Connection", "entityUrn": "urn:li:fsd_connection:1",
             "createdAt": 1745000000000,
             "*connectedMemberResolutionResult": "urn:li:fsd_profile:ALICE"},
            {"$type": "Profile", "entityUrn": "urn:li:fsd_profile:ALICE",
             "firstName": "Alice", "lastName": "Doe",
             "headline": {"text": "Eng at Foo", "attributes": []},
             "publicIdentifier": "alice-doe-1"},
        ],
    }
    out = normalize_connection_page(raw)
    assert len(out) == 1
    assert out[0]["firstName"] == "Alice"
    assert out[0]["headline"] == "Eng at Foo"
    assert out[0]["connectedAt"] == 1745000000000


def test_clean_invitations_extracts_mutuals_from_shared_insight():
    raw = [{
        "invitation": {
            "fromMember": {"firstName": {"text": "Bob", "attributes": []},
                            "lastName": {"text": "Smith", "attributes": []},
                            "occupation": "Recruiter at Foo"},
            "message": "Hi Victor",
            "sentTime": 1745000000000,
        },
        "insights": [{
            "sharedInsight": {
                "com.linkedin.voyager.relationships.shared.SharedConnectionsInsight": {
                    "numSharedConnections": 12,
                }
            }
        }],
    }]
    cleaned = clean_invitations(raw)
    assert len(cleaned) == 1
    assert cleaned[0]["firstName"] == "Bob"
    assert cleaned[0]["mutualConnections"] == 12
    assert cleaned[0]["sentAt"] == 1745000000000


def test_normalize_profile_returns_empty_when_no_data():
    out = normalize_profile({})
    assert out["publicId"] is None
    assert out["experience"] == []


def test_normalize_profile_full_round_trip():
    json_doc = {
        "data": {"*elements": ["urn:li:fsd_profile:TARGET"]},
        "included": [
            {"$type": PROFILE_TYPE, "entityUrn": "urn:li:fsd_profile:TARGET",
             "publicIdentifier": "alice", "firstName": "Alice", "lastName": "Doe",
             "headline": {"text": "Senior Engineer at Foo", "attributes": []},
             "geoLocation": {"geoUrn": "urn:li:fsd_geo:UK"},
             "*profilePositionGroups": "urn:li:coll:PG"},
            {"$type": "Geo", "entityUrn": "urn:li:fsd_geo:UK",
             "defaultLocalizedName": "United Kingdom"},
            {"$type": "CollectionResponse", "entityUrn": "urn:li:coll:PG",
             "*elements": ["urn:li:pg:1"]},
            {"$type": "PositionGroup", "entityUrn": "urn:li:pg:1",
             "*profilePositionInPositionGroup": "urn:li:coll:POS"},
            {"$type": "CollectionResponse", "entityUrn": "urn:li:coll:POS",
             "*elements": ["urn:li:pos:1"]},
            {"$type": POSITION_TYPE, "entityUrn": "urn:li:pos:1",
             "title": "Senior Engineer", "companyName": "Foo Corp",
             "dateRange": {"start": {"year": 2021, "month": 2}}},
        ],
    }
    out = normalize_profile(json_doc)
    assert out["publicId"] == "alice"
    assert out["headline"] == "Senior Engineer at Foo"
    assert out["location"] == "United Kingdom"
    assert out["currentCompany"] == "Foo Corp"
    assert out["currentTitle"] == "Senior Engineer"
    assert out["experience"][0]["from"] == "2021-02"
    assert out["experience"][0]["to"] == "present"
