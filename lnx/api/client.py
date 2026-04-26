"""LinkedInClient — Voyager API client (HTTP transport + high-level methods).

Uses subprocess curl to preserve browser TLS fingerprint (Python `requests`
gets flagged by LinkedIn's edge sometimes).

See `references/endpoints.md` for the canonical API spec and named quirks.
"""

from __future__ import annotations

import json
import subprocess
import time
import uuid
from typing import Callable, Iterable

from lnx.api import endpoints as ep
from lnx.api.encoding import fmt, strip_profile_urn_prefix
from lnx.api.normalize import (
    build_index,
    clean_conversation,
    clean_invitations,
    empty_profile,
    normalize_connection_page,
    normalize_profile,
)

DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36"
)


class LinkedInClient:
    """Thin client around the Voyager API with retry/quirk handling.

    Construct with cookie values from a logged-in browser session:
        client = LinkedInClient(li_at="AQED...", jsessionid="ajax:1234567890",
                                mailbox_urn="urn:li:fsd_profile:ACoAA<id>")

    Or use `LinkedInClient.from_env()` to read from env vars / credential file.
    """

    def __init__(
        self,
        li_at: str,
        jsessionid: str,
        mailbox_urn: str = "",
        user_agent: str = DEFAULT_UA,
    ):
        self.li_at = li_at
        self.jsessionid = jsessionid
        # § Q-CSRF-EXACT — csrf-token must equal JSESSIONID verbatim
        self.csrf_token = jsessionid
        self.mailbox_urn = mailbox_urn
        self.user_agent = user_agent

    # ── Convenience constructors ─────────────────────────────────

    @classmethod
    def from_env(cls) -> "LinkedInClient":
        """Construct from $LINKEDIN_LI_AT / $LINKEDIN_JSESSIONID / $LINKEDIN_MAILBOX_URN.

        Falls back to ~/.config/lnx/credentials.json if the env vars are unset.
        """
        from lnx import auth  # lazy to avoid circular at import time

        creds = auth.load()
        if not creds.get("li_at") or not creds.get("jsessionid"):
            raise RuntimeError(
                "No LinkedIn credentials found. Either set LINKEDIN_LI_AT / "
                "LINKEDIN_JSESSIONID env vars, or run `lnx auth set --li-at ... "
                "--jsessionid ...`."
            )
        return cls(
            li_at=creds["li_at"],
            jsessionid=creds["jsessionid"],
            mailbox_urn=creds.get("mailbox_urn", ""),
        )

    # ── Logging ──────────────────────────────────────────────────

    def log(self, msg: str) -> None:
        print(msg, flush=True)

    # ── HTTP transport (curl subprocess) ─────────────────────────

    def _curl(
        self,
        url: str,
        *,
        method: str = "GET",
        body: str | None = None,
        extra_headers: list[str] | None = None,
        timeout: int = 20,
    ) -> tuple[int, str]:
        """Run a curl request preserving browser TLS fingerprint.

        Returns (status_code, body). On transport error, returns (0, "").
        """
        cmd = [
            "curl", "-s", "-o", "-", "-w", "\n%{http_code}",
            "--max-time", str(timeout), url,
            "-X", method,
            "-H", f"csrf-token: {self.csrf_token}",
            "-b", f'li_at={self.li_at}; JSESSIONID="{self.jsessionid}"',
            "-H", f"user-agent: {self.user_agent}",
            "-H", "x-restli-protocol-version: 2.0.0",
            "-H", "accept: application/vnd.linkedin.normalized+json+2.1",
        ]
        if body is not None:
            cmd += ["-H", "content-type: application/json", "-d", body]
        if extra_headers:
            for h in extra_headers:
                cmd += ["-H", h]

        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout + 5
            )
            stdout = result.stdout
            if "\n" in stdout:
                payload, status_line = stdout.rsplit("\n", 1)
            else:
                payload, status_line = stdout, "0"
            try:
                status = int(status_line.strip())
            except ValueError:
                status = 0
            return status, payload
        except (subprocess.TimeoutExpired, OSError) as e:
            self.log(f"  curl error: {e}")
            return 0, ""

    def _get_json(self, url: str, timeout: int = 20) -> dict | None:
        status, body = self._curl(url, timeout=timeout)
        if status != 200 or not body.strip():
            if status not in (200, 204):
                self.log(f"  HTTP {status} on {url[:120]}")
            return None
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return None

    def _post(self, url: str, body: dict, timeout: int = 20) -> int:
        status, _ = self._curl(url, method="POST", body=json.dumps(body), timeout=timeout)
        return status

    # ── Identity ─────────────────────────────────────────────────

    def fetch_me(self) -> dict | None:
        """Fetch /voyager/api/me. Returns the raw normalized response."""
        return self._get_json(ep.me_url())

    def discover_mailbox_urn(self) -> str | None:
        """Discover the mailbox URN by fetching /me and reading the MiniProfile."""
        data = self.fetch_me()
        if not data:
            return None
        for x in data.get("included") or []:
            if "MiniProfile" in (x.get("$type") or ""):
                profile_id = (x.get("entityUrn") or "").split(":")[-1]
                if profile_id:
                    return f"urn:li:fsd_profile:{profile_id}"
        return None

    # ── Invitations ──────────────────────────────────────────────

    def fetch_invitations(self) -> list[dict]:
        """Pending received invitations (paginated).

        See § Q-DATA-ELEMENTS-NESTED — elements live under `data.elements`.
        """
        self.log("=== Fetching Invitations ===")
        all_items: list[dict] = []
        start, count = 0, 100
        while True:
            data = self._get_json(ep.invitations_url(count=count, start=start))
            if not data:
                break
            elements = data.get("data", {}).get("elements") or data.get("elements") or []
            if not elements:
                break
            all_items.extend(elements)
            self.log(f"  Page {start // count + 1}: +{len(elements)} (total: {len(all_items)})")
            if len(elements) < count:
                break
            start += count
            time.sleep(0.5)
        return all_items

    @staticmethod
    def clean_invitations(raw: list[dict]) -> list[dict]:
        """Static convenience — re-export from normalize."""
        return clean_invitations(raw)

    # ── Network / Connections ────────────────────────────────────

    def fetch_network(self, since_ms: int | None = None) -> list[dict]:
        """1st-degree connections, sorted RECENTLY_ADDED.

        See § Q-NORMALIZED-RESOLVE — uses the data + included resolver.

        If `since_ms` is set, paginate until we hit a connection older than it
        (exclusive — connections at exactly `since_ms` are skipped).
        """
        self.log("=== Fetching Network Connections ===")
        all_items: list[dict] = []
        start, count = 0, 40
        while True:
            data = self._get_json(ep.connections_url(count=count, start=start))
            page = normalize_connection_page(data) if data else []
            if not page:
                break
            page_added = 0
            stop = False
            for entry in page:
                if since_ms is not None and entry["connectedAt"] <= since_ms:
                    stop = True
                    break
                all_items.append(entry)
                page_added += 1
            self.log(f"  Page {start // count + 1}: +{page_added} (total: {len(all_items)})")
            if stop or len(page) < count:
                break
            start += count
            time.sleep(0.5)
        return all_items

    # ── Conversations ────────────────────────────────────────────

    def fetch_conversations_by_category(
        self,
        category: str,
        *,
        max_results: int | None = None,
        stop_when: Callable[[dict], bool] | None = None,
    ) -> list[dict]:
        """Paginate INBOX/STARRED/ARCHIVE/etc.

        See § Q-PAGINATION-TRAP — must use `nextCursor`, never `lastUpdatedBefore`.
        See § Q-FLUCTUATING-ROOT-KEY — probe all three root key candidates.
        See § Q-DATA-DOUBLE-WRAP — response is wrapped in an extra `data`
        layer; the rootKey lives at `j.data.data.<rootKey>`, not
        `j.data.<rootKey>`. We probe both for backward-compat.
        See § Q-CONVERSATIONS-NORMALIZED — root has `*elements` (URN refs);
        Conversation records live in `included[]` filtered by $type.
        """
        if not self.mailbox_urn:
            raise ValueError("mailbox_urn required (set on client or via from_env)")
        all_convos: list[dict] = []
        seen: set[str] = set()
        cursor: str | None = None
        page = 0

        while True:
            page += 1
            data = self._get_json(
                ep.conversations_url(
                    mailbox_urn=self.mailbox_urn, category=category, cursor=cursor
                )
            )
            if not data:
                break

            # § Q-DATA-DOUBLE-WRAP — try the new j.data.data.<key> shape
            # first, then fall back to the legacy j.data.<key> shape.
            outer = data.get("data", {}) or {}
            inner = outer.get("data") if isinstance(outer.get("data"), dict) else outer

            conv_data = None
            for key in ep.CONVERSATION_ROOT_KEYS:
                candidate = inner.get(key)
                if candidate and ("elements" in candidate or "*elements" in candidate):
                    conv_data = candidate
                    break
            if not conv_data:
                self.log(f"  Page {page}: unexpected keys outer={list(outer.keys())} inner={list(inner.keys())}")
                break

            new_cursor = (conv_data.get("metadata") or {}).get("nextCursor")

            # § Q-CONVERSATIONS-NORMALIZED — prefer normalized resolution
            # (URN refs in *elements + records in included[]), fall back to
            # legacy inline `elements` array.
            elements: list[dict] = []
            included = data.get("included") or []
            if "*elements" in conv_data:
                index = {x.get("entityUrn"): x for x in included if x.get("entityUrn")}
                CONVO_TYPE = "com.linkedin.messenger.Conversation"
                for urn_ref in conv_data.get("*elements") or []:
                    rec = index.get(urn_ref)
                    if rec and rec.get("$type") == CONVO_TYPE:
                        elements.append(rec)
            else:
                elements = conv_data.get("elements") or []

            if not elements:
                break

            stop = False
            for el in elements:
                urn = el.get("entityUrn")
                if not urn or urn in seen:
                    continue
                seen.add(urn)
                if stop_when and stop_when(el):
                    stop = True
                    continue
                all_convos.append(el)

            self.log(f"  Page {page} ({category}): total {len(all_convos)}")
            if stop:
                break
            if max_results and len(all_convos) >= max_results:
                break
            if not new_cursor:
                break
            cursor = new_cursor
            time.sleep(0.4)

        return all_convos

    def fetch_conversations(self, *, max_results: int | None = None) -> list[dict]:
        self.log("=== Fetching Conversations (INBOX) ===")
        return self.fetch_conversations_by_category("INBOX", max_results=max_results)

    def fetch_starred(self) -> list[dict]:
        self.log("=== Fetching Starred Conversations ===")
        return self.fetch_conversations_by_category("STARRED")

    def fetch_unread(self, *, max_results: int = 1000) -> list[dict]:
        """Conversations with read=False or unreadCount>0.

        See § Q-NO-UNREAD-CATEGORY — there's no `category:UNREAD`; we filter
        client-side after paginating INBOX.
        """
        self.log("=== Fetching Unread Conversations ===")
        all_convos = self.fetch_conversations_by_category("INBOX", max_results=max_results)
        return [c for c in all_convos if c.get("read") is False or (c.get("unreadCount") or 0) > 0]

    def fetch_messages_for_conversations(self, conversations: list[dict]) -> list[dict]:
        """Inline-attach full message threads to each conversation by entityUrn.

        See § Q-DATA-DOUBLE-WRAP — also probes j.data.data.<key>.
        """
        self.log(f"\n=== Fetching Messages for {len(conversations)} Conversations ===")
        enriched: list[dict] = []
        for i, conv in enumerate(conversations):
            entity_urn = conv.get("entityUrn", "")
            if not entity_urn:
                conv["messages"] = []
                enriched.append(conv)
                continue
            data = self._get_json(ep.messages_url(conversation_urn=entity_urn))
            messages: list[dict] = []
            if data:
                outer = data.get("data", {}) or {}
                inner = outer.get("data") if isinstance(outer.get("data"), dict) else outer
                root = None
                for key in ep.MESSAGE_ROOT_KEYS:
                    root = inner.get(key)
                    if root:
                        break
                root = root or {}
                # Messages may also be normalized — resolve via included[] if
                # *elements is present, else fall back to inline elements.
                msg_records: list[dict] = []
                included = data.get("included") or []
                if "*elements" in root:
                    index = {x.get("entityUrn"): x for x in included if x.get("entityUrn")}
                    MSG_TYPE = "com.linkedin.messenger.Message"
                    for urn_ref in root.get("*elements") or []:
                        rec = index.get(urn_ref)
                        if rec and rec.get("$type") == MSG_TYPE:
                            msg_records.append(rec)
                else:
                    msg_records = root.get("elements") or []
                for msg in msg_records:
                    body = fmt(msg.get("body") or {})
                    if isinstance(body, dict):
                        body = body.get("text", "")
                    messages.append({
                        "messageUrn": msg.get("entityUrn"),
                        "body": body or "",
                        "deliveredAt": msg.get("deliveredAt", 0),
                        "subject": msg.get("subject"),
                        "senderHostUrn": (msg.get("sender") or {}).get("hostIdentityUrn"),
                    })
            conv["messages"] = messages
            enriched.append(conv)
            if (i + 1) % 50 == 0 or i == 0:
                self.log(f"  {i + 1}/{len(conversations)} processed")
            time.sleep(0.25)
        return enriched

    @staticmethod
    def clean_conversation(c: dict) -> dict:
        return clean_conversation(c)

    def iter_conversations(
        self,
        category: str = "INBOX",
        *,
        max_results: int | None = None,
    ) -> Iterable[dict]:
        """Generator form — yield one conversation at a time.

        Useful for incremental cutoff-based scrapes. Caller can break the loop.
        """
        for c in self.fetch_conversations_by_category(category, max_results=max_results):
            yield c

    # ── Mailbox counts ───────────────────────────────────────────

    def fetch_mailbox_counts(self) -> dict[str, int]:
        """Fetch unread conversation count per category.

        See § Q-DATA-DOUBLE-WRAP and § Q-MAILBOX-COUNTS-RENAMED — the live
        2026-04 response wraps in an extra `data` layer and uses the root
        key `messengerMailboxCountsByMailbox` (not `messengerMailboxCounts`)
        with a `CollectionResponse.elements` array.

        Returns a flat dict {category: unreadConversationCount}. Empty on
        error.
        """
        if not self.mailbox_urn:
            raise ValueError("mailbox_urn required")
        data = self._get_json(ep.mailbox_counts_url(mailbox_urn=self.mailbox_urn))
        if not data:
            return {}
        outer = data.get("data") or {}
        inner = outer.get("data") if isinstance(outer.get("data"), dict) else outer
        root = (
            inner.get("messengerMailboxCountsByMailbox")
            or inner.get("messengerMailboxCounts")
            or {}
        )
        out: dict[str, int] = {}
        for el in root.get("elements") or []:
            cat = el.get("category")
            if cat:
                out[cat] = el.get("unreadConversationCount") or 0
        return out

    # ── Mutations ────────────────────────────────────────────────

    def add_category(
        self, conversation_urns: list[str], category: str = "STARRED"
    ) -> int:
        """Add a category (e.g. STARRED) to one or more conversations.

        Returns HTTP status. 204 = success. See § Q-503-WARMUP.
        """
        return self._post(
            ep.add_category_url(),
            {"conversationUrns": conversation_urns, "category": category},
        )

    def remove_category(
        self, conversation_urns: list[str], category: str = "STARRED"
    ) -> int:
        return self._post(
            ep.remove_category_url(),
            {"conversationUrns": conversation_urns, "category": category},
        )

    def send_message(self, conversation_urn: str, text: str) -> int:
        """Send a plain-text message to an existing conversation.

        Returns HTTP status. 201 = success.
        """
        if not self.mailbox_urn:
            raise ValueError("mailbox_urn required")
        body = {
            "message": {
                "body": {"attributes": [], "text": text},
                "renderContentUnions": [],
                "conversationUrn": conversation_urn,
                "originToken": str(uuid.uuid4()),
            },
            "mailboxUrn": self.mailbox_urn,
            "trackingId": uuid.uuid4().hex[:22],
            "dedupeByClientGeneratedToken": False,
        }
        return self._post(ep.create_message_url(), body)

    # ── Profile fetch ────────────────────────────────────────────

    def fetch_profile(self, public_id: str, *, sleep_after: float = 0.6) -> dict:
        """Fetch a member profile by public identifier (or bare profile id).

        See § Q-MEMBERIDENTITY-NO-FULL-URN — strip `urn:li:fsd_profile:` prefix.
        See § Q-MULTIPLE-PROFILES, § Q-POSITION-GRAPH-WALK — handled by the
        normalizer in `lnx.api.normalize`.

        Default 0.6s sleep after each call (empirically clean).
        """
        member_identity = strip_profile_urn_prefix(public_id)
        data = self._get_json(ep.profile_url(member_identity))
        result = normalize_profile(data) if data else empty_profile()
        if sleep_after > 0:
            time.sleep(sleep_after)
        return result

    # NOTE: salary extraction was previously a regex method on this class
    # (`SALARY_PATTERN` / `extract_salary_mentions`). It moved to the Phase 2
    # sub-agent — see `lnx/prompts/classify_opportunities.md`. The agent reads
    # message text directly and emits structured comp_base_min_usd /
    # comp_base_max_usd / comp_currency / equity_or_tokens fields; no regex.
