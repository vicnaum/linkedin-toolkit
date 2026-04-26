---
name: linkedin-toolkit
description: "Triage your LinkedIn inbox and network. End-to-end pipeline: extract invitations, conversations, message threads, network connections, and member profiles via the Voyager API; classify recruiter pitches into structured opportunities (company, role, comp, gut-feel) with sub-agents; verify which roles are still open by checking each company's careers page; rank by money and prestige; produce a curated apply-now shortlist. Also supports starring conversations and sending messages programmatically. Triggers on: 'refresh my LinkedIn data', 'rebuild my opportunities table', 'who's pitching me right now', 'rank LinkedIn offers by salary', 'find which roles are still open', 'analyze LinkedIn connections', 'export my LinkedIn inbox', 'check what companies are hiring me', 'send a LinkedIn message', 'star this conversation'."
---

# LinkedIn Toolkit

End-to-end pipeline for understanding your LinkedIn outreach. Built on top of the Voyager internal API (no public API needed). Designed to run from inside an active Chrome session via Chrome MCP, so cookies are pulled automatically — no manual env-var dance.

## What it does

Five-phase pipeline:

1. **Extract** raw data — invitations, conversations + messages, starred, unread, network connections, member profiles. Caches everything to disk so re-runs are incremental.
2. **Classify** every recruiter pitch into a structured opportunity (company, role, seniority, comp range, internal-vs-external recruiter, gut-feel verdict). Sub-agent per batch.
3. **Enrich** — for each company that pitched, fetch their careers page, find matching open roles, write a 1-2 sentence "what they do" + "what you'd build". Web search + WebFetch + Chrome MCP fallback.
4. **Score & rank** — composite score from comp tier × company prestige × confirmed-open status × recency × your internal contacts. Outputs a single sortable table.
5. **Report** — generates `OPPORTUNITIES_TABLE.md`, `SHORTLIST.md`, `SALARY_TRENDS.md`, `COMPANIES.md`, `CONTACTS.md`.

Also exposes write actions: **star/unstar** conversations and **send messages** to existing threads.

## How auth works

The toolkit assumes you're logged into LinkedIn in a Chrome tab managed by Chrome MCP (`mcp__claude-in-chrome__*`). Cookies are pulled from `document.cookie` (`JSESSIONID`) automatically; the `li_at` cookie is HttpOnly and the browser sends it with `credentials: 'include'` on every fetch. **No manual cookie extraction needed.**

For headless use (e.g., a cron job), the Python client also accepts `--li-at` and `--jsessionid` flags or the `LINKEDIN_LI_AT` / `LINKEDIN_JSESSIONID` env vars.

## Phases in detail

### Phase 1: Extract raw data
Uses `scripts/linkedin_extract.py` (Python+curl) for headless or `scripts/cache_profiles.js` (browser-side, long-running with state flushes) for in-Chrome.

Pulls:
- Pending invitations
- 1st-degree connections (incremental — stop at last-known cutoff)
- Conversations (INBOX, STARRED, unread filter; cursor-based pagination)
- Per-conversation message threads (full sync window)
- Member profiles by `publicIdentifier` (URN-encoded REST endpoint)

Persists to a single `profile_cache.json` keyed by `publicId`, with `fetched_at` timestamps so re-runs skip cached entries within a configurable TTL (default 14 days).

### Phase 2: Classify opportunities
For each inbox conversation with a recruiter, an LLM sub-agent reads the full thread + sender profile and produces the structured opportunity record:

```jsonc
{
  "person": { "type": "internal_recruiter | external_recruiter | freelance_headhunter | ...",
              "employer": "Cantina", "is_internal_hire": false },
  "opportunity": { "company": "Sorella Labs", "company_known_score": 5,
                   "role_title": "Senior Solidity Engineer",
                   "comp_base_min_usd": 250000, "comp_base_max_usd": 250000,
                   "equity_or_tokens": true },
  "score": { "tier": "S", "fit_score_0_10": 9,
             "act_now_score_0_10": 9,
             "gut_feel": "Paradigm-backed MEV team. Cantina is reputable. Reply now." }
}
```

Honest gut-feel by default — roasts spammers, praises real ones.

### Phase 3: Classify useful contacts
Same pattern, applied to your full connections list. Identifies high-value peers/recruiters/founders worth keeping vs. random connection-spam. Surfaces "internal contacts at notable protocols" — pathways for cold outbound to companies that haven't pitched you yet.

### Phase 4: Verify careers pages
For each company that pitched a role (or where you have an internal contact), confirm whether the role is still open:

- `open_listed` — exact senior+ Solidity/protocol role on careers page (with verified URL)
- `open_other` — has SC/protocol roles but seniority/title differs
- `closed` — careers accessible, no relevant role
- `stealth_or_no_site` — no public careers page (recruiter-only)
- `site_blocked` — site requires JS render → falls back to Chrome MCP
- `dead` — defunct / 404 / acquired

Strict rules: every `open_listed` claim MUST have a real URL. No "active" / "live" / "researching" guesses allowed.

### Phase 5: Score, dedupe, report
- Canonical-name normalization (merges "ether.fi"/"Ether.fi", "Mysten Labs"/"Mysten Labs (Sui)", etc.)
- Curated tier list (`config/tier_overrides.json`) for prestige scores when API data is sparse
- Salary parsing (handles `$300k`, `$200-300k`, `up to $500k`, `240 PLN/h`, etc.)
- Composite score: prestige ×2 + comp + status bonus + recency + contacts
- Outputs single master table sorted by money DESC, with status badges

## Critical API quirks (already handled in the toolkit)

| Quirk | Mitigation |
|-------|-----------|
| `csrf-token` header must equal `JSESSIONID` verbatim | Auto-set in all helpers |
| GraphQL `lastUpdatedBefore` silently returns page 1 forever | Always uses `nextCursor` |
| Conversation root key fluctuates (`messengerConversationsByCategoryQuery` / `Category` / `BySyncToken`) | Probes all three |
| Invitations + connections moved to normalized JSON (`data.*elements` + `included[]`) | Resolved by URN lookup |
| AttributedText wrap (`{text, attributes}`) on names/headlines/messages | Recursive unwrap helper |
| URN encoding inside `variables=()` — `(` `)` `,` `=` must be hand-encoded | `urllib.parse.quote(urn, safe='')` (Python) or manual `%28/%29` (JS) |
| Profile fetch via REST: `/voyager/api/identity/dash/profiles?q=memberIdentity&memberIdentity=<publicId>&decorationId=...FullProfileWithEntities-101` | Built into `fetch_profile.js` and Python client |
| 403 on individual profile = restricted/private (NOT session-wide); 5 consecutive 403s = treat as session issue | Implemented in `cache_profiles.js` halt logic |

Full endpoint reference + response schemas: `references/endpoints.md`.

## Key endpoints (write actions)

| Action | Endpoint | Body |
|--------|----------|------|
| Star/unstar | `POST /voyager/api/voyagerMessagingDashMessengerConversations?action=addCategory|removeCategory` | `{conversationUrns:[urn], category:"STARRED"}` |
| Send message | `POST /voyager/api/voyagerMessagingDashMessengerMessages?action=createMessage` | `{message:{body:{text}, conversationUrn, originToken}, mailboxUrn, trackingId}` |

Both verified working — no special headers beyond `csrf-token` + `Content-Type: application/json`.

## Rate-limiting empirics (no bans observed)

- Pagination GETs: 0.4–0.5 s between calls
- Per-thread fetches: 0.2–0.3 s
- Profile fetches via `cache_profiles.js`: 3.0 s + 0–1.5 s jitter (1700+ profiles in a session, no 429s)

## Files

```
linkedin-toolkit/
├── SKILL.md              ← this file
├── README.md             ← overview / quickstart for humans
├── scripts/
│   ├── linkedin_extract.py      ← Python client (REST + GraphQL + write actions)
│   ├── fetch_profile.js         ← browser-side profile fetcher (paste into Chrome MCP)
│   ├── cache_profiles.js        ← long-running profile cacher with state flushes
│   └── test_fetch_profile.py    ← env-driven smoke test
└── references/
    └── endpoints.md       ← full Voyager endpoint reference
```

## Status

Working but actively being refactored. Inline pipeline orchestration (`refresh.py`), config files (`tier_overrides.json`, `agencies.json`, `scoring.json`), prompt templates (`prompts/`), and JSON schemas are next.
