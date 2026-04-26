"""Phase 1 — pull raw data from LinkedIn.

This is a thin wrapper around `lnx.api.LinkedInClient` that writes the
results to disk in the standard layout:

    {output}/invitations.json
    {output}/network.json
    {output}/conversations.json    (with messages inline; cleaned)
    {output}/starred.json
    {output}/unread.json
    {output}/profile_cache.json    (managed separately by the browser cacher)
"""

from __future__ import annotations

import json
from pathlib import Path

from lnx.api import LinkedInClient


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))


def fetch_invitations(client: LinkedInClient, *, output: Path) -> int:
    raw = client.fetch_invitations()
    cleaned = client.clean_invitations(raw)
    _write_json(output / "invitations.json", cleaned)
    return len(cleaned)


def fetch_network(client: LinkedInClient, *, output: Path, since_ms: int | None = None) -> int:
    items = client.fetch_network(since_ms=since_ms)
    _write_json(output / "network.json", items)
    return len(items)


def fetch_conversations(
    client: LinkedInClient,
    *,
    output: Path,
    category: str = "INBOX",
    max_results: int | None = None,
    with_messages: bool = True,
) -> int:
    raw = client.fetch_conversations_by_category(category, max_results=max_results)
    if with_messages:
        raw = client.fetch_messages_for_conversations(raw)
    cleaned = [client.clean_conversation(c) for c in raw]
    name = {
        "INBOX": "conversations.json",
        "STARRED": "starred.json",
    }.get(category, f"conversations_{category.lower()}.json")
    _write_json(output / name, cleaned)
    return len(cleaned)


def fetch_unread(client: LinkedInClient, *, output: Path, max_results: int = 1000) -> int:
    raw = client.fetch_unread(max_results=max_results)
    raw = client.fetch_messages_for_conversations(raw)
    cleaned = [client.clean_conversation(c) for c in raw]
    _write_json(output / "unread.json", cleaned)
    return len(cleaned)
