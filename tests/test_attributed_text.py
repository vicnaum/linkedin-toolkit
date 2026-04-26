"""Test the AttributedText recursive unwrap (§ Q-ATTRIBUTED-TEXT)."""

from lnx.api.encoding import fmt


def test_unwrap_simple():
    assert fmt({"text": "hello", "attributes": []}) == "hello"


def test_unwrap_nested_dict():
    raw = {
        "firstName": {"text": "Alice", "attributes": []},
        "lastName": {"text": "Doe", "attributes": [{"start": 0}]},
        "occupation": "Plain string",
    }
    out = fmt(raw)
    assert out == {"firstName": "Alice", "lastName": "Doe", "occupation": "Plain string"}


def test_unwrap_inside_list():
    raw = [{"text": "a", "attributes": []}, {"text": "b", "attributes": []}]
    assert fmt(raw) == ["a", "b"]


def test_unwrap_passes_through_primitives():
    assert fmt(None) is None
    assert fmt(42) == 42
    assert fmt(3.14) == 3.14
    assert fmt(True) is True
    assert fmt("plain") == "plain"


def test_unwrap_dict_without_attributes_is_recursed_not_unwrapped():
    """A dict with `text` but no `attributes` key should be recursed into,
    not treated as AttributedText."""
    raw = {"text": "this is the body", "other_field": "ok"}
    out = fmt(raw)
    assert out == {"text": "this is the body", "other_field": "ok"}


def test_unwrap_handles_deeply_nested_message_body():
    """Realistic message body shape from messengerMessages."""
    raw = {
        "body": {
            "text": "Hi Victor, are you open to chat about a Solidity role?",
            "attributes": [],
        },
        "sender": {
            "participantType": {
                "member": {
                    "firstName": {"text": "Alice", "attributes": []},
                    "lastName": {"text": "Doe", "attributes": []},
                }
            }
        },
    }
    out = fmt(raw)
    assert out["body"] == "Hi Victor, are you open to chat about a Solidity role?"
    assert out["sender"]["participantType"]["member"]["firstName"] == "Alice"
