# linkedin-toolkit

[![tests](https://github.com/vicnaum/linkedin-toolkit/actions/workflows/test.yml/badge.svg)](https://github.com/vicnaum/linkedin-toolkit/actions/workflows/test.yml)

> **A [Claude Code](https://docs.claude.com/en/docs/claude-code) skill (with a CLI underneath) that triages your LinkedIn inbox and network.** Tell Claude what you want; it drives a real LinkedIn session for you. No public API limits, no manual scraping, no fragile regex — sub-agents do the messy LLM-shaped work.

---

## What you can ask Claude to do

Once installed (one-time, see [Install](#install)), you ask Claude in natural language and it knows how to drive everything:

| Ask Claude... | What happens |
|---|---|
| **"refresh my LinkedIn data"** | Full pipeline: extracts inbox + connections, classifies recruiter pitches into structured opportunities (company, role, comp, gut-feel verdict), researches each company's careers page, scores and ranks. Produces 5 markdown reports. |
| **"who's pitching me right now?"** | Fetches your unread inbox, classifies each pitch, surfaces the top opportunities by tier × comp × act-now urgency. |
| **"rank my LinkedIn offers by salary"** | Reads your existing pipeline data, sorts by max comp DESC, drops dead/closed companies, returns the shortlist. |
| **"find which roles are still open"** | For every company that pitched you, Claude visits their careers page (via web search + Chrome MCP fallback) and verifies the role is real and live. |
| **"show me my useful contacts at notable companies"** | Classifies your network into useful peers / recruiters / founders / dead leads, with outbound-pathway suggestions. |
| **"send a thank-you reply to <person>"** | Drafts a message, asks for confirmation, sends via the Voyager API. |
| **"star this conversation"** / **"unstar"** | Add/remove the STARRED category — same as the LinkedIn UI, but scriptable. |
| **"fetch <public-id>'s profile"** | One-off profile pull (headline, current role, full work history) without opening a browser. |
| **"export my whole inbox"** | Full archive — every conversation + thread + sender — to JSON for your own analysis. |

Claude reads the skill at `skills/linkedin-toolkit/SKILL.md` to know how to do all of this; you don't need to memorize commands.

## How it works (architecture)

```
┌─────────────────────────────────────────────────────────────┐
│  YOU                                                        │
│   "refresh my LinkedIn data"                                │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  CLAUDE  (reads the skill)                                  │
│                                                             │
│   Phase 1: lnx refresh --phase=1   [deterministic Python]   │
│   Phase 2: dispatches sub-agents to classify pitches        │
│   Phase 3: dispatches sub-agents to classify connections    │
│   Phase 4: dispatches sub-agents to research careers pages  │
│   Phase 5: lnx pipeline score      [deterministic Python]   │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
            OPPORTUNITIES_TABLE.md
            SHORTLIST.md
            SALARY_TRENDS.md
            COMPANIES.md
            CONTACTS.md
```

Three layers, kept clean:

| Layer | What | Where |
|---|---|---|
| **Deterministic Python** | Voyager API client, scoring, dedup, report generation | `lnx/api/`, `lnx/pipeline/` |
| **LLM sub-agents** | Classification, gut-feel verdicts, careers-page research — anything an LLM does better than regex | `lnx/prompts/*.md` |
| **Static config** | Curated tier list, agency names, scoring weights, dead-drop list | `lnx/config/*.json` |

## What it produces

After a refresh:

- **`OPPORTUNITIES_TABLE.md`** — every company that pitched you OR where you have an internal contact, sorted by composite score DESC. Status badges, comp tier, role, gut feel.
- **`SHORTLIST.md`** — top 50 best-fit opportunities, sorted by max comp DESC. Drops dead/closed companies.
- **`SALARY_TRENDS.md`** — monthly + quarterly comp distribution.
- **`COMPANIES.md`** — per-company drilldown: pitches received, internal contacts, careers links.
- **`CONTACTS.md`** — useful network connections, sorted by fit score DESC.

## Install

Requires Python 3.10+ and [`uv`](https://docs.astral.sh/uv/).

### 1. Install the CLI

```bash
uv tool install --from git+https://github.com/vicnaum/linkedin-toolkit linkedin-toolkit
```

This puts `lnx` on your PATH.

### 2. Install the skill into Claude Code

```bash
git clone https://github.com/vicnaum/linkedin-toolkit ~/github/linkedin-toolkit
ln -s ~/github/linkedin-toolkit/skills/linkedin-toolkit ~/.claude/skills/linkedin-toolkit
```

### 3. (Optional) Auth for headless mode

For interactive Claude sessions you don't need this — Claude uses your logged-in linkedin.com tab via Chrome MCP and the cookies travel automatically.

For cron/CI/headless use, paste cookies once:

1. Open DevTools on `linkedin.com` → Application → Cookies → linkedin.com
2. Copy `li_at` and `JSESSIONID` values
3. Run:
   ```bash
   lnx auth set --li-at "AQED..." --jsessionid 'ajax:1234567890'
   ```

`li_at` lasts ~12 months; `JSESSIONID` ~30 days. Re-paste on expiry.

## CLI reference (for power users)

The skill drives the CLI under the hood. You can also call it directly:

```bash
# Auth
lnx auth status | set | clear | test

# Read-only fetches
lnx fetch me                                        # discover your mailbox URN
lnx fetch invitations [--clean] [-o FILE]
lnx fetch network [--since-ms MS] [-o FILE]
lnx fetch conversations --category INBOX --max 100 [--with-messages] [--clean]
lnx fetch unread --max 100 [--with-messages]
lnx fetch messages <conversation_urn>
lnx fetch profile <public_id>

# Write actions (always confirm)
lnx star <conversation_urn>          [--yes]
lnx unstar <conversation_urn>        [--yes]
lnx send <conversation_urn> <text>   [--yes]

# Browser snippets (paste into Chrome MCP javascript_tool)
lnx browser fetch_profile
lnx browser cache_profiles
lnx browser --list

# Full pipeline
lnx refresh --output ./lnx-data/                    # all phases (Claude orchestrates)
lnx refresh --phase=1,5 --output ./lnx-data/        # subset

# Granular pipeline
lnx pipeline batch <2|3|4> --output DIR --batch-size N
lnx pipeline merge <2|3|4> --output DIR
lnx pipeline score --output DIR
lnx pipeline report --output DIR

lnx --version
```

## Reference & docs

- **[`skills/linkedin-toolkit/SKILL.md`](skills/linkedin-toolkit/SKILL.md)** — what Claude reads when triggered
- **[`references/endpoints.md`](references/endpoints.md)** — full Voyager API spec, every named quirk (`Q-CSRF-EXACT`, `Q-PAGINATION-TRAP`, `Q-CONVERSATIONS-NORMALIZED`, ...) + cookbook of copy-paste snippets
- **[`ARCHITECTURE.md`](ARCHITECTURE.md)** — three-layer model, how to add a new endpoint or pipeline phase
- **[`CHANGELOG.md`](CHANGELOG.md)** — version history

## Privacy

This repo contains code only. Your data lives wherever you point `--output` (default: `./lnx-data/`). The `.gitignore` proactively excludes the standard output filenames (so even if you run the toolkit from inside a clone, your data won't accidentally land in a commit).

## Status

`0.1.0` — working but pre-1.0. The CLI surface is stable; sub-agent prompts may evolve.

## License

MIT.
