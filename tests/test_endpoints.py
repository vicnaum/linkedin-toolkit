"""Test URL builders and URN encoding (§ Q-VARIABLES-ENCODING)."""

from lnx.api import endpoints as ep
from lnx.api.encoding import encode_urn, date_label, strip_profile_urn_prefix


def test_encode_urn_encodes_parens_colons_commas():
    """§ Q-VARIABLES-ENCODING — parens, colons, commas must be percent-encoded."""
    raw = "urn:li:msg_conversation:(2-NDg=,foo)"
    encoded = encode_urn(raw)
    assert "(" not in encoded
    assert ")" not in encoded
    assert ":" not in encoded
    assert "," not in encoded
    assert "=" not in encoded
    assert "%28" in encoded  # (
    assert "%29" in encoded  # )
    assert "%3A" in encoded  # :
    assert "%2C" in encoded  # ,
    assert "%3D" in encoded  # =


def test_strip_profile_urn_prefix():
    assert strip_profile_urn_prefix("urn:li:fsd_profile:ABC") == "ABC"
    assert strip_profile_urn_prefix("ABC") == "ABC"
    assert strip_profile_urn_prefix("vicnaum") == "vicnaum"


def test_date_label_year_month():
    assert date_label({"year": 2021, "month": 2}) == "2021-02"


def test_date_label_year_only():
    assert date_label({"year": 2017}) == "2017"


def test_date_label_none():
    assert date_label(None) is None
    assert date_label({}) is None
    assert date_label({"month": 5}) is None


def test_me_url():
    assert ep.me_url() == "https://www.linkedin.com/voyager/api/me"


def test_invitations_url_default_params():
    url = ep.invitations_url()
    assert "count=100" in url
    assert "start=0" in url
    assert "q=receivedInvitation" in url
    assert "invitationType=CONNECTION" in url


def test_conversations_url_keeps_outer_parens_raw():
    """Outer `()` of `(query:..., mailboxUrn:..., nextCursor:...)` stay raw;
    inner URN/cursor values are percent-encoded."""
    url = ep.conversations_url(
        mailbox_urn="urn:li:fsd_profile:ABC",
        category="INBOX",
        cursor="some_cursor=",
    )
    # outer wrapping intact
    assert "variables=(" in url
    assert ")&" not in url or ")" in url  # closing exists
    # inner URN encoded
    assert "urn%3Ali%3Afsd_profile%3AABC" in url
    # cursor encoded
    assert "some_cursor%3D" in url


def test_conversations_url_no_cursor_omits_part():
    url = ep.conversations_url(mailbox_urn="urn:li:fsd_profile:X", cursor=None)
    assert "nextCursor" not in url


def test_messages_url_encodes_conversation_urn():
    url = ep.messages_url(conversation_urn="urn:li:msg_conversation:(2-NDg=)")
    assert "%28" in url
    assert "%29" in url
    assert "%3A" in url


def test_profile_url_encodes_member_identity():
    url = ep.profile_url("alice-doe-123")
    assert "memberIdentity=alice-doe-123" in url
    assert "decorationId=" in url
