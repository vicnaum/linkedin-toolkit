"""Tests for the 2026-04 LinkedIn API shape changes:
  - § Q-DATA-DOUBLE-WRAP    extra `data` layer in GraphQL responses
  - § Q-CONVERSATIONS-NORMALIZED   conversations move to data.*elements + included[]
  - § Q-MAILBOX-COUNTS-RENAMED  root key + CollectionResponse.elements wrap

These exercise the parsing logic in `LinkedInClient` against synthetic
responses that match what the live API now returns. No network.
"""

from __future__ import annotations

from unittest.mock import patch

from lnx.api.client import LinkedInClient


def _client():
    return LinkedInClient(
        li_at="fake", jsessionid="ajax:fake",
        mailbox_urn="urn:li:fsd_profile:ABC",
    )


# ── § Q-MAILBOX-COUNTS-RENAMED + Q-DATA-DOUBLE-WRAP ─────────────

def test_mailbox_counts_handles_double_wrap_and_new_root_key():
    """Live shape (2026-04): root is `messengerMailboxCountsByMailbox` and
    sits at j.data.data.<root>.elements[]."""
    fake_response = {
        "data": {
            "data": {
                "messengerMailboxCountsByMailbox": {
                    "elements": [
                        {"category": "INBOX", "unreadConversationCount": 187},
                        {"category": "ARCHIVE", "unreadConversationCount": 8},
                        {"category": "SPAM", "unreadConversationCount": 0},
                    ]
                }
            }
        }
    }
    c = _client()
    with patch.object(c, "_get_json", return_value=fake_response):
        counts = c.fetch_mailbox_counts()
    assert counts == {"INBOX": 187, "ARCHIVE": 8, "SPAM": 0}


def test_mailbox_counts_falls_back_to_legacy_shape():
    """Pre-2026-04 shape (no double wrap, old root key) still works."""
    legacy = {
        "data": {
            "messengerMailboxCounts": {
                "elements": [
                    {"category": "INBOX", "unreadConversationCount": 5},
                ]
            }
        }
    }
    c = _client()
    with patch.object(c, "_get_json", return_value=legacy):
        counts = c.fetch_mailbox_counts()
    assert counts == {"INBOX": 5}


def test_mailbox_counts_returns_empty_dict_on_error():
    c = _client()
    with patch.object(c, "_get_json", return_value=None):
        assert c.fetch_mailbox_counts() == {}


# ── § Q-CONVERSATIONS-NORMALIZED + Q-DATA-DOUBLE-WRAP ──────────

CONVO_TYPE = "com.linkedin.messenger.Conversation"


def _make_convo_response(*, urns: list[str], next_cursor: str | None = None) -> dict:
    """Build a synthetic response in the new live shape:
      data.data.messengerConversationsByCategoryQuery.{*elements,metadata}
      + included[] containing Conversation records.
    """
    included = []
    for u in urns:
        included.append({
            "$type": CONVO_TYPE,
            "entityUrn": u,
            "categories": ["INBOX"],
            "read": False,
            "unreadCount": 1,
            "lastActivityAt": 1745000000000,
        })
    return {
        "data": {
            "data": {
                "messengerConversationsByCategoryQuery": {
                    "*elements": list(urns),
                    "metadata": {"nextCursor": next_cursor},
                }
            }
        },
        "included": included,
    }


def test_conversations_normalized_resolves_via_included():
    fake = _make_convo_response(urns=[
        "urn:li:fsd_messenger_conversation:1",
        "urn:li:fsd_messenger_conversation:2",
    ])
    c = _client()
    with patch.object(c, "_get_json", return_value=fake):
        out = c.fetch_conversations_by_category("INBOX", max_results=5)
    assert len(out) == 2
    assert all(x["$type"] == CONVO_TYPE for x in out)
    assert {x["entityUrn"] for x in out} == {
        "urn:li:fsd_messenger_conversation:1",
        "urn:li:fsd_messenger_conversation:2",
    }


def test_conversations_legacy_inline_elements_still_works():
    """If LinkedIn ever rolls back to inline `elements`, we still parse it."""
    legacy = {
        "data": {
            "messengerConversationsByCategoryQuery": {
                "elements": [
                    {"entityUrn": "urn:li:msg_conversation:(2-X)", "read": True},
                ],
                "metadata": {"nextCursor": None},
            }
        }
    }
    c = _client()
    with patch.object(c, "_get_json", return_value=legacy):
        out = c.fetch_conversations_by_category("INBOX", max_results=5)
    assert len(out) == 1
    assert out[0]["entityUrn"] == "urn:li:msg_conversation:(2-X)"


def test_conversations_pagination_via_next_cursor():
    """Two-page pagination via nextCursor (§ Q-PAGINATION-TRAP). The
    response builder produces one URN per page; we cap at 2 pages."""
    page1 = _make_convo_response(
        urns=["urn:li:fsd_messenger_conversation:1"],
        next_cursor="cursor_page2",
    )
    page2 = _make_convo_response(
        urns=["urn:li:fsd_messenger_conversation:2"],
        next_cursor=None,
    )
    c = _client()
    responses = iter([page1, page2])
    with patch.object(c, "_get_json", side_effect=lambda url: next(responses)):
        out = c.fetch_conversations_by_category("INBOX", max_results=5)
    assert {x["entityUrn"] for x in out} == {
        "urn:li:fsd_messenger_conversation:1",
        "urn:li:fsd_messenger_conversation:2",
    }


def test_conversations_filters_non_conversation_types_from_included():
    """included[] may contain Message/MessagingParticipant records too —
    we must only return Conversation records."""
    fake = {
        "data": {
            "data": {
                "messengerConversationsByCategoryQuery": {
                    "*elements": [
                        "urn:li:fsd_messenger_conversation:1",
                        "urn:li:msg_message:WRONG",
                    ],
                    "metadata": {"nextCursor": None},
                }
            }
        },
        "included": [
            {"$type": CONVO_TYPE, "entityUrn": "urn:li:fsd_messenger_conversation:1"},
            {"$type": "com.linkedin.messenger.Message", "entityUrn": "urn:li:msg_message:WRONG"},
        ],
    }
    c = _client()
    with patch.object(c, "_get_json", return_value=fake):
        out = c.fetch_conversations_by_category("INBOX", max_results=5)
    assert len(out) == 1
    assert out[0]["entityUrn"] == "urn:li:fsd_messenger_conversation:1"
