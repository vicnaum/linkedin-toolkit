"""LinkedIn Voyager API client.

Public surface:
    from lnx.api import LinkedInClient

The client is split into focused modules:
    encoding   — AttributedText unwrap, URN encoding, date labels
    endpoints  — URL builders, query IDs, decoration constants
    normalize  — resolver for LinkedIn's normalized JSON shape (data + included)
    client     — LinkedInClient with HTTP transport + high-level methods

See `references/endpoints.md` for the canonical API spec and named quirks
(Q-CSRF-EXACT, Q-PAGINATION-TRAP, Q-NORMALIZED-RESOLVE, etc.).
"""

from lnx.api.client import LinkedInClient
from lnx.api.encoding import fmt, encode_urn, date_label

__all__ = ["LinkedInClient", "fmt", "encode_urn", "date_label"]
