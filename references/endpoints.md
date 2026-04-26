# LinkedIn Voyager API — Endpoint Reference

Verified live on 2026-04-25. Required cookies: `li_at` + `JSESSIONID`. CSRF token equals `JSESSIONID` verbatim (including `ajax:` prefix). Required headers on every request: `csrf-token`, `x-restli-protocol-version: 2.0.0`, `accept: application/vnd.linkedin.normalized+json+2.1`.

---

## 1. Identity / Profile

### My profile (mailbox URN discovery)
```
GET /voyager/api/me
```
`included[]` contains a `MiniProfile`; last URN segment = your `profileId`. Build mailbox URN: `urn:li:fsd_profile:<profileId>`.

---

## 2. Invitations (received)

```
GET /voyager/api/relationships/invitationViews
    ?count=100&invitationType=CONNECTION&q=receivedInvitation&start=0
```
**QUIRK (2026):** elements live under `data.elements` (was top-level `elements`). Pagination via `start`/`count`. `data.paging.total` is reliable.

Element shape: `invitation.fromMember.{firstName, lastName, occupation, message}`; mutual-connection count under `insights[].sharedInsight.com.linkedin.voyager.relationships.shared.SharedConnectionsInsight.numSharedConnections`.

---

## 3. Network connections (1st-degree)

```
GET /voyager/api/relationships/dash/connections
    ?count=40
    &decorationId=com.linkedin.voyager.dash.deco.web.mynetwork.ConnectionListWithProfile-16
    &q=search&start=0&sortType=RECENTLY_ADDED
```
**QUIRK:** normalized JSON. `data.*elements` is a list of Connection-URN refs; the actual records live in `included[]` (mixed `Connection` + `Profile` types). Resolve by `entityUrn`.

Connection → `createdAt`, `*connectedMemberResolutionResult` (URN ref to Profile).
Profile → `firstName`, `lastName`, `headline` (often AttributedText `{text,attributes}` — unwrap), `publicIdentifier`, `entityUrn`.

For incremental: paginate until `createdAt <= cutoff_ms`.

---

## 4. Conversations — list

```
GET /voyager/api/voyagerMessagingGraphQL/graphql
    ?queryId=messengerConversations.9501074288a12f3ae9e3c7ea243bccbf
    &variables=(query:(predicateUnions:List((conversationCategoryPredicate:(category:INBOX)))),
                count:20,
                mailboxUrn:<URN>,
                nextCursor:<cursor>)
```

**Categories observed:** `INBOX`, `PRIMARY_INBOX`, `SECONDARY_INBOX`, `STARRED`, `ARCHIVE`, `SPAM`, `INMAIL`, `MESSAGE_REQUEST_PENDING`. (`UNREAD` is not a category — see below.) Each conversation's `categories[]` shows its active set.

**PAGINATION TRAP:** the `lastUpdatedBefore=<ms>` parameter is silently ignored on plain INBOX queries — the API returns page 1 forever. Use the cursor in `data.<rootKey>.metadata.nextCursor`, passed back as `nextCursor:` inside `variables`.

**FLUCTUATING ROOT KEY:** response data may sit under `messengerConversationsByCategoryQuery`, `messengerConversationsByCategory`, or `messengerConversationsBySyncToken`. Always probe all three.

**Unread:** there's no `category:UNREAD`. Filter client-side on `read === false || unreadCount > 0` while paginating INBOX.

**Inline messages:** each conversation includes a `messages.elements` array with the latest ~5–10 messages, so the list endpoint alone is often enough for a snapshot.

### Mailbox category counts
```
GET /voyager/api/voyagerMessagingGraphQL/graphql
    ?queryId=messengerMailboxCounts.fc528a5a81a76dff212a4a3d2d48e84b
    &variables=(mailboxUrn:<URN>)
```
Returns `MailboxCount[]` per category with `unreadConversationCount`. (Counts conversations, not messages — and the UI badge sometimes diverges.)

---

## 5. Conversation — full thread / messages

```
GET /voyager/api/voyagerMessagingGraphQL/graphql
    ?queryId=messengerMessages.5846eeb71c981f11e0134cb6626cc314
    &variables=(conversationUrn:<URN>)
```
Response under `data.messengerMessagesBySyncToken.elements`. Returns the recent sync-window (typically 1–10 messages). For older history, paginate with the message-set's `metadata.nextCursor` if present, or use the inline `messages` from the list endpoint.

Message shape:
```
{ entityUrn, body: { text, attributes:[] }, deliveredAt (ms epoch),
  sender: { hostIdentityUrn, participantType: { member: {firstName, lastName, headline} } },
  subject? }
```

**URN ENCODING GOTCHA:** the `variables=()` grammar is fragile. Inside the URN value:
* `:` `(` `)` `,` `=` **must** be percent-encoded (`%3A` `%28` `%29` `%2C` `%3D`).
* The OUTER `()` of `(conversationUrn:...)` must stay raw.

In JS, `encodeURIComponent()` leaves `(` and `)` alone (per RFC 3986 unreserved) — that produces a 400. Use a hand encoder, or `encodeURIComponent` with manual replace of `(`→`%28`, `)`→`%29`. In Python, `urllib.parse.quote(urn, safe='')` is correct (it does encode parens).

---

## 6. Star / unstar a conversation

```
POST /voyager/api/voyagerMessagingDashMessengerConversations?action=addCategory
POST /voyager/api/voyagerMessagingDashMessengerConversations?action=removeCategory
Content-Type: application/json

{ "conversationUrns": ["urn:li:msg_conversation:(...)"], "category": "STARRED" }
```
`204 No Content` on success. Idempotent. Bulk: pass multiple URNs in the array. Same endpoint also handles `ARCHIVE`.

---

## 7. Send a message

```
POST /voyager/api/voyagerMessagingDashMessengerMessages?action=createMessage
Content-Type: application/json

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
* `originToken`: any UUID, dedupes against accidental double-send.
* `trackingId`: random bytes; web UI uses 11 raw bytes; any opaque token works.
* Returns 201 with the created `Message` on success.
* The UI also fires `voyagerMessagingDashMessengerConversations?action=typing` and `voyagerMessagingDashMessengerMessageDeliveryAcknowledgements?action=sendDeliveryAcknowledgement` — neither is required for the sender to land the message.

---

## 8. AttributedText unwrap

Text fields (`firstName`, `lastName`, `headline`, `title`, message `body`) come wrapped:
```json
{ "_type": "com.linkedin.pemberly.text.AttributedText",
  "attributes": [], "text": "actual string" }
```
Always unwrap recursively — `value.text` if `attributes` key is present, else recurse into dict/list.

---

## 9. Common pitfalls

| Symptom | Cause |
|---------|-------|
| 403 Forbidden | `csrf-token` header missing or != `JSESSIONID` |
| 400 on messages query | URN inside `variables=()` not hand-encoded (`(` `)` left raw by `encodeURIComponent`) |
| 0 elements past INBOX page 1 | Used `lastUpdatedBefore` instead of `nextCursor` |
| `data.elements` empty but expected | Response uses normalized `data.*elements` + `included[]` (invitations, connections) |
| Names show as `{text:...}` | AttributedText not unwrapped |
| `SDK_BUSINESS_LOGIC` GraphQL error on STARRED | Transient; retry, or include `lastUpdatedBefore:Date.now()` in variables |
| Status 503 on first action call | LinkedIn warm-up; the action usually succeeded — verify state and continue |

---

## 10. Rate limiting (empirical)

No bans observed at:
* 0.4–0.5 s between paginated GETs
* 0.2–0.3 s between per-thread fetches
* ~1500 conversation pulls + ~80 thread fetches in a single session — clean.

---

## 11. Practical scrape order (incremental)

Given prior data with cutoff timestamps:
1. **Mailbox counts** — quick health check, bail if no unread.
2. **STARRED** category — small, refetch fully.
3. **INBOX** — paginate via `nextCursor`, stop when `lastActivityAt <= cutoff_convos`.
4. **INBOX** again with filter `read === false || unreadCount > 0` — capture currently-unread.
5. **Per-thread message fetch** for any candidate where inline messages don't provide enough context.
6. **Connections** (`RECENTLY_ADDED`) — paginate until `createdAt <= cutoff_network`.
7. **Invitations** — small, refetch fully (often empty if user keeps queue clean).

---

## 12. Browser-session integration (no manual cookie extraction)

When run from inside a logged-in LinkedIn tab via a fetch interceptor / extension:
* `csrf-token` = `document.cookie.match(/JSESSIONID="?([^";]+)"?/)[1]`
* `li_at` is HttpOnly — but `credentials: 'include'` on `fetch()` attaches it automatically.
* No `li_at` value extraction needed; cookies refresh themselves; no manual rotation.

This is strictly cleaner than the curl-with-hardcoded-cookies path. Reach for the curl path only for headless/CI scenarios.

---

## 13. Profile fetch by public identifier

```
GET /voyager/api/identity/dash/profiles
    ?q=memberIdentity
    &memberIdentity=<public_identifier_or_bare_profile_id>
    &decorationId=com.linkedin.voyager.dash.deco.identity.profile.FullProfileWithEntities-101
```

Returns a normalized response (`data` + `included`) where `data.*elements[0]`
is the URN of the requested `Profile` and `included[]` carries the full graph:
`Profile`, `PositionGroup`, `Position`, `Company`, `Geo`, `Industry`,
`Education`, `School`, `EmploymentType`, plus several `CollectionResponse`
wrappers used as edge containers.

`memberIdentity` accepts either:
* the visible public id (`noah-farrar-8132073a0`, `vicnaum`), or
* the bare profile id (`ACoAAGJGS88B...` — the part AFTER `urn:li:fsd_profile:`).

It does NOT accept the full `urn:li:fsd_profile:<id>` URN. Strip the prefix
yourself.

### Response shape

```
data:
  $type:     com.linkedin.restli.common.CollectionResponse
  *elements: [<urn:li:fsd_profile:...>]   # the requested profile

included:
  Profile:         entityUrn, publicIdentifier, firstName, lastName,
                   headline, summary (AttributedText), locationName (often null),
                   geoLocation.geoUrn,
                   *profilePositionGroups -> CollectionResponse URN,
                   *profileEducations    -> CollectionResponse URN,
                   *profileSkills, *profileCertifications, *profileLanguages,
                   *profileVolunteerExperiences, ...
  PositionGroup:   companyName, *company, dateRange,
                   *profilePositionInPositionGroup -> CollectionResponse URN
  Position:        title, companyName, *company, dateRange,
                   description, locationName, geoLocationName, *geo
  Company:         entityUrn, name, url, logo
  Geo:             entityUrn, defaultLocalizedName,
                   defaultLocalizedNameWithoutCountryName
  CollectionResponse: *elements (URN refs)
```

### Walking the position graph

The included Position records may belong to OTHER Profile records cited inside
this response. To get only the requested profile's experience, walk the URNs:

```
profile.*profilePositionGroups
  -> CollectionResponse.*elements
    -> PositionGroup.*profilePositionInPositionGroup
       -> CollectionResponse.*elements
          -> Position
```

Globally filtering `included[]` by `$type == Position` is WRONG and will mix
in stale rows.

### Resolving the target profile

Multiple `Profile` records can appear in `included[]`. Always look up the URN
in `data.*elements[0]` rather than picking the first profile by type. Example
seen in the wild: requesting `prjb` returned `included` with 3 `Profile`s
(`vicnaum`, `kpgalligan`, `prjb`) — naive `find($type==Profile)` gave the
wrong one.

### Location

`locationName` is typically `null` on modern profiles. The textual location
lives at:

```
profile.geoLocation.geoUrn  ->  Geo.defaultLocalizedName
```

(e.g. `urn:li:fsd_geo:101165590` -> `"United Kingdom"`).

### Date ranges

```
dateRange.start = { year:2021, month:2 }       -> "2021-02"
dateRange.end   = (absent for current role)    -> "present"
dateRange.end   = { year:2026, month:1 }       -> "2026-01"
dateRange.start = { year:2017 }                -> "2017"   (year-only)
```

Sort positions descending by `start.year*12 + start.month` to put the current
role first.

### AttributedText unwrap

`firstName`, `lastName`, `headline`, `summary`, `title`, `companyName`,
`description` may be either plain strings or `{ text, attributes }` objects.
Unwrap recursively (existing `fmt()` helper covers it; skip
`multiLocale*` keys to avoid duplicates).

### URL encoding

Unlike the messaging GraphQL endpoint, this is a plain REST call — no
`variables=()` grammar, no parens to hand-encode. `urllib.parse.quote(id, safe='')`
in Python or `encodeURIComponent(id)` in JS is sufficient.

### Auth headers

Same as every other voyager endpoint. From inside a logged-in tab, the
helper at `linkedin-toolkit/scripts/fetch_profile.js` reads `JSESSIONID`
from `document.cookie` and uses `credentials:'include'` to attach `li_at`.

### Recommended pacing

Empirically clean at **0.6 s** between profile fetches. Bumped to ~1 s if
batching > 50 profiles in a session. Drop to 0.4 s for short bursts. On HTTP
429 stop immediately and back off for several minutes.

### Reference implementations

* Python: `LinkedInClient.fetch_profile(public_id)` in
  `linkedin-toolkit/scripts/linkedin_extract.py`.
* Browser: `fetchLinkedInProfile(publicIdOrUrn, {delayMs})` in
  `linkedin-toolkit/scripts/fetch_profile.js`. Self-contained — paste into
  the tab via `mcp__claude-in-chrome__javascript_tool`.

Both return the same normalized dict:

```
{
  publicId, firstName, lastName, headline, location,
  currentCompany, currentTitle, summary,
  experience: [{ company, title, from, to, location, description }, ...]
}
```
