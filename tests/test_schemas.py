"""Tests for lnx.schemas — validate fixture records against the shipped schemas.

We deliberately don't pull in `jsonschema` as a runtime dep — the toolkit's
LLM-driven phases ship schemas for sub-agents to validate against, but the
core CLI doesn't need server-side validation. These tests use a minimal
hand-written validator that covers `required`, `enum`, and `type` clauses
to guard against schema drift in the most common ways the agents might
break a contract.
"""

from lnx.schemas import load_schema, list_schemas


def _validate(record, schema):
    """Hand-rolled mini-validator: required + type + enum at the top level
    and one level of properties. Sufficient for guarding against the most
    common agent output drifts. Returns list of error messages (empty = ok)."""
    errors: list[str] = []

    def _check(value, sub_schema, path: str):
        if "enum" in sub_schema and value not in sub_schema["enum"]:
            errors.append(f"{path}: {value!r} not in enum {sub_schema['enum']}")
        if "type" in sub_schema:
            t = sub_schema["type"]
            types = t if isinstance(t, list) else [t]
            type_map = {
                "string": str, "integer": int, "number": (int, float),
                "boolean": bool, "array": list, "object": dict, "null": type(None),
            }
            ok = any(isinstance(value, type_map[x]) for x in types if x in type_map)
            if not ok:
                errors.append(f"{path}: {type(value).__name__} not in {types}")
        if sub_schema.get("type") == "object" and isinstance(value, dict):
            for r in sub_schema.get("required") or []:
                if r not in value:
                    errors.append(f"{path}.{r}: required but missing")
            for k, sub in (sub_schema.get("properties") or {}).items():
                if k in value:
                    _check(value[k], sub, f"{path}.{k}")

    _check(record, schema, "$")
    return errors


def test_all_schemas_load():
    """Every shipped schema parses as JSON Schema and has a title."""
    for name in list_schemas():
        s = load_schema(name)
        assert s.get("title"), f"{name} missing title"
        assert s.get("type") == "object", f"{name} not object schema"


def test_opportunity_fixture_validates():
    schema = load_schema("opportunity")
    rec = {
        "conversation_urn": "urn:li:msg_conversation:(2-...)",
        "person": {
            "name": "Alice", "type": "internal_recruiter",
            "is_internal_hire": True, "headline": None, "employer": "Foo", "agency": None,
        },
        "opportunity": {
            "company": "Foo Corp",
            "company_known_score": 4,
            "role_title": "Senior Solidity Engineer",
            "role_seniority": "senior",
            "role_remote": "remote",
            "role_location": None,
            "comp_base_min_usd": 200000.0,
            "comp_base_max_usd": 300000.0,
            "comp_currency": "USD",
            "equity_or_tokens": True,
            "comp_notes": None,
        },
        "score": {
            "tier": "A", "fit_score_0_10": 8, "act_now_score_0_10": 7,
            "gut_feel": "decent",
        },
        "messages": {
            "first_at": 1745000000000, "last_at": 1745099000000,
            "victor_replied": False,
            "raw_recruiter_message_excerpt": "Hi Victor",
        },
    }
    assert _validate(rec, schema) == []


def test_opportunity_fixture_rejects_bad_tier():
    schema = load_schema("opportunity")
    rec = {
        "conversation_urn": "urn:li:msg_conversation:(2-...)",
        "person": {"name": "Alice", "type": "internal_recruiter", "is_internal_hire": True},
        "opportunity": {"company": "Foo Corp"},
        "score": {"tier": "Z", "fit_score_0_10": 8, "act_now_score_0_10": 7, "gut_feel": "x"},
        "messages": {},
    }
    errors = _validate(rec, schema)
    assert any("enum" in e for e in errors)


def test_useful_contact_fixture_validates():
    schema = load_schema("useful_contact")
    rec = {
        "publicId": "alice-doe-1",
        "name": "Alice Doe",
        "headline": "Senior Engineer at Foo",
        "profileUrn": "urn:li:fsd_profile:ABC",
        "category": "useful_peer",
        "current_company": "Foo",
        "current_title": "Senior Engineer",
        "current_company_tier": 4,
        "internal_at_notable": "Foo",
        "expertise_tags": ["solidity"],
        "fit_score_0_10": 8,
        "outbound_pathway": "Reach out about MEV",
        "notes": "Strong",
    }
    assert _validate(rec, schema) == []


def test_company_fixture_validates():
    schema = load_schema("company")
    rec = {
        "company": "Foo Corp",
        "tier": 4,
        "homepage": "https://foo.example",
        "careers_url": "https://foo.example/careers",
        "what_they_do": "Builds bar",
        "what_youd_build": "Restaking primitives",
        "open_roles": [{"title": "Senior Solidity Engineer", "url": "https://foo.example/r/1", "verified": True}],
        "status": "open_listed",
        "status_reason": "verified",
        "internal_contacts": ["alice"],
        "research_sources": ["https://foo.example"],
    }
    assert _validate(rec, schema) == []


def test_company_fixture_rejects_bad_status():
    schema = load_schema("company")
    rec = {"company": "Foo", "tier": 1, "status": "totally_open"}
    errors = _validate(rec, schema)
    assert any("enum" in e for e in errors)


def test_profile_fixture_validates():
    schema = load_schema("profile")
    rec = {
        "publicId": "alice",
        "firstName": "Alice", "lastName": "Doe",
        "headline": "Eng", "location": "UK",
        "currentCompany": "Foo", "currentTitle": "Senior",
        "summary": None,
        "experience": [{
            "company": "Foo", "title": "Senior", "from": "2021-02", "to": "present",
            "location": None, "description": None,
        }],
    }
    assert _validate(rec, schema) == []
