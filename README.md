# linkedin-toolkit

End-to-end pipeline for triaging your LinkedIn inbox and network. Uses LinkedIn's internal Voyager API directly — no public-API limits, no manual scraping. Ships as the `lnx` CLI with a thin Claude Code skill wrapper.

## What it produces

After a refresh:

- **`OPPORTUNITIES_TABLE.md`** — every company that pitched you OR where you have an internal contact, sorted by composite score DESC. Status badges, comp tier, role, gut feel.
- **`SHORTLIST.md`** — top 50 best-fit opportunities, sorted by max comp DESC. Drops dead/closed companies.
- **`SALARY_TRENDS.md`** — monthly + quarterly comp distribution.
- **`COMPANIES.md`** — per-company drilldown: pitches received, internal contacts, careers links.
- **`CONTACTS.md`** — useful network connections, sorted by fit score DESC.

## Architecture

Three-layer split:

| Layer | What | Where |
|-------|------|-------|
| Deterministic | Voyager API client, scoring, dedup, report generators | `lnx/api/`, `lnx/pipeline/` |
| LLM-driven | Classify pitches, classify connections, research companies | `lnx/prompts/*.md` (sub-agent templates) |
| Static config | Curated tier list, agency names, scoring weights, dead-drop list | `lnx/config/*.json` |

The CLI does the deterministic work. The skill (`skills/linkedin-toolkit/SKILL.md`) orchestrates Claude's part — dispatching sub-agents at agent-driven phases, capturing JS snippets for browser-mode fetches.

## Install

Requires Python 3.10+ and `uv`:

```bash
uv tool install --from git+https://github.com/vicnaum/linkedin-toolkit lnx
```

For the Claude Code skill, symlink:

```bash
ln -s ~/github/linkedin-toolkit/skills/linkedin-toolkit ~/.claude/skills/linkedin-toolkit
```

## Auth modes

| Mode | When | Setup |
|------|------|-------|
| **Browser** (default) | Interactive Claude sessions via Chrome MCP | Just log in to linkedin.com in a Chrome MCP tab. The toolkit's JS snippets read `JSESSIONID` from `document.cookie` and the browser attaches `li_at` (HttpOnly) automatically with `credentials: 'include'`. |
| **Headless** | Cron jobs, CI | Extract `li_at` and `JSESSIONID` from DevTools (F12 → Application → Cookies → linkedin.com), then `lnx auth set --li-at "..." --jsessionid "ajax:..."`. Stored at `~/.config/lnx/credentials.json` (chmod 0600). Or set `LINKEDIN_LI_AT` / `LINKEDIN_JSESSIONID` env vars. |

`lnx auth status` and `lnx auth test` verify either mode.

## Quickstart

```bash
# Verify install + auth
lnx --version
lnx auth test

# Full pipeline (Claude session walks you through phases 2-4)
lnx refresh --output ./lnx-data/

# Quick lookups
lnx fetch invitations --clean
lnx fetch profile vicnaum
lnx fetch conversations --category STARRED --with-messages

# Write actions (always confirm)
lnx star urn:li:msg_conversation:'(2-...)'
lnx send urn:li:msg_conversation:'(2-...)' "Thanks, will check it out!"
```

## Pipeline phases

| Phase | What | Driver |
|-------|------|--------|
| 1 | Extract — invitations, network, conversations + messages | Python (`lnx refresh --phase=1`) |
| 2 | Classify recruiter pitches → opportunities | Sub-agents reading `phase2/batch_*/prompt.md` |
| 3 | Classify network connections → useful contacts | Sub-agents reading `phase3/batch_*/prompt.md` |
| 4 | Research companies + verify careers pages | Sub-agents (WebSearch + WebFetch + Chrome MCP fallback) |
| 5 | Dedupe, score, generate reports | Python (`lnx pipeline score`) |

The orchestrator (`lnx refresh`) prints a clear `PHASE N NEEDS AGENTS — M batches prepared` marker when it stops at an LLM-driven phase. Claude dispatches sub-agents per batch, then the user re-runs `lnx refresh --phase=N+1` to continue.

## CLI reference

```bash
lnx auth status | set | clear | test
lnx fetch me | invitations | network | conversations | messages | profile
lnx star <urn>          [--yes]
lnx unstar <urn>        [--yes]
lnx send <urn> <text>   [--yes]
lnx browser <snippet>   prints JS to stdout (for paste-into-javascript_tool)
lnx browser --list      list available snippets
lnx refresh --phase=N --since=YYYY-MM-DD --output=DIR --batch-size=N
lnx pipeline merge <phase> --output=DIR
lnx pipeline batch <phase> --output=DIR  (re-prepare prompts)
lnx pipeline score --output=DIR
lnx pipeline report --output=DIR  (re-generate reports from merged datasets)
lnx version
```

## Reference

- **`skills/linkedin-toolkit/SKILL.md`** — what Claude reads when triggered
- **`references/endpoints.md`** — full Voyager API spec, every quirk named (Q-PAGINATION-TRAP, Q-CSRF-EXACT, Q-NORMALIZED-RESOLVE, ...)
- **`ARCHITECTURE.md`** — for contributors: the three-layer model, how to add a new phase or endpoint
- **`lnx/api/`** — Voyager client modules
- **`lnx/pipeline/`** — extract, batch, merge, score, report
- **`lnx/prompts/`** — sub-agent prompt templates
- **`lnx/config/`** — tier overrides, agencies, scoring weights, dead-drop list
- **`lnx/schemas/`** — JSON schemas for pipeline outputs
- **`tests/`** — 47 deterministic tests (no live API calls)

## Privacy

This repo contains code only — no LinkedIn data. Your data lives wherever you point `--output` (default: `./lnx-data/`). The `.gitignore` proactively excludes the standard output filenames.

## Status

`0.1.0` — working but pre-release. The CLI surface is stable; sub-agent prompts may evolve.

## License

MIT.
