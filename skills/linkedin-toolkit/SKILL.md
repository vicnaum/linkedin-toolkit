---
name: linkedin-toolkit
description: "Triage your LinkedIn inbox and network end-to-end via the lnx CLI. Use when the user wants to: (1) refresh their LinkedIn pipeline (extract conversations + connections + invitations, classify recruiter pitches, research companies, score and rank, produce shortlist + reports), (2) fetch one-off data (a single profile, conversation thread, or invitations list), (3) star/unstar conversations, (4) send a plain-text message to an existing thread, (5) any individual step of the pipeline (Phase 1-5). Triggers on: 'refresh my LinkedIn data', 'rebuild my opportunities table', 'who's pitching me right now', 'rank LinkedIn offers by salary', 'find which roles are still open', 'analyze LinkedIn connections', 'export my LinkedIn inbox', 'check what companies are hiring me', 'send a LinkedIn message', 'star this conversation', 'lnx fetch X', 'lnx refresh'."
---

# linkedin-toolkit (lnx)

Wraps the `lnx` CLI to triage your LinkedIn inbox and network end-to-end. The CLI does all the deterministic work (Voyager API calls, scoring, dedup, report generation); this skill orchestrates Claude's part — dispatching sub-agents for the LLM-driven phases (classification, research) and capturing JS snippets for browser-mode operations.

## Setup check

Before any command, verify the CLI is installed:

```bash
lnx --version
```

If `lnx` is not found, tell the user to install it:

```bash
uv tool install --from git+https://github.com/vicnaum/linkedin-toolkit lnx
# or for a local checkout:
uv tool install --from /Users/vicnaum/github/linkedin-toolkit lnx
```

For the skill itself (this file), symlink it into Claude's skills directory:

```bash
ln -s ~/github/linkedin-toolkit/skills/linkedin-toolkit ~/.claude/skills/linkedin-toolkit
```

Then verify auth:

```bash
lnx auth test
```

If auth fails, the user has two options:

1. **Browser mode (recommended)** — open `https://linkedin.com/feed/` in a Chrome MCP tab, log in, and run pipeline operations through `lnx browser <snippet>` + `mcp__claude-in-chrome__javascript_tool`. No CLI cookies needed for browser-mode operations.
2. **Headless mode (CLI cron)** — extract `li_at` from DevTools (F12 → Application → Cookies → linkedin.com → `li_at`) and `JSESSIONID` from the same place, then:
   ```bash
   lnx auth set --li-at "AQED..." --jsessionid 'ajax:1234567890'
   ```

Cookies last ~12 months for `li_at` and ~30 days for `JSESSIONID`. Re-paste when expired.

## The pipeline (phases)

| Phase | What | Deterministic? | Driver |
|-------|------|----------------|--------|
| 1 | Extract — invitations, network, conversations + messages, starred | Yes | `lnx refresh --phase=1` (Python) or browser snippets |
| 2 | Classify recruiter pitches → opportunities | No (LLM) | sub-agents reading per-batch prompts |
| 3 | Classify network connections → useful contacts | No (LLM) | sub-agents reading per-batch prompts |
| 4 | Research companies + verify careers pages | No (LLM + Web/Chrome MCP) | sub-agents reading per-batch prompts |
| 5 | Dedupe, score, generate Markdown reports | Yes | `lnx pipeline score` (Python) |

Output files (under `--output ./lnx-data/` by default):

```
lnx-data/
├── invitations.json
├── network.json
├── conversations.json    (with messages inline; cleaned)
├── starred.json
├── profile_cache.json    (managed by browser cacher; user-populated)
├── phase2/batch_NNN/{input,prompt,output}.{json,md}
├── phase3/batch_NNN/{input,prompt,output}.{json,md}
├── phase4/batch_NNN/{input,prompt,output}.{json,md}
├── phase2_merged.json    phase3_merged.json    phase4_merged.json
├── OPPORTUNITIES_TABLE.md
├── SHORTLIST.md
├── SALARY_TRENDS.md
├── COMPANIES.md
└── CONTACTS.md
```

## Workflows

### Full refresh ("refresh my LinkedIn data")

Orchestrate phase by phase. The user's Claude session is responsible for dispatching sub-agents at the agent-driven phases.

```bash
# Phase 1: extract (Python)
lnx refresh --phase=1 --output=./lnx-data/

# Phase 2: classify opportunities (agent-driven)
lnx refresh --phase=2 --output=./lnx-data/
# CLI prints "PHASE 2 NEEDS AGENTS — N batches prepared at ./lnx-data/phase2/batch_*/"
# Now: dispatch one Task sub-agent per batch. Each agent should read the
# prompt at <batch>/prompt.md and write the result to <batch>/output.json.
# Use the `general-purpose` subagent_type. After all batches complete:
lnx pipeline merge 2 --output=./lnx-data/

# Phase 3: classify connections (requires profile_cache.json populated)
lnx refresh --phase=3 --output=./lnx-data/
# Same agent-dispatch pattern.
lnx pipeline merge 3 --output=./lnx-data/

# Phase 4: research companies
lnx refresh --phase=4 --output=./lnx-data/
# Agents do WebSearch/WebFetch; for site_blocked records, run a second
# pass with the chrome_fallback prompt.
lnx pipeline merge 4 --output=./lnx-data/

# Phase 5: score + report (Python)
lnx refresh --phase=5 --output=./lnx-data/
```

Or run all phases in one go (Claude pauses at each agent-driven phase):

```bash
lnx refresh --output=./lnx-data/
```

### Quick lookups (no pipeline)

```bash
lnx fetch invitations              # received connection requests
lnx fetch invitations --clean      # trimmed shape
lnx fetch network --since-ms <ms>  # incremental, stop at cutoff
lnx fetch conversations --category INBOX --max 100
lnx fetch conversations --category STARRED --with-messages --clean
lnx fetch profile <public_id>      # one profile
lnx fetch messages <conversation_urn>  # full thread
```

Output goes to stdout (JSON). Add `--output FILE` to write to disk.

### Write actions (always confirm with user first)

```bash
lnx star <conversation_urn>          # adds STARRED category
lnx unstar <conversation_urn>
lnx send <conversation_urn> "Hi, ..."
```

All three prompt for `[y/N]` unless `--yes` is passed. **Never** pass `--yes` without explicit user authorization in chat — these actions are visible to the recipient and irreversible (especially `send`).

### Browser-mode profile caching

For phase 3 to be useful, the user needs a populated `profile_cache.json`. Best done in-browser via the long-running cacher:

```bash
lnx browser cache_profiles
```

This prints the JS snippet to stdout. Capture it and dispatch via `mcp__claude-in-chrome__javascript_tool` against a logged-in linkedin.com tab. The snippet:
- accepts a list of `publicIdentifier`s + an optional existing slim cache
- fetches each profile with 0.6-1.0s pacing (jittered)
- flushes state every 50 profiles to handle interruption
- halts on rate-limit or 5+ consecutive 403s

For one-off browser fetches:

```bash
lnx browser fetch_profile        # JS snippet → stdout
```

Paste into `javascript_tool`, then call `await fetchLinkedInProfile('alice-doe-12345')`.

## Per-phase agent dispatch detail

When the CLI prints `PHASE N NEEDS AGENTS — M batches prepared`, do this:

1. List the prompts: `ls ./lnx-data/phaseN/batch_*/prompt.md`
2. For each batch, spawn a Task sub-agent (`subagent_type: general-purpose`) with this prompt template:

   > Read the prompt at `<absolute-path-to-prompt.md>`. It tells you which input file to read and which output file to write. Follow it exactly. Do NOT skip the validation step (`schemas/<name>.schema.json`). When done, write the output JSON and confirm completion.

3. Run agents in parallel where possible (one tool message with multiple Task calls).
4. After all agents finish, run `lnx pipeline merge <N> --output=./lnx-data/` to consolidate.
5. Inspect `phase{N}_merged.json` for any obviously-wrong records before continuing.

## Reference: API quirks

`references/endpoints.md` (in the toolkit repo) documents every Voyager API quirk we've discovered, each with a stable name (Q-CSRF-EXACT, Q-PAGINATION-TRAP, Q-NORMALIZED-RESOLVE, Q-VARIABLES-ENCODING, Q-FLUCTUATING-ROOT-KEY, Q-MEMBERIDENTITY-NO-FULL-URN, Q-MULTIPLE-PROFILES, Q-POSITION-GRAPH-WALK, Q-DATA-ELEMENTS-NESTED, Q-NO-UNREAD-CATEGORY, Q-503-WARMUP, Q-ATTRIBUTED-TEXT, Q-PROFILE-403-PER-PROFILE, Q-RATE-LIMIT-429, Q-SDK-BUSINESS-LOGIC, Q-HTTPONLY-LI-AT). If LinkedIn changes something, search the codebase by name to find every place that references the old behavior.

## Honest limitations

- **HttpOnly `li_at`** — Chrome MCP cannot read this cookie from page-context JS. For pure-browser workflows, you don't need to (browser attaches it automatically). For headless CLI mode, the user pastes once via `lnx auth set`.
- **Rate limits** — at 429, stop immediately. The toolkit's empirical safe rates (0.4-0.6 s between paginated GETs, 0.6-1.0 s between profile fetches) hold up to 1500+ pulls per session, but bursts get punished.
- **Stealth pitches** — recruiter-only outreach from companies with no public careers page can't be verified without engaging. Marked `stealth_or_no_site`.
- **Tier list curated** — `lnx/config/tier_overrides.json` reflects a Solidity/SC engineer's market view. The user should fork and edit.
- **Salary parsing is regex-based** — handles common forms (`$300k`, `$200-300k`, `up to $500k`, `240 PLN/h`), but exotic phrasing slips through.
