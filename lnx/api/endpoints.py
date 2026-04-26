"""URL builders + query IDs for the Voyager API.

Centralised so we can search-and-replace if LinkedIn rotates queryIds.
See `references/endpoints.md` for the canonical reference.
"""

from __future__ import annotations

from lnx.api.encoding import encode_urn

BASE = "https://www.linkedin.com/voyager/api"

# GraphQL query IDs (rotate occasionally — keep these in one place)
CONVERSATION_QUERY_ID = "messengerConversations.9501074288a12f3ae9e3c7ea243bccbf"
MESSAGE_QUERY_ID = "messengerMessages.5846eeb71c981f11e0134cb6626cc314"
MAILBOX_COUNTS_QUERY_ID = "messengerMailboxCounts.fc528a5a81a76dff212a4a3d2d48e84b"

# Profile decoration — controls which fields/expansions come back.
PROFILE_DECORATION = (
    "com.linkedin.voyager.dash.deco.identity.profile.FullProfileWithEntities-101"
)

# Connection decoration
CONNECTION_DECORATION = (
    "com.linkedin.voyager.dash.deco.web.mynetwork.ConnectionListWithProfile-16"
)

# § Q-FLUCTUATING-ROOT-KEY — response root may be any of these
CONVERSATION_ROOT_KEYS = (
    "messengerConversationsByCategoryQuery",
    "messengerConversationsByCategory",
    "messengerConversationsBySyncToken",
)

# § Q-FLUCTUATING-ROOT-KEY (messages variant)
MESSAGE_ROOT_KEYS = (
    "messengerMessagesBySyncToken",
    "messengerMessagesByAnchorTimestamp",
)


def me_url() -> str:
    return f"{BASE}/me"


def invitations_url(*, count: int = 100, start: int = 0) -> str:
    return (
        f"{BASE}/relationships/invitationViews"
        f"?count={count}&invitationType=CONNECTION&q=receivedInvitation&start={start}"
    )


def connections_url(*, count: int = 40, start: int = 0) -> str:
    return (
        f"{BASE}/relationships/dash/connections"
        f"?count={count}"
        f"&decorationId={CONNECTION_DECORATION}"
        f"&q=search&start={start}&sortType=RECENTLY_ADDED"
    )


def conversations_url(
    *,
    mailbox_urn: str,
    category: str = "INBOX",
    count: int = 20,
    cursor: str | None = None,
) -> str:
    """Build the conversations-list GraphQL URL.

    The `variables=(...)` value is encoded carefully:
    - The outer `()` are raw.
    - Inner URN/cursor values are percent-encoded via `encode_urn` (see
      § Q-VARIABLES-ENCODING).
    """
    cursor_part = f",nextCursor:{encode_urn(cursor)}" if cursor else ""
    variables = (
        f"(query:(predicateUnions:List((conversationCategoryPredicate:(category:{category})))),"
        f"count:{count},mailboxUrn:{encode_urn(mailbox_urn)}{cursor_part})"
    )
    return f"{BASE}/voyagerMessagingGraphQL/graphql?queryId={CONVERSATION_QUERY_ID}&variables={variables}"


def messages_url(*, conversation_urn: str) -> str:
    return (
        f"{BASE}/voyagerMessagingGraphQL/graphql"
        f"?queryId={MESSAGE_QUERY_ID}&variables=(conversationUrn:{encode_urn(conversation_urn)})"
    )


def mailbox_counts_url(*, mailbox_urn: str) -> str:
    return (
        f"{BASE}/voyagerMessagingGraphQL/graphql"
        f"?queryId={MAILBOX_COUNTS_QUERY_ID}&variables=(mailboxUrn:{encode_urn(mailbox_urn)})"
    )


def add_category_url() -> str:
    return f"{BASE}/voyagerMessagingDashMessengerConversations?action=addCategory"


def remove_category_url() -> str:
    return f"{BASE}/voyagerMessagingDashMessengerConversations?action=removeCategory"


def create_message_url() -> str:
    return f"{BASE}/voyagerMessagingDashMessengerMessages?action=createMessage"


def profile_url(member_identity: str) -> str:
    return (
        f"{BASE}/identity/dash/profiles"
        f"?q=memberIdentity&memberIdentity={encode_urn(member_identity)}"
        f"&decorationId={PROFILE_DECORATION}"
    )
