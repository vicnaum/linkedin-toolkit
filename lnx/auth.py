"""Credential store for the toolkit.

Stores LinkedIn cookies at ~/.config/lnx/credentials.json with chmod 0600.
Reads from environment variables first (LINKEDIN_LI_AT / LINKEDIN_JSESSIONID
/ LINKEDIN_MAILBOX_URN), then from the file. Env vars always win.

The HttpOnly `li_at` cookie cannot be read from page-context JS (Q-HTTPONLY-LI-AT).
For headless / CI use, the user pastes it once via `lnx auth set`. For browser
mode (default workflow), we never need to know `li_at` — the browser attaches
it automatically with `credentials: 'include'`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / "lnx"
CREDS_PATH = CONFIG_DIR / "credentials.json"

ENV_LI_AT = "LINKEDIN_LI_AT"
ENV_JSESSIONID = "LINKEDIN_JSESSIONID"
ENV_MAILBOX_URN = "LINKEDIN_MAILBOX_URN"


def _read_file() -> dict:
    if not CREDS_PATH.exists():
        return {}
    try:
        return json.loads(CREDS_PATH.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def load() -> dict:
    """Load credentials. Env vars take precedence over the file."""
    creds = _read_file()
    if os.environ.get(ENV_LI_AT):
        creds["li_at"] = os.environ[ENV_LI_AT]
    if os.environ.get(ENV_JSESSIONID):
        creds["jsessionid"] = os.environ[ENV_JSESSIONID]
    if os.environ.get(ENV_MAILBOX_URN):
        creds["mailbox_urn"] = os.environ[ENV_MAILBOX_URN]
    return creds


def save(
    *,
    li_at: str | None = None,
    jsessionid: str | None = None,
    mailbox_urn: str | None = None,
    source: str = "manual",
) -> dict:
    """Persist credentials. Only non-None fields are updated.

    Stored at ~/.config/lnx/credentials.json with mode 0600.
    """
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    existing = _read_file()
    if li_at is not None:
        existing["li_at"] = li_at
    if jsessionid is not None:
        existing["jsessionid"] = jsessionid
    if mailbox_urn is not None:
        existing["mailbox_urn"] = mailbox_urn
    existing["source"] = source
    CREDS_PATH.write_text(json.dumps(existing, indent=2))
    try:
        CREDS_PATH.chmod(0o600)
    except OSError:
        pass
    return existing


def clear() -> bool:
    """Delete the credentials file. Returns True if it existed."""
    if CREDS_PATH.exists():
        CREDS_PATH.unlink()
        return True
    return False


def status() -> dict:
    """Return a sanitized status dict — no secret values, just presence flags."""
    creds = load()
    return {
        "credentials_path": str(CREDS_PATH),
        "li_at": "set" if creds.get("li_at") else "missing",
        "jsessionid": "set" if creds.get("jsessionid") else "missing",
        "mailbox_urn": creds.get("mailbox_urn") or None,
        "source": creds.get("source"),
    }


def test() -> tuple[bool, str]:
    """Make a /voyager/api/me call to verify creds work.

    Returns (ok, message). On success, message includes the discovered
    public identifier. On failure, message includes the HTTP status or error.
    """
    from lnx.api import LinkedInClient  # lazy

    creds = load()
    if not creds.get("li_at") or not creds.get("jsessionid"):
        return False, "credentials missing (run `lnx auth set --li-at ... --jsessionid ...`)"
    client = LinkedInClient(li_at=creds["li_at"], jsessionid=creds["jsessionid"])
    me = client.fetch_me()
    if not me:
        return False, "auth check failed (HTTP error or empty response — cookies may be expired)"
    for x in me.get("included") or []:
        if "MiniProfile" in (x.get("$type") or ""):
            pid = x.get("publicIdentifier") or "?"
            return True, f"authenticated as {pid}"
    return True, "authenticated (no MiniProfile in response — unusual but creds work)"
