"""Text and URL encoding helpers for the Voyager API.

See `references/endpoints.md` for the named quirks referenced here.
"""

from __future__ import annotations

import urllib.parse


def fmt(value):
    """Recursively unwrap LinkedIn's AttributedText wrapper.

    See § Q-ATTRIBUTED-TEXT in references/endpoints.md.

    Text fields (firstName, lastName, headline, summary, title, body, ...) are
    sometimes wrapped as `{"_type": "...AttributedText", "text": "...", "attributes": []}`.
    This function unwraps recursively while leaving plain values untouched.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        if "text" in value and isinstance(value["text"], str) and "attributes" in value:
            return value["text"]
        return {k: fmt(v) for k, v in value.items()}
    if isinstance(value, list):
        return [fmt(v) for v in value]
    return value


def encode_urn(urn: str) -> str:
    """URL-encode a LinkedIn URN for inclusion in a Voyager URL.

    See § Q-VARIABLES-ENCODING in references/endpoints.md.

    Inside `variables=()` GraphQL grammar, the characters `:`, `(`, `)`, `,`, `=`
    must be percent-encoded. `urllib.parse.quote(safe='')` does this correctly.
    The OUTER `()` of `(conversationUrn:...)` must stay raw — encode the URN
    value with this helper, then assemble the variables string.
    """
    return urllib.parse.quote(urn, safe="")


def date_label(d: dict | None) -> str | None:
    """Format a Voyager dateRange.start/end into 'YYYY-MM' or 'YYYY' or None.

    Voyager date shapes:
      {"year": 2021, "month": 2}   -> "2021-02"
      {"year": 2017}               -> "2017"        (year-only)
      None / {} / {"month": ...}   -> None
    """
    if not d:
        return None
    if d.get("year") and d.get("month"):
        return f"{d['year']}-{int(d['month']):02d}"
    if d.get("year"):
        return str(d["year"])
    return None


def strip_profile_urn_prefix(member_identity: str) -> str:
    """Voyager profile endpoint accepts public ID or bare profile ID, NOT full URN.

    See § Q-MEMBERIDENTITY-NO-FULL-URN in references/endpoints.md.
    """
    prefix = "urn:li:fsd_profile:"
    if member_identity.startswith(prefix):
        return member_identity[len(prefix):]
    return member_identity
