# linkedin-toolkit

End-to-end pipeline for triaging your LinkedIn inbox and network. Uses LinkedIn's internal Voyager API directly — no public-API limits, no manual scraping. Runs from inside an active Chrome session via Chrome MCP, so cookies are pulled automatically.

## What it produces

After a refresh, you get:

- **`OPPORTUNITIES_TABLE.md`** — every company that pitched you OR where you have an internal contact, sorted by money tier × prestige × confirmed-open status. Columns: Date, Contact, Status, Company, Salary, Role, What they do, What you'd build.
- **`SHORTLIST.md`** — curated 30-50 best-fit opportunities, single table sorted by money DESC.
- **`SALARY_TRENDS.md`** — monthly + quarterly comp distribution, market read.
- **`COMPANIES.md`** — per-company drilldown: opportunities + internal contacts + research notes.
- **`CONTACTS.md`** — your useful network connections, sorted by fit score.

## Requirements

- macOS (tested on Darwin)
- Python 3.10+
- Chrome with the Chrome MCP extension installed and connected (recommended path)
  - OR `curl` available + `LINKEDIN_LI_AT` / `LINKEDIN_JSESSIONID` env vars (headless path)

## Quickstart

1. **Install the skill** in Claude Code from this repo (skill-installer or manual symlink to `~/.claude/skills/`).
2. Open a tab on `linkedin.com` in Chrome — make sure you're logged in.
3. Ask Claude: *"refresh my LinkedIn data"*.

The pipeline runs phases 1-5 (extract → classify → enrich → score → report) and produces the markdown reports in your data directory.

## Phases

| Phase | What | Time | Inputs |
|-------|------|------|--------|
| 1. Extract | Pull invitations, conversations, messages, network connections, member profiles via Voyager API | ~5-90 min depending on incremental cutoff | Chrome MCP session |
| 2. Classify pitches | LLM sub-agents read each inbox thread and produce structured opportunity records | ~5-15 min | Outputs of phase 1 |
| 3. Classify connections | LLM sub-agents categorize each network contact (useful peer / internal recruiter / low signal / ...) | ~10-20 min | `profile_cache.json` |
| 4. Verify careers | Sub-agents check each company's careers page (WebSearch + WebFetch + Chrome fallback) for matching open roles | ~10-20 min | Pitched + contacts companies |
| 5. Score & report | Dedupe, prestige overrides, composite scoring, generate markdown reports | seconds | All prior outputs |

All phases are idempotent and resumable — re-runs only fetch what's new (14-day TTL on profile cache).

## Architecture

Three-layer split:

- **Deterministic Python/JS** — extraction, caching, scoring, dedup, report generation. Same input always produces the same output.
- **LLM sub-agents** — classification (which is a recruiter? what tier company?), gut-feel verdicts, careers-page parsing. Burned-and-replaced per refresh; not in the critical path of state.
- **Static config** — `config/tier_overrides.json` (curated prestige list), `config/agencies.json`, `config/scoring.json`, `config/dead_drop.json`. User-editable, version-controlled.

Output schemas (in `schemas/`) define the contract between phases.

## What it can also do (write actions)

- ⭐ **Star or unstar** any conversation: `POST /voyager/api/voyagerMessagingDashMessengerConversations?action=addCategory|removeCategory`
- 📨 **Send a plain-text message** to an existing conversation: `POST /voyager/api/voyagerMessagingDashMessengerMessages?action=createMessage`

Both wrapped in `linkedin_extract.py` as `add_category()`, `remove_category()`, `send_message()`.

## Honest limitations

- **Stealth pitches** — recruiter-only, can't be verified without engaging. Toolkit marks them but won't auto-reply.
- **Sites blocked even by Chrome MCP** — Bitget, Bybit, some Cloudflare-protected ATSes. Manual visit required.
- **Tier list is curated** — top-tier orgs (Coinbase, Paradigm, etc.) are listed in `config/tier_overrides.json`. You'll want to edit yours; defaults reflect a Solidity/SC engineer's perspective.
- **Salary parsing is regex-based** — handles `$300k`, `$200-300k`, `up to $500k`, `240-270 PLN/h`, but exotic phrasing slips through.

## Status

Working. Currently being refactored from an inlined-bash proof-of-concept into proper modules. Existing capability is documented in `SKILL.md`; `refresh.py` orchestrator and per-phase modules are next.

## Privacy

This repo contains code only — no LinkedIn data. Your data lives wherever you point the toolkit's `--output` flag (default: cwd).

## Reference

- **`SKILL.md`** — what Claude reads when triggered
- **`references/endpoints.md`** — full Voyager API reference, every endpoint we use, every quirk
- **`scripts/linkedin_extract.py`** — Python client (read + write)
- **`scripts/fetch_profile.js`** — browser-side profile helper
- **`scripts/cache_profiles.js`** — long-running profile cacher with state flushes

## License

MIT.
