# LinkedIn Voyager API — Canonical Reference

Last verified live: **2026-04-25**.

This is the canonical spec for every Voyager endpoint the toolkit uses. Each endpoint section is self-contained: method + URL + parameters + body + response shape + a copy-pasteable worked example. Cross-references to named quirks (e.g. "see § Q-PAGINATION-TRAP") point to the catalog at the bottom.

## Table of contents

1. [Authentication & required headers](#1-authentication--required-headers)
2. [GET /voyager/api/me — identity discovery](#2-get-voyagerapime--identity-discovery)
3. [GET /voyager/api/relationships/invitationViews — received invitations](#3-get-voyagerapirelationshipsinvitationviews--received-invitations)
4. [GET /voyager/api/relationships/dash/connections — 1st-degree connections](#4-get-voyagerapirelationshipsdashconnections--1st-degree-connections)
5. [GET messengerConversations — list inbox](#5-get-messengerconversations--list-inbox)
6. [GET messengerMailboxCounts — unread counts](#6-get-messengermailboxcounts--unread-counts)
7. [GET messengerMessages — full thread](#7-get-messengermessages--full-thread)
8. [POST messengerConversations:addCategory — star/archive](#8-post-messengerconversationsaddcategory--starachive)
9. [POST messengerMessages:createMessage — send](#9-post-messengermessagescreatemessage--send)
10. [GET /voyager/api/identity/dash/profiles — profile by public ID](#10-get-voyagerapiidentitydashprofiles--profile-by-public-id)
11. [Gotchas & quirks (named)](#11-gotchas--quirks-named)
12. [Cookbook (copy-paste snippets)](#12-cookbook-copy-paste-snippets)
13. [Rate limiting (empirical)](#13-rate-limiting-empirical)
14. [Browser-session integration](#14-browser-session-integration)

---

## 1. Authentication & required headers

LinkedIn's internal API requires two cookies and three headers on every request.

### Cookies

| Cookie | HttpOnly | Source | Use |
|--------|----------|--------|-----|
| `li_at` | **Yes** | DevTools / browser auto-attaches | Session token (~12 month TTL) |
| `JSESSIONID` | No | `document.cookie` | CSRF token (~30 day TTL) |

`li_at` is HttpOnly and **cannot be read by page-context JavaScript** — see § [Q-HTTPONLY-LI-AT](#q-httponly-li-at). For browser-mode workflows that's fine; the browser attaches it automatically when you use `credentials: 'include'`.

### Required headers

```
csrf-token: <JSESSIONID-value-verbatim>
x-restli-protocol-version: 2.0.0
accept: application/vnd.linkedin.normalized+json+2.1
```

The `csrf-token` value MUST equal the `JSESSIONID` cookie verbatim, **including the `ajax:` prefix and any surrounding quotes** — see § [Q-CSRF-EXACT](#q-csrf-exact).

POST endpoints additionally need:

```
content-type: application/json
```

### Auth modes the toolkit supports

| Mode | How auth is supplied | When to use |
|------|---------------------|-------------|
| Browser (default) | Cookies travel automatically with `credentials: 'include'`; `JSESSIONID` read from `document.cookie` | Interactive Claude sessions via Chrome MCP |
| Headless | `~/.config/lnx/credentials.json` or `LINKEDIN_LI_AT` / `LINKEDIN_JSESSIONID` env vars | Cron, CI, scripts |

---

## 2. GET /voyager/api/me — identity discovery

Discover your own profile ID (needed to build the mailbox URN for messaging endpoints).

### Request

```
GET /voyager/api/me
```

No parameters.

### Response (200)

```jsonc
{
  "data": { /* normalized refs */ },
  "included": [
    {
      "$type": "com.linkedin.voyager.identity.shared.MiniProfile",
      "publicIdentifier": "vicnaum",
      "entityUrn": "urn:li:fs_miniProfile:ACoAA<id>",
      "firstName": "Victor",
      "lastName": "Naumik",
      // ...
    }
  ]
}
```

### How to use

Find the `MiniProfile` in `included[]`. The last URN segment of `entityUrn` is your `profileId`. Build mailbox URN:

```
urn:li:fsd_profile:ACoAA<id>
```

This URN is required for every messaging GraphQL call (see § 5–9).

---

## 3. GET /voyager/api/relationships/invitationViews — received invitations

Pending connection requests sent to you.

### Request

```
GET /voyager/api/relationships/invitationViews
    ?count=100
    &invitationType=CONNECTION
    &q=receivedInvitation
    &start=0
```

### Response (200)

Elements live under `data.elements` — see § [Q-DATA-ELEMENTS-NESTED](#q-data-elements-nested).

```jsonc
{
  "data": {
    "elements": [
      {
        "invitation": {
          "fromMember": {
            "firstName": { "text": "...", "attributes": [] },
            "lastName": { "text": "...", "attributes": [] },
            "occupation": { "text": "...", "attributes": [] },
            "message": "Hi Victor, ...",
            "publicIdentifier": "...",
            "entityUrn": "urn:li:fs_miniProfile:..."
          },
          "sentTime": 1745001234000,
          "message": "Hi Victor, ..."
        },
        "insights": [
          {
            "sharedInsight": {
              "com.linkedin.voyager.relationships.shared.SharedConnectionsInsight": {
                "numSharedConnections": 12
              }
            }
          }
        ]
      }
    ],
    "paging": { "total": 47, "start": 0, "count": 100 }
  }
}
```

### Pagination

Offset-based: `start` + `count`. `data.paging.total` is reliable.

### Field unwrapping

Names, occupations, and messages may be wrapped as AttributedText `{text, attributes}` — see § [Q-ATTRIBUTED-TEXT](#q-attributed-text).

---

## 4. GET /voyager/api/relationships/dash/connections — 1st-degree connections

Your 1st-degree connections, sorted by recently-added first.

### Request

```
GET /voyager/api/relationships/dash/connections
    ?count=40
    &decorationId=com.linkedin.voyager.dash.deco.web.mynetwork.ConnectionListWithProfile-16
    &q=search
    &start=0
    &sortType=RECENTLY_ADDED
```

### Response (200)

Normalized JSON: `data.*elements` is a list of URN refs; the actual records live in `included[]` — see § [Q-NORMALIZED-RESOLVE](#q-normalized-resolve).

```jsonc
{
  "data": {
    "*elements": [
      "urn:li:fsd_connection:(ACoAA<id>,ACoAB...)",
      "urn:li:fsd_connection:(ACoAA<id>,ACoAC...)"
    ],
    "paging": { "total": 1842, "start": 0, "count": 40 }
  },
  "included": [
    {
      "$type": "com.linkedin.voyager.dash.relationships.Connection",
      "entityUrn": "urn:li:fsd_connection:(...)",
      "createdAt": 1745001234000,
      "*connectedMemberResolutionResult": "urn:li:fsd_profile:ACoAB..."
    },
    {
      "$type": "com.linkedin.voyager.dash.identity.profile.Profile",
      "entityUrn": "urn:li:fsd_profile:ACoAB...",
      "firstName": "Alice",
      "lastName": "Doe",
      "headline": { "text": "Senior Engineer at Foo", "attributes": [] },
      "publicIdentifier": "alice-doe-12345"
    }
  ]
}
```

### Pagination

Offset-based: `start` + `count`. For incremental refresh, paginate until `Connection.createdAt <= cutoff_ms`, then stop.

### Field unwrapping

`Profile.headline` is often AttributedText — see § [Q-ATTRIBUTED-TEXT](#q-attributed-text).

---

## 5. GET messengerConversations — list inbox

Paginate through your inbox by category. Each conversation includes inline messages (latest 5–10), so the list endpoint alone is often enough for a snapshot.

### Request

```
GET /voyager/api/voyagerMessagingGraphQL/graphql
    ?queryId=messengerConversations.9501074288a12f3ae9e3c7ea243bccbf
    &variables=(
        query:(predicateUnions:List((conversationCategoryPredicate:(category:INBOX)))),
        count:20,
        mailboxUrn:<URN>,
        nextCursor:<cursor>
      )
```

The `variables=()` grammar is fragile — see § [Q-VARIABLES-ENCODING](#q-variables-encoding).

### Categories

`INBOX`, `PRIMARY_INBOX`, `SECONDARY_INBOX`, `STARRED`, `ARCHIVE`, `SPAM`, `INMAIL`, `MESSAGE_REQUEST_PENDING`. Each conversation's `categories[]` shows its active set.

There is **no `category:UNREAD`** — see § [Q-NO-UNREAD-CATEGORY](#q-no-unread-category).

### Response (200)

Three quirks at once: § [Q-DATA-DOUBLE-WRAP](#q-data-double-wrap) (extra `data` layer), § [Q-FLUCTUATING-ROOT-KEY](#q-fluctuating-root-key) (one of three root keys), § [Q-CONVERSATIONS-NORMALIZED](#q-conversations-normalized) (records resolve via `included[]`).

```jsonc
{
  "data": {
    "data": {                                    // ← § Q-DATA-DOUBLE-WRAP
      "messengerConversationsByCategoryQuery": { // OR ...ByCategory OR ...BySyncToken
        "*elements": [                           // ← § Q-CONVERSATIONS-NORMALIZED
          "urn:li:fsd_messenger_conversation:..."
        ],
        "metadata": { "nextCursor": "..." }
      }
    }
  },
  "included": [
    {
      "$type": "com.linkedin.messenger.Conversation",
      "entityUrn": "urn:li:fsd_messenger_conversation:...",
      "categories": ["INBOX", "PRIMARY_INBOX"],
      "read": false,
      "unreadCount": 3,
      "lastActivityAt": 1745099000000
    },
    {
      "$type": "com.linkedin.messenger.Message",
      "entityUrn": "urn:li:msg_message:(...)",
      "body": { "text": "Hi Victor...", "attributes": [] },
      "deliveredAt": 1745099000000
    },
    {
      "$type": "com.linkedin.messenger.MessagingParticipant",
      "...": "..."
    }
  ]
}
```

### Pagination

**Use `nextCursor` only.** `lastUpdatedBefore` is silently ignored — see § [Q-PAGINATION-TRAP](#q-pagination-trap).

---

## 6. GET messengerMailboxCounts — unread counts

Quick health check. Returns one `MailboxCount` per category with `unreadConversationCount`.

### Request

```
GET /voyager/api/voyagerMessagingGraphQL/graphql
    ?queryId=messengerMailboxCounts.fc528a5a81a76dff212a4a3d2d48e84b
    &variables=(mailboxUrn:<URN>)
```

### Response (200)

Two quirks: § [Q-DATA-DOUBLE-WRAP](#q-data-double-wrap) (extra `data` layer), § [Q-MAILBOX-COUNTS-RENAMED](#q-mailbox-counts-renamed) (root key + CollectionResponse wrapper).

```jsonc
{
  "data": {
    "data": {                                       // ← § Q-DATA-DOUBLE-WRAP
      "messengerMailboxCountsByMailbox": {          // ← § Q-MAILBOX-COUNTS-RENAMED
        "$type": "com.linkedin.restli.common.CollectionResponse",
        "elements": [
          { "$type": "com.linkedin.messenger.MailboxCount", "category": "INBOX",   "unreadConversationCount": 187 },
          { "$type": "com.linkedin.messenger.MailboxCount", "category": "ARCHIVE", "unreadConversationCount": 8 },
          { "$type": "com.linkedin.messenger.MailboxCount", "category": "SPAM",    "unreadConversationCount": 0 }
        ]
      }
    }
  }
}
```

Counts conversations, **not messages** — and the UI badge sometimes diverges. Use as a coarse signal only.

---

## 7. GET messengerMessages — full thread

Fetch the full message history for one conversation (within the sync window — usually 1–10 most-recent messages; older history requires the inline `messages` from the list endpoint or a paginated message-set fetch).

### Request

```
GET /voyager/api/voyagerMessagingGraphQL/graphql
    ?queryId=messengerMessages.5846eeb71c981f11e0134cb6626cc314
    &variables=(conversationUrn:<URN>)
```

The `<URN>` value MUST be hand-encoded — see § [Q-VARIABLES-ENCODING](#q-variables-encoding).

### Response (200)

Two quirks: § [Q-DATA-DOUBLE-WRAP](#q-data-double-wrap) (extra `data` layer), § [Q-CONVERSATIONS-NORMALIZED](#q-conversations-normalized) (records resolve via `included[]`).

```jsonc
{
  "data": {
    "data": {                                       // ← § Q-DATA-DOUBLE-WRAP
      "messengerMessagesBySyncToken": {
        "*elements": ["urn:li:msg_message:(...)"],  // ← URN refs
        "metadata": { "nextCursor": null }
      }
    }
  },
  "included": [
    {
      "$type": "com.linkedin.messenger.Message",
      "entityUrn": "urn:li:msg_message:(...)",
      "body": { "text": "Hi Victor...", "attributes": [] },
      "deliveredAt": 1745099000000,
      "subject": null
    }
  ]
}
```

---

## 8. POST messengerConversations:addCategory — star/archive

Add or remove a category (e.g. `STARRED`, `ARCHIVE`) on one or more conversations. Idempotent.

### Request

```
POST /voyager/api/voyagerMessagingDashMessengerConversations?action=addCategory
POST /voyager/api/voyagerMessagingDashMessengerConversations?action=removeCategory

content-type: application/json

{
  "conversationUrns": ["urn:li:msg_conversation:(...)"],
  "category": "STARRED"
}
```

### Response

`204 No Content` on success.

### Notes

* Bulk: pass multiple URNs in `conversationUrns`.
* First call after a long idle session may return 503 even though the change took effect — see § [Q-503-WARMUP](#q-503-warmup).

---

## 9. POST messengerMessages:createMessage — send

Send a plain-text message to an existing conversation.

### Request

```
POST /voyager/api/voyagerMessagingDashMessengerMessages?action=createMessage

content-type: application/json

{
  "message": {
    "body": { "attributes": [], "text": "<plain text>" },
    "renderContentUnions": [],
    "conversationUrn": "<existing convo URN>",
    "originToken": "<UUID v4>"
  },
  "mailboxUrn": "<your mailbox URN>",
  "trackingId": "<random opaque token>",
  "dedupeByClientGeneratedToken": false
}
```

### Field semantics

| Field | Notes |
|-------|-------|
| `originToken` | Any UUID v4. Dedupes against accidental double-send on the server. |
| `trackingId` | Random bytes. Web UI uses 11 raw bytes; any opaque token works. |
| `mailboxUrn` | Your mailbox URN (see § 2). |
| `conversationUrn` | Target conversation. Must exist (this endpoint cannot start new conversations). |

### Response (201)

Returns the created `Message` record.

### Optional sibling calls (not required)

The web UI also fires:
* `voyagerMessagingDashMessengerConversations?action=typing` — typing indicator
* `voyagerMessagingDashMessengerMessageDeliveryAcknowledgements?action=sendDeliveryAcknowledgement`

Neither is required for the message to land.

---

## 10. GET /voyager/api/identity/dash/profiles — profile by public ID

Fetch a member's public profile (headline, current company/title, location, full experience).

### Request

```
GET /voyager/api/identity/dash/profiles
    ?q=memberIdentity
    &memberIdentity=<public_identifier_or_bare_profile_id>
    &decorationId=com.linkedin.voyager.dash.deco.identity.profile.FullProfileWithEntities-101
```

### `memberIdentity` accepts

* The visible public id: `alice-doe-12345`, `vicnaum`
* The bare profile id: `ACoAA<id>` — **only the part after `urn:li:fsd_profile:`**

It does **NOT** accept the full `urn:li:fsd_profile:<id>` URN; strip the prefix yourself.

### URL encoding

Plain REST — no `variables=()` grammar. `urllib.parse.quote(id, safe='')` (Python) or `encodeURIComponent(id)` (JS) is sufficient.

### Response (200)

Normalized: `data.*elements[0]` is the URN of the requested Profile, `included[]` carries the full graph.

```jsonc
{
  "data": {
    "$type": "com.linkedin.restli.common.CollectionResponse",
    "*elements": ["urn:li:fsd_profile:ACoAA<id>"]
  },
  "included": [
    {
      "$type": "com.linkedin.voyager.dash.identity.profile.Profile",
      "entityUrn": "urn:li:fsd_profile:ACoAA<id>",
      "publicIdentifier": "alice-doe-12345",
      "firstName": "Noah",
      "lastName": "Farrar",
      "headline": { "text": "...", "attributes": [] },
      "summary": { "text": "...", "attributes": [] },
      "locationName": null,
      "geoLocation": { "geoUrn": "urn:li:fsd_geo:101165590" },
      "*profilePositionGroups": "urn:li:fsd_collectionResponse:(...)",
      "*profileEducations": "urn:li:fsd_collectionResponse:(...)"
    },
    { "$type": "...PositionGroup", "companyName": "Foo", "*company": "urn:li:fsd_company:..." },
    { "$type": "...Position", "title": "Senior Engineer", "dateRange": {"start":{"year":2021,"month":2}} },
    { "$type": "...Company", "entityUrn": "urn:li:fsd_company:...", "name": "Foo Corp", "url": "https://foo.com" },
    { "$type": "...Geo", "entityUrn": "urn:li:fsd_geo:101165590", "defaultLocalizedName": "United Kingdom" },
    { "$type": "...CollectionResponse", "*elements": ["urn:li:fsd_..."] }
  ]
}
```

### Walking the position graph

To get **only** the requested profile's experience, walk URNs — do NOT globally filter `included[]` by `$type == Position` (it mixes in stale rows from other profiles cited in this response). See § [Q-POSITION-GRAPH-WALK](#q-position-graph-walk).

```
profile.*profilePositionGroups
  -> CollectionResponse.*elements
    -> PositionGroup.*profilePositionInPositionGroup
       -> CollectionResponse.*elements
          -> Position
```

### Resolving the target profile

Multiple `Profile` records can appear in `included[]`. Always look up the URN in `data.*elements[0]` rather than `find($type == Profile)` — see § [Q-MULTIPLE-PROFILES](#q-multiple-profiles).

### Location

`locationName` is typically `null` on modern profiles. Read:

```
profile.geoLocation.geoUrn  ->  Geo.defaultLocalizedName
```

### Date ranges

```
{ year:2021, month:2 }     -> "2021-02"
absent (current role)      -> "present"
{ year:2017 }              -> "2017"  (year-only)
```

Sort positions descending by `start.year*12 + start.month` to put current role first.

### AttributedText unwrap

`firstName`, `lastName`, `headline`, `summary`, `title`, `companyName`, `description` may be plain strings or AttributedText. Skip `multiLocale*` keys to avoid duplicates. See § [Q-ATTRIBUTED-TEXT](#q-attributed-text).

### Recommended pacing

Empirically clean at **0.6 s** between fetches. Bump to ~1 s for batches > 50; drop to 0.4 s for short bursts. On HTTP 429, stop immediately and back off several minutes.

---

## 11. Gotchas & quirks (named)

Each quirk has a stable name (e.g. `Q-PAGINATION-TRAP`) so code comments can reference it. If LinkedIn ever fixes one, search the codebase for the name.

### Q-CSRF-EXACT

**Symptom:** `403 Forbidden` on every request.
**Cause:** `csrf-token` header doesn't match `JSESSIONID` cookie value verbatim.
**Fix:** Copy the `JSESSIONID` value byte-for-byte (including `ajax:` prefix and any quotes) into the `csrf-token` header.

### Q-HTTPONLY-LI-AT

**Symptom:** Page-context JS cannot read `li_at` from `document.cookie`.
**Cause:** `li_at` is HttpOnly — that's a browser security boundary, not a quirk we can work around.
**Fix:** Use `credentials: 'include'` on `fetch()` from a logged-in tab — the browser attaches `li_at` automatically. For headless mode, the user must paste `li_at` from DevTools once.

### Q-PAGINATION-TRAP

**Symptom:** Conversations endpoint returns the same page 1 forever.
**Cause:** The `lastUpdatedBefore=<ms>` parameter is silently ignored.
**Fix:** Use `<root>.metadata.nextCursor` (where `<root>` is at `j.data.data.<rootKey>` per § Q-DATA-DOUBLE-WRAP) and pass it back as `nextCursor:` inside `variables`.

### Q-FLUCTUATING-ROOT-KEY

**Symptom:** `inner.messengerConversationsByCategoryQuery` is `undefined`, but conversations clearly exist.
**Cause:** The response root key alternates between `messengerConversationsByCategoryQuery`, `messengerConversationsByCategory`, and `messengerConversationsBySyncToken`.
**Fix:** Probe all three (after the double-wrap unwrap from § Q-DATA-DOUBLE-WRAP). Pseudo-code:

```python
outer = response.get("data") or {}
inner = outer.get("data") if isinstance(outer.get("data"), dict) else outer
root = (inner.get("messengerConversationsByCategoryQuery")
        or inner.get("messengerConversationsByCategory")
        or inner.get("messengerConversationsBySyncToken")
        or {})
```

### Q-NO-UNREAD-CATEGORY

**Symptom:** `category:UNREAD` returns nothing.
**Cause:** `UNREAD` is not a valid category.
**Fix:** Filter client-side on `read === false || unreadCount > 0` while paginating `INBOX`.

### Q-DATA-ELEMENTS-NESTED

**Symptom:** `response.elements` is undefined on invitations endpoint.
**Cause:** Since 2026, elements moved from top-level `elements` to `data.elements`.
**Fix:** Read `data.elements` (with fallback to top-level `elements` for older mirror responses).

### Q-NORMALIZED-RESOLVE

**Symptom:** `data.*elements` contains URN strings, not records.
**Cause:** The endpoint returns LinkedIn's "normalized" JSON shape: refs in `data`, records in `included[]`.
**Fix:** Build `{record.entityUrn: record}` map from `included[]` and resolve each URN ref against it.

### Q-VARIABLES-ENCODING

**Symptom:** `400 Bad Request` on messaging GraphQL.
**Cause:** Inside a `variables=(...)` value, the characters `:` `(` `)` `,` `=` MUST be percent-encoded (`%3A` `%28` `%29` `%2C` `%3D`). `encodeURIComponent()` in JS leaves `(` and `)` alone (per RFC 3986 unreserved) and produces the 400. The OUTER `()` of `(conversationUrn:...)` must stay raw.
**Fix:**
* Python: `urllib.parse.quote(urn, safe='')` — encodes parens correctly.
* JS: `encodeURIComponent(urn).replace(/\(/g,'%28').replace(/\)/g,'%29')`.

### Q-ATTRIBUTED-TEXT

**Symptom:** Names show as `{text:"Alice"}` or `{text:"Alice", attributes:[]}` instead of strings.
**Cause:** LinkedIn wraps text fields in AttributedText: `{ "_type": "com.linkedin.pemberly.text.AttributedText", "attributes": [], "text": "Alice" }`.
**Fix:** Recursively unwrap. If a dict has `text` (str) and `attributes`, replace it with the `text` value. Skip `multiLocale*` keys (e.g. `multiLocaleHeadline`) — they cause duplicates.

### Q-503-WARMUP

**Symptom:** First write call (star/send) after a long idle session returns 503.
**Cause:** LinkedIn warm-up; the action usually succeeded server-side.
**Fix:** Verify state (re-fetch the conversation) and continue. Retries usually succeed within seconds.

### Q-SDK-BUSINESS-LOGIC

**Symptom:** GraphQL error `SDK_BUSINESS_LOGIC` on `STARRED` category fetches.
**Cause:** Transient.
**Fix:** Retry. Or include `lastUpdatedBefore:Date.now()` in variables (paradoxically, on STARRED queries this is sometimes accepted, even though it's a no-op for INBOX — see § Q-PAGINATION-TRAP).

### Q-PROFILE-403-PER-PROFILE

**Symptom:** `GET /voyager/api/identity/dash/profiles?memberIdentity=<id>` returns 403.
**Cause:** That specific profile is restricted/private, NOT a session-wide auth problem.
**Fix:** Skip the profile and continue. Treat 5+ consecutive 403s as a real session issue and halt.

### Q-POSITION-GRAPH-WALK

**Symptom:** Returned profile's experience contains positions from other people.
**Cause:** A `FullProfileWithEntities-101` response can include `Position` records belonging to other Profiles cited in the response (e.g. when fetching profile A, the API may also return Profile records for B and C if they're referenced in shared positions / endorsements).
**Fix:** Walk `Profile.*profilePositionGroups -> CollectionResponse.*elements -> PositionGroup.*profilePositionInPositionGroup -> CollectionResponse.*elements -> Position`. Never globally filter `included[]` by `$type`.

### Q-MULTIPLE-PROFILES

**Symptom:** When fetching one profile, `included[]` contains 2-3 `Profile` records.
**Cause:** The endpoint may include Profiles cited in PositionGroups of the requested profile.
**Fix:** Always resolve via `data.*elements[0]` URN. Never `included.find($type == Profile)`.

### Q-MEMBERIDENTITY-NO-FULL-URN

**Symptom:** 400 Bad Request when passing `urn:li:fsd_profile:ACoAA<id>` as `memberIdentity`.
**Cause:** The endpoint accepts only the bare profile ID or the public identifier, not the full URN.
**Fix:** Strip the `urn:li:fsd_profile:` prefix before substituting.

### Q-RATE-LIMIT-429

**Symptom:** `429 Too Many Requests`.
**Cause:** Burst rate exceeded server's per-session threshold.
**Fix:** **Stop immediately.** Don't retry. Wait 5+ minutes. See § 13 for empirical safe rates.

### Q-DATA-DOUBLE-WRAP

**Symptom:** `j.data.messengerConversationsByCategoryQuery` is undefined; `Object.keys(j.data)` returns `['data']`.
**Cause:** As of 2026-04, all GraphQL responses (`voyagerMessagingGraphQL/graphql`) carry an extra `data` wrapper. The actual root key lives at `j.data.data.<rootKey>`, not `j.data.<rootKey>`.
**Fix:** Try the inner layer first, then fall back to the outer for backward-compat.

```python
outer = response.get("data") or {}
inner = outer.get("data") if isinstance(outer.get("data"), dict) else outer
root = inner.get(root_key)
```

```js
const inner = (j.data && typeof j.data.data === 'object') ? j.data.data : j.data;
const root = inner?.messengerConversationsByCategoryQuery;
```

This is symmetric across `messengerConversations*`, `messengerMessages*`, and `messengerMailboxCounts*` endpoints.

### Q-CONVERSATIONS-NORMALIZED

**Symptom:** Conversations endpoint returns 200 but `root.elements` is missing or empty even though `Conversation` records appear in `included[]`.
**Cause:** As of 2026-04, the conversations list endpoint moved to LinkedIn's normalized JSON shape (same pattern as connections / invitations). The root now has `*elements` (URN refs); the `Conversation` records themselves live in `included[]` and must be resolved by `entityUrn`.
**Fix:** Resolve via `included[]`:

```python
index = {x.get("entityUrn"): x for x in (included or []) if x.get("entityUrn")}
CONVO_TYPE = "com.linkedin.messenger.Conversation"
elements = [index[u] for u in root.get("*elements") or []
            if index.get(u, {}).get("$type") == CONVO_TYPE]
```

The same applies to `messengerMessages*` (records typed `com.linkedin.messenger.Message`).

### Q-MAILBOX-COUNTS-RENAMED

**Symptom:** `data.messengerMailboxCounts` is undefined; previously-working count probes return nothing.
**Cause:** As of 2026-04, the mailbox-counts response root key is `messengerMailboxCountsByMailbox` (not `messengerMailboxCounts`). The shape is also wrapped in `CollectionResponse.elements` instead of being a bare array.
**Fix:** Probe both root keys and dive into `.elements`:

```python
root = inner.get("messengerMailboxCountsByMailbox") or inner.get("messengerMailboxCounts") or {}
counts = {e["category"]: e["unreadConversationCount"] for e in root.get("elements") or []}
```

---

## 12. Cookbook (copy-paste snippets)

Each snippet uses the toolkit's Python client (`from lnx.api import LinkedInClient`) for the headless path, or assumes execution inside a logged-in LinkedIn tab for the browser path. Browser snippets are paste-into-`javascript_tool` ready.

### Discover your mailbox URN (browser)

```js
const csrf = document.cookie.match(/JSESSIONID="?([^";]+)"?/)[1];
const r = await fetch('/voyager/api/me', {
  credentials: 'include',
  headers: { 'csrf-token': csrf, 'accept': 'application/vnd.linkedin.normalized+json+2.1' }
});
const j = await r.json();
const mp = (j.included || []).find(x => x.$type?.includes('MiniProfile'));
const profileId = mp.entityUrn.split(':').pop();
const mailboxUrn = `urn:li:fsd_profile:${profileId}`;
console.log(mailboxUrn);
```

### Fetch the first page of conversations (browser)

Handles § Q-DATA-DOUBLE-WRAP (extra `data` layer) and § Q-CONVERSATIONS-NORMALIZED
(records resolve via `included[]`):

```js
const csrf = document.cookie.match(/JSESSIONID="?([^";]+)"?/)[1];
const variables = `(query:(predicateUnions:List((conversationCategoryPredicate:(category:INBOX)))),count:20,mailboxUrn:${encodeURIComponent(mailboxUrn).replace(/\(/g,'%28').replace(/\)/g,'%29')})`;
const r = await fetch(
  `/voyager/api/voyagerMessagingGraphQL/graphql?queryId=messengerConversations.9501074288a12f3ae9e3c7ea243bccbf&variables=${variables}`,
  { credentials: 'include', headers: { 'csrf-token': csrf, 'accept': 'application/vnd.linkedin.normalized+json+2.1' } }
);
const j = await r.json();

// § Q-DATA-DOUBLE-WRAP — try inner first, fall back to outer
const inner = (j.data && typeof j.data.data === 'object') ? j.data.data : j.data;

// § Q-FLUCTUATING-ROOT-KEY
const root = inner.messengerConversationsByCategoryQuery
          || inner.messengerConversationsByCategory
          || inner.messengerConversationsBySyncToken;

// § Q-CONVERSATIONS-NORMALIZED — resolve URN refs via included[]
const index = Object.fromEntries((j.included || []).filter(x => x.entityUrn).map(x => [x.entityUrn, x]));
const CONVO_TYPE = 'com.linkedin.messenger.Conversation';
const conversations = (root['*elements'] || root.elements || [])
  .map(ref => typeof ref === 'string' ? index[ref] : ref)
  .filter(c => c && (!c.$type || c.$type === CONVO_TYPE));

console.log(conversations.length, 'conversations,', 'next:', root.metadata?.nextCursor);
```

### Star a conversation (browser)

```js
const csrf = document.cookie.match(/JSESSIONID="?([^";]+)"?/)[1];
await fetch('/voyager/api/voyagerMessagingDashMessengerConversations?action=addCategory', {
  method: 'POST',
  credentials: 'include',
  headers: {
    'csrf-token': csrf,
    'content-type': 'application/json',
    'accept': 'application/vnd.linkedin.normalized+json+2.1'
  },
  body: JSON.stringify({
    conversationUrns: ['urn:li:msg_conversation:(...)'],
    category: 'STARRED'
  })
}).then(r => r.status); // expect 204
```

### Send a message (browser)

```js
const csrf = document.cookie.match(/JSESSIONID="?([^";]+)"?/)[1];
const r = await fetch('/voyager/api/voyagerMessagingDashMessengerMessages?action=createMessage', {
  method: 'POST',
  credentials: 'include',
  headers: { 'csrf-token': csrf, 'content-type': 'application/json' },
  body: JSON.stringify({
    message: {
      body: { attributes: [], text: 'Thanks, will check it out!' },
      renderContentUnions: [],
      conversationUrn: 'urn:li:msg_conversation:(...)',
      originToken: crypto.randomUUID()
    },
    mailboxUrn: 'urn:li:fsd_profile:ACoAA<id>',
    trackingId: Math.random().toString(36).slice(2),
    dedupeByClientGeneratedToken: false
  })
});
console.log(r.status); // expect 201
```

### Walk all incremental conversations until cutoff (Python)

```python
from lnx.api import LinkedInClient
client = LinkedInClient.from_env()
cutoff_ms = 1745000000000
seen = []
for convo in client.iter_conversations(category="INBOX"):
    if convo["lastActivityAt"] <= cutoff_ms:
        break
    seen.append(convo)
print(f"{len(seen)} new conversations")
```

### Cache many profiles with resume (browser)

The Python client only fetches one profile at a time (see `LinkedInClient.fetch_profile`).
For long-running batch caches with state flushes and rate-limit halt, use the
browser snippet — it's the canonical path:

```bash
# Print the JS to stdout, then paste into Chrome MCP javascript_tool
# (against a logged-in linkedin.com tab):
lnx browser cache_profiles
```

The snippet (`lnx/browser/cache_profiles.js`) accepts a list of public IDs,
respects an existing slim cache, paces at 0.6–1.0 s per fetch with jitter,
flushes state every 50 profiles, and halts on 429 or 5+ consecutive 403s.
Call signature inside the tab:

```js
await cacheProfiles({
  ids: ["alice-doe-12345", "bob-smith-67890"],
  slimCache: window.existingCache || {},   // optional
  options: { delayMs: 800, flushEvery: 50 },
});
```

For one-off Python fetches:

```python
from lnx.api import LinkedInClient
client = LinkedInClient.from_env()
prof = client.fetch_profile("alice-doe-12345")  # 0.6 s sleep built in
```

---

## 13. Rate limiting (empirical)

Observed safe rates with no 429s and no bans:

| Operation | Delay between calls | Sustained without issue |
|-----------|--------------------|-----|
| Paginated GETs (conversations, connections) | 0.4–0.5 s | 1500+ in one session |
| Per-thread message fetches | 0.2–0.3 s | 80+ in one session |
| Profile fetches (single batch) | 0.6 s | 50 |
| Profile fetches (long batch) | 1.0 s + 0–1.5 s jitter | 1700+ |
| POST writes (star, send) | 0.5 s | 50+ |

On 429, **stop immediately** — don't retry. See § Q-RATE-LIMIT-429.

---

## 14. Browser-session integration

When run from inside a logged-in LinkedIn tab via Chrome MCP `javascript_tool`:

* `csrf-token` = `document.cookie.match(/JSESSIONID="?([^";]+)"?/)[1]`
* `li_at` is HttpOnly, but `credentials: 'include'` on `fetch()` attaches it automatically
* No `li_at` extraction needed; cookies refresh themselves; no rotation maintenance

This is the cleanest path for any interactive workflow. Reach for the curl-with-hardcoded-cookies path only for headless / CI scenarios where there's no browser session.

The toolkit's browser helpers live at `lnx/browser/fetch_profile.js` and `lnx/browser/cache_profiles.js`. Each is self-contained — paste into the tab, wait for the result.

### Reference implementations

| Path | What | Where |
|------|------|-------|
| Python | `LinkedInClient` class | `lnx/api/client.py` |
| Browser (single fetch) | `fetchLinkedInProfile(publicIdOrUrn, {delayMs})` | `lnx/browser/fetch_profile.js` |
| Browser (long batch) | `cacheProfiles({ids, slimCache, options})` | `lnx/browser/cache_profiles.js` |

All return the same normalized profile dict:

```jsonc
{
  "publicId": "alice-doe-12345",
  "firstName": "Noah",
  "lastName": "Farrar",
  "headline": "Senior Engineer at Foo",
  "location": "United Kingdom",
  "currentCompany": "Foo Corp",
  "currentTitle": "Senior Engineer",
  "summary": "...",
  "experience": [
    {
      "company": "Foo Corp",
      "title": "Senior Engineer",
      "from": "2021-02",
      "to": "present",
      "location": "Remote",
      "description": "..."
    }
  ]
}
```
