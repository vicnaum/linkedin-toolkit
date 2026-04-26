#!/usr/bin/env python3
"""LinkedIn data extraction via internal Voyager REST and GraphQL APIs.

Uses subprocess curl to avoid Python requests TLS fingerprinting detection.
No external dependencies — Python 3.10+ stdlib only.

Verified against LinkedIn's web API as of 2026-04-25.

Auth: extract `li_at` and `JSESSIONID` cookies from a logged-in browser session
(F12 → Application → Cookies → linkedin.com). The CSRF token is the
`JSESSIONID` value verbatim, including the `ajax:` prefix.

Cookies can be passed via flags or env vars:
    LINKEDIN_LI_AT, LINKEDIN_JSESSIONID, LINKEDIN_MAILBOX_URN

Usage:
    python3 linkedin_extract.py --output ./data/                       # all data
    python3 linkedin_extract.py --only invitations
    python3 linkedin_extract.py --only network
    python3 linkedin_extract.py --only conversations
    python3 linkedin_extract.py --only starred
    python3 linkedin_extract.py --only unread
    python3 linkedin_extract.py --only salary

API quirks documented inline (search for "QUIRK:").
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
import urllib.parse
import uuid
from pathlib import Path

DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36"
)


def fmt(value):
    """LinkedIn wraps text fields in AttributedText objects: {text, attributes}.
    Recursively unwrap to plain strings."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        if "text" in value and isinstance(value["text"], str) and "attributes" in value:
            return value["text"]
        return {k: fmt(v) for k, v in value.items()}
    if isinstance(value, list):
        return [fmt(v) for v in value]
    return value


class LinkedInClient:
    def __init__(
        self,
        li_at: str,
        jsessionid: str,
        mailbox_urn: str = "",
        user_agent: str = DEFAULT_UA,
    ):
        self.li_at = li_at
        self.jsessionid = jsessionid
        self.csrf_token = jsessionid  # QUIRK: csrf-token must equal JSESSIONID exactly
        self.mailbox_urn = mailbox_urn
        self.user_agent = user_agent

    def log(self, msg: str):
        print(msg, flush=True)

    # ── HTTP helpers ─────────────────────────────────────────────

    def _curl(self, url: str, *, method: str = "GET", body: str | None = None,
              extra_headers: list[str] | None = None, timeout: int = 20) -> tuple[int, str]:
        """Run a curl request preserving browser TLS fingerprint."""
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
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 5)
            stdout = result.stdout
            # split off the trailing "\n<status>"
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

    # ── Invitations ──────────────────────────────────────────────

    def fetch_invitations(self) -> list[dict]:
        """Pending received invitations.

        QUIRK: response shape is `data.elements` (not top-level `elements`) since 2026.
        Empty when no pending invitations (data.paging.total = 0)."""
        self.log("=== Fetching Invitations ===")
        all_items: list[dict] = []
        start, count = 0, 100
        while True:
            url = (
                "https://www.linkedin.com/voyager/api/relationships/invitationViews"
                f"?count={count}&invitationType=CONNECTION&q=receivedInvitation&start={start}"
            )
            data = self._get_json(url)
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
        cleaned = []
        for el in raw:
            inv = el.get("invitation", {})
            member = inv.get("fromMember", {})
            mutuals = 0
            for insight in el.get("insights", []):
                shared = insight.get("sharedInsight", {})
                for key, val in shared.items():
                    if "SharedConnections" in key:
                        mutuals = val.get("numSharedConnections", 0) or mutuals
            cleaned.append({
                "firstName": fmt(member.get("firstName", "")),
                "lastName": fmt(member.get("lastName", "")),
                "occupation": fmt(member.get("occupation", "")),
                "message": fmt(inv.get("message", "")),
                "mutualConnections": mutuals,
                "sentAt": inv.get("sentTime", 0),
            })
        return cleaned

    # ── Network / Connections ────────────────────────────────────

    def fetch_network(self, since_ms: int | None = None) -> list[dict]:
        """1st-degree connections, sorted RECENTLY_ADDED.

        QUIRK: response uses normalized format — `data.*elements` is a list of URN
        refs and the actual records live in `included[]`. Connection objects link
        to Profile via `*connectedMemberResolutionResult` URN ref.

        If `since_ms` is set, paginate until we hit a connection older than it."""
        self.log("=== Fetching Network Connections ===")
        all_items: list[dict] = []
        start, count = 0, 40
        while True:
            url = (
                "https://www.linkedin.com/voyager/api/relationships/dash/connections"
                f"?count={count}"
                "&decorationId=com.linkedin.voyager.dash.deco.web.mynetwork.ConnectionListWithProfile-16"
                f"&q=search&start={start}&sortType=RECENTLY_ADDED"
            )
            data = self._get_json(url)
            if not data:
                break
            refs = data.get("data", {}).get("*elements") or []
            included = data.get("included") or []
            by_urn = {x.get("entityUrn"): x for x in included if x.get("entityUrn")}
            if not refs:
                break
            page_added = 0
            stop = False
            for cur in refs:
                conn = by_urn.get(cur)
                if not conn:
                    continue
                created = conn.get("createdAt", 0)
                if since_ms is not None and created <= since_ms:
                    stop = True
                    break
                prof = by_urn.get(conn.get("*connectedMemberResolutionResult")) or {}
                all_items.append({
                    "firstName": fmt(prof.get("firstName", "")),
                    "lastName": fmt(prof.get("lastName", "")),
                    "headline": fmt(prof.get("headline", "")) or "",
                    "publicIdentifier": prof.get("publicIdentifier", ""),
                    "profileUrn": prof.get("entityUrn"),
                    "connectionUrn": conn.get("entityUrn"),
                    "connectedAt": created,
                })
                page_added += 1
            self.log(f"  Page {start // count + 1}: +{page_added} (total: {len(all_items)})")
            if stop or len(refs) < count:
                break
            start += count
            time.sleep(0.5)
        return all_items

    # ── Conversations ────────────────────────────────────────────

    CONVERSATION_QUERY_ID = "messengerConversations.9501074288a12f3ae9e3c7ea243bccbf"
    MESSAGE_QUERY_ID = "messengerMessages.5846eeb71c981f11e0134cb6626cc314"
    # QUIRK: response root key fluctuates — always check all three.
    CONVERSATION_ROOT_KEYS = (
        "messengerConversationsByCategoryQuery",
        "messengerConversationsByCategory",
        "messengerConversationsBySyncToken",
    )

    def _fetch_conversations_by_category(
        self,
        category: str,
        *,
        max_results: int | None = None,
        stop_when=None,
    ) -> list[dict]:
        """Paginate INBOX/STARRED/etc.

        QUIRK: `lastUpdatedBefore` parameter is silently ignored on plain INBOX
        and returns page 1 forever (the legacy 'pagination trap'). Always use
        `nextCursor` from response metadata."""
        if not self.mailbox_urn:
            raise ValueError("mailbox_urn required")
        all_convos: list[dict] = []
        seen: set[str] = set()
        cursor: str | None = None
        page = 0
        mailbox_enc = urllib.parse.quote(self.mailbox_urn, safe="")

        while True:
            page += 1
            cursor_part = f",nextCursor:{urllib.parse.quote(cursor, safe='')}" if cursor else ""
            variables = (
                f"(query:(predicateUnions:List((conversationCategoryPredicate:(category:{category})))),"
                f"count:20,mailboxUrn:{mailbox_enc}{cursor_part})"
            )
            url = (
                "https://www.linkedin.com/voyager/api/voyagerMessagingGraphQL/graphql"
                f"?queryId={self.CONVERSATION_QUERY_ID}&variables={variables}"
            )
            data = self._get_json(url)
            if not data:
                break

            conv_data = None
            for key in self.CONVERSATION_ROOT_KEYS:
                candidate = data.get("data", {}).get(key)
                if candidate and "elements" in candidate:
                    conv_data = candidate
                    break
            if not conv_data:
                self.log(f"  Page {page}: unexpected keys {list(data.get('data', {}).keys())}")
                break

            elements = conv_data.get("elements") or []
            new_cursor = (conv_data.get("metadata") or {}).get("nextCursor")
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
        return self._fetch_conversations_by_category("INBOX", max_results=max_results)

    def fetch_starred(self) -> list[dict]:
        self.log("=== Fetching Starred Conversations ===")
        return self._fetch_conversations_by_category("STARRED")

    def fetch_unread(self, *, max_results: int = 1000) -> list[dict]:
        """Conversations with read=False or unreadCount>0."""
        self.log("=== Fetching Unread Conversations ===")
        result: list[dict] = []
        all_convos = self._fetch_conversations_by_category("INBOX", max_results=max_results)
        for c in all_convos:
            if c.get("read") is False or (c.get("unreadCount") or 0) > 0:
                result.append(c)
        return result

    def fetch_messages_for_conversations(self, conversations: list[dict]) -> list[dict]:
        """Inline-attach full message threads to each conversation by entityUrn."""
        self.log(f"\n=== Fetching Messages for {len(conversations)} Conversations ===")
        enriched: list[dict] = []
        for i, conv in enumerate(conversations):
            entity_urn = conv.get("entityUrn", "")
            if not entity_urn:
                conv["messages"] = []
                enriched.append(conv)
                continue
            conv_enc = urllib.parse.quote(entity_urn, safe="")
            url = (
                "https://www.linkedin.com/voyager/api/voyagerMessagingGraphQL/graphql"
                f"?queryId={self.MESSAGE_QUERY_ID}&variables=(conversationUrn:{conv_enc})"
            )
            data = self._get_json(url)
            messages: list[dict] = []
            if data:
                root = (
                    data.get("data", {}).get("messengerMessagesBySyncToken")
                    or data.get("data", {}).get("messengerMessagesByAnchorTimestamp")
                    or {}
                )
                for msg in root.get("elements") or []:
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
        """Trim a raw conversation to the useful fields with text unwrapped."""
        host_urn_self = None  # caller may filter, but we keep all participants here
        participants = []
        for p in c.get("conversationParticipants") or []:
            ptype = p.get("participantType") or {}
            if ptype.get("member"):
                m = ptype["member"]
                participants.append({
                    "type": "member",
                    "name": f"{fmt(m.get('firstName', '')) or ''} {fmt(m.get('lastName', '')) or ''}".strip(),
                    "headline": fmt(m.get("headline")) or "",
                    "profileUrl": m.get("profileUrl"),
                    "publicIdentifier": m.get("publicIdentifier"),
                    "hostUrn": p.get("hostIdentityUrn"),
                })
            elif ptype.get("organization"):
                participants.append({
                    "type": "org",
                    "name": fmt(ptype["organization"].get("name")),
                    "hostUrn": p.get("hostIdentityUrn"),
                })
        return {
            "conversationUrn": c.get("entityUrn"),
            "lastActivityAt": c.get("lastActivityAt"),
            "lastReadAt": c.get("lastReadAt"),
            "unreadCount": c.get("unreadCount"),
            "read": c.get("read"),
            "categories": c.get("categories"),
            "title": fmt(c.get("title")),
            "shortHeadline": fmt(c.get("shortHeadlineText")),
            "participants": participants,
            "messages": c.get("messages") or [],
        }

    # ── Mutations: star / unstar / send ──────────────────────────

    def add_category(self, conversation_urns: list[str], category: str = "STARRED") -> int:
        """Add a category (e.g. STARRED) to one or more conversations."""
        url = (
            "https://www.linkedin.com/voyager/api/"
            "voyagerMessagingDashMessengerConversations?action=addCategory"
        )
        return self._post(url, {"conversationUrns": conversation_urns, "category": category})

    def remove_category(self, conversation_urns: list[str], category: str = "STARRED") -> int:
        url = (
            "https://www.linkedin.com/voyager/api/"
            "voyagerMessagingDashMessengerConversations?action=removeCategory"
        )
        return self._post(url, {"conversationUrns": conversation_urns, "category": category})

    def send_message(self, conversation_urn: str, text: str) -> int:
        """Send a plain-text message to an existing conversation."""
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
        url = (
            "https://www.linkedin.com/voyager/api/"
            "voyagerMessagingDashMessengerMessages?action=createMessage"
        )
        return self._post(url, body)

    # ── Profile fetch by public identifier ───────────────────────

    PROFILE_DECORATION = (
        "com.linkedin.voyager.dash.deco.identity.profile.FullProfileWithEntities-101"
    )

    def fetch_profile(self, public_id: str, *, sleep_after: float = 0.6) -> dict:
        """Fetch a member profile by public identifier (or bare profile id).

        Endpoint:
            GET /voyager/api/identity/dash/profiles
                ?q=memberIdentity
                &memberIdentity=<public_id_or_bare_profile_id>
                &decorationId=<FullProfileWithEntities-101>

        QUIRK: response is normalized — `data.*elements[0]` is the URN of the
        TARGET profile. The `included[]` array often contains *additional*
        Profile records (e.g. recommenders, position company creators), so we
        MUST resolve by URN — never just `find($type==Profile)`.

        QUIRK: positions live behind a two-level CollectionResponse:
            Profile.*profilePositionGroups -> CollectionResponse.*elements
              -> PositionGroup.*profilePositionInPositionGroup -> CollectionResponse.*elements
              -> Position
        Filtering all `Position` records globally would mix in stale ones.

        QUIRK: location text is in `geoLocation.geoUrn -> Geo.defaultLocalizedName`,
        not in `locationName` (which is usually null on modern profiles).

        Returns dict with publicId / firstName / lastName / headline / location /
        currentCompany / currentTitle / summary / experience[]. Missing fields
        are `None`.

        Default 0.6s sleep after each call. Empirically clean at this rate.
        """
        # Strip a urn:li:fsd_profile: prefix if passed
        member_identity = public_id
        if member_identity.startswith("urn:li:fsd_profile:"):
            member_identity = member_identity[len("urn:li:fsd_profile:"):]

        url = (
            "https://www.linkedin.com/voyager/api/identity/dash/profiles"
            f"?q=memberIdentity&memberIdentity={urllib.parse.quote(member_identity, safe='')}"
            f"&decorationId={self.PROFILE_DECORATION}"
        )
        data = self._get_json(url)
        result = self._normalize_profile(data) if data else self._empty_profile()
        if sleep_after > 0:
            time.sleep(sleep_after)
        return result

    @staticmethod
    def _empty_profile() -> dict:
        return {
            "publicId": None, "firstName": None, "lastName": None,
            "headline": None, "location": None, "currentCompany": None,
            "currentTitle": None, "summary": None, "experience": [],
        }

    @staticmethod
    def _date_label(d: dict | None) -> str | None:
        if not d:
            return None
        if d.get("year") and d.get("month"):
            return f"{d['year']}-{int(d['month']):02d}"
        if d.get("year"):
            return str(d["year"])
        return None

    @classmethod
    def _normalize_profile(cls, json_doc: dict) -> dict:
        included = (json_doc or {}).get("included") or []
        by_urn = {x.get("entityUrn"): x for x in included if x.get("entityUrn")}

        # Find the target Profile via data.*elements (NOT a global type-filter —
        # see the QUIRK comment above).
        target_urn = None
        elements = ((json_doc or {}).get("data") or {}).get("*elements")
        if elements:
            target_urn = elements[0]
        profile = by_urn.get(target_urn) if target_urn else None
        if not profile or profile.get("$type") != "com.linkedin.voyager.dash.identity.profile.Profile":
            for x in included:
                if x.get("$type") == "com.linkedin.voyager.dash.identity.profile.Profile":
                    profile = x
                    break
        if not profile:
            return cls._empty_profile()

        # Location resolution
        location = profile.get("locationName")
        if not location:
            geo_loc = profile.get("geoLocation") or {}
            geo_urn = geo_loc.get("geoUrn")
            if geo_urn:
                geo = by_urn.get(geo_urn) or {}
                location = (
                    geo.get("defaultLocalizedName")
                    or geo.get("defaultLocalizedNameWithoutCountryName")
                )

        # Walk the position graph
        positions: list[dict] = []
        pg_coll = by_urn.get(profile.get("*profilePositionGroups"))
        for pg_urn in (pg_coll or {}).get("*elements") or []:
            pg = by_urn.get(pg_urn) or {}
            inner = by_urn.get(pg.get("*profilePositionInPositionGroup"))
            for p_urn in (inner or {}).get("*elements") or []:
                p = by_urn.get(p_urn)
                if p and p.get("$type") == "com.linkedin.voyager.dash.identity.profile.Position":
                    positions.append(p)

        def _start_key(p: dict) -> int:
            s = (p.get("dateRange") or {}).get("start") or {}
            return (s.get("year") or 0) * 12 + (s.get("month") or 0)

        positions.sort(key=_start_key, reverse=True)

        experience: list[dict] = []
        for p in positions:
            dr = p.get("dateRange") or {}
            company = fmt(p.get("companyName"))
            if not company and p.get("*company"):
                co = by_urn.get(p["*company"]) or {}
                company = fmt(co.get("name")) or None
            start = cls._date_label(dr.get("start"))
            end = cls._date_label(dr.get("end")) if dr.get("end") else ("present" if start else None)
            experience.append({
                "company": company or None,
                "title": fmt(p.get("title")) or None,
                "from": start,
                "to": end,
                "location": fmt(p.get("locationName")) or fmt(p.get("geoLocationName")) or None,
                "description": fmt(p.get("description")) or None,
            })

        current = next((e for e in experience if e["to"] == "present"), None)
        if current is None and experience:
            current = experience[0]
        current = current or {}

        return {
            "publicId": profile.get("publicIdentifier") or None,
            "firstName": fmt(profile.get("firstName")) or None,
            "lastName": fmt(profile.get("lastName")) or None,
            "headline": fmt(profile.get("headline")) or None,
            "location": location or None,
            "currentCompany": current.get("company") or None,
            "currentTitle": current.get("title") or None,
            "summary": fmt(profile.get("summary")) or None,
            "experience": experience,
        }

    # ── Salary extraction ────────────────────────────────────────

    SALARY_PATTERN = re.compile(
        r"(\$[\d,.]+[kK]?"
        r"|\d+[kK]\s*/\s*(?:year|yr|month|mo|annum)"
        r"|[\d,.]+\s*(?:USD|EUR|PLN|GBP)"
        r"|\d+[,.]?\d*\s*(?:PLN|USD|EUR)/[hH]"
        r"|(?:salary|compensation|comp|rate|package|TC|total comp|base salary|base pay)[\s:]*[\$€]?[\d,.]+[kK]?"
        r"|(?:upto|up to|from)\s*[\$€]?[\d,.]+[kK]?)",
        re.IGNORECASE,
    )

    def extract_salary_mentions(self, conversations: list[dict]) -> list[dict]:
        self.log("=== Extracting Salary Mentions ===")
        findings = []
        for conv in conversations:
            for msg in conv.get("messages", []):
                body = msg.get("body", "") or ""
                matches = self.SALARY_PATTERN.findall(body)
                if matches:
                    findings.append({
                        "conversationUrn": conv.get("conversationUrn") or conv.get("entityUrn"),
                        "matches": matches,
                        "snippet": body[:200].replace("\n", " "),
                        "deliveredAt": msg.get("deliveredAt", 0),
                    })
        self.log(f"  Found {len(findings)} salary-mention messages")
        return findings


# ── CLI ──────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="LinkedIn data extraction via internal APIs")
    parser.add_argument("--li-at", default=os.environ.get("LINKEDIN_LI_AT", ""), help="li_at cookie (or env LINKEDIN_LI_AT)")
    parser.add_argument("--jsessionid", default=os.environ.get("LINKEDIN_JSESSIONID", ""), help="JSESSIONID cookie incl. ajax: prefix (or env LINKEDIN_JSESSIONID)")
    parser.add_argument("--mailbox-urn", default=os.environ.get("LINKEDIN_MAILBOX_URN", ""), help="urn:li:fsd_profile:YOUR_ID (or env LINKEDIN_MAILBOX_URN)")
    parser.add_argument("--user-agent", default=DEFAULT_UA)
    parser.add_argument("--output", "-o", default=".", help="Output directory (default: cwd)")
    parser.add_argument("--only", choices=["invitations", "network", "conversations", "starred", "unread", "salary"], help="Run only one stage")
    parser.add_argument("--network-since-ms", type=int, default=None, help="Stop network pagination at this epoch ms")
    parser.add_argument("--max-conversations", type=int, default=None, help="Cap INBOX pagination")
    args = parser.parse_args()

    if not args.li_at or not args.jsessionid:
        parser.error("--li-at and --jsessionid (or env LINKEDIN_LI_AT / LINKEDIN_JSESSIONID) are required")

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    client = LinkedInClient(
        li_at=args.li_at,
        jsessionid=args.jsessionid,
        mailbox_urn=args.mailbox_urn,
        user_agent=args.user_agent,
    )

    targets = [args.only] if args.only else ["invitations", "network", "conversations", "salary"]

    if "invitations" in targets:
        raw = client.fetch_invitations()
        clean = client.clean_invitations(raw)
        (out / "invitations_raw.json").write_text(json.dumps(raw, indent=2, ensure_ascii=False))
        (out / "invitations_clean.json").write_text(json.dumps(clean, indent=2, ensure_ascii=False))
        client.log(f"  Saved {len(raw)} invitations")

    if "network" in targets:
        items = client.fetch_network(since_ms=args.network_since_ms)
        (out / "network_clean.json").write_text(json.dumps(items, indent=2, ensure_ascii=False))
        client.log(f"  Saved {len(items)} connections")

    conversations: list[dict] = []
    if "conversations" in targets or "salary" in targets:
        raw = client.fetch_conversations(max_results=args.max_conversations)
        raw = client.fetch_messages_for_conversations(raw)
        cleaned = [client.clean_conversation(c) for c in raw]
        (out / "conversations_with_messages.json").write_text(
            json.dumps(cleaned, indent=2, ensure_ascii=False)
        )
        conversations = cleaned
        client.log(f"  Saved {len(cleaned)} conversations with messages")

    if "starred" in targets:
        raw = client.fetch_starred()
        raw = client.fetch_messages_for_conversations(raw)
        cleaned = [client.clean_conversation(c) for c in raw]
        (out / "starred_with_messages.json").write_text(json.dumps(cleaned, indent=2, ensure_ascii=False))
        client.log(f"  Saved {len(cleaned)} starred conversations")

    if "unread" in targets:
        raw = client.fetch_unread()
        raw = client.fetch_messages_for_conversations(raw)
        cleaned = [client.clean_conversation(c) for c in raw]
        (out / "unread_with_messages.json").write_text(json.dumps(cleaned, indent=2, ensure_ascii=False))
        client.log(f"  Saved {len(cleaned)} unread conversations")

    if "salary" in targets and conversations:
        salary = client.extract_salary_mentions(conversations)
        (out / "salary_mentions.json").write_text(json.dumps(salary, indent=2, ensure_ascii=False))
        client.log(f"  Saved {len(salary)} salary mentions")

    client.log("\n=== Done ===")


if __name__ == "__main__":
    main()
