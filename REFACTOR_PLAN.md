# Refactor Plan — `refactor/structured-pipeline`

> Saved 2026-04-26. Branch: `refactor/structured-pipeline` (1 commit ahead of `main`).
> Pick this up in a fresh session for clean architectural focus.

## Goal

Convert the inlined-bash proof-of-concept (developed at `~/github/linkedin/`) into a clean, installable CLI + skill following the **twx/tgx pattern**:

- **One repo** containing both CLI and skill (`~/github/linkedin-toolkit/`).
- **CLI is `lnx`**, installable via `uv tool install`, entry point `lnx = lnx.cli:main`.
- **Skill** lives at `skills/linkedin-toolkit/SKILL.md` inside the repo, symlinked to `~/.claude/skills/linkedin-toolkit/`.
- **Auth model**: zero-touch via Chrome MCP. CLI emits JS snippets to stdout via `lnx browser <cmd>`; skill captures and dispatches via `mcp__claude-in-chrome__javascript_tool`. No `li_at` extraction needed for browser mode (HttpOnly; `credentials: 'include'` attaches it automatically). Headless mode (`~/.config/lnx/credentials.json`) exists for power users; not the default.

## Commit plan — 7 commits total

### ✅ Commit 1: `build:` skeleton (DONE)
`pyproject.toml` (hatchling, uv-managed, py≥3.10, zero runtime deps) + `lnx/__init__.py` + `.gitignore` extension.

### Commit 2: `reference:` promote endpoints.md to canonical doc
- Restructure as a clean spec: each endpoint = method + URL + headers + body schema + response schema + worked example
- Pull every quirk into a dedicated **"Gotchas & quirks"** section (CSRF=JSESSIONID, AttributedText unwrap, normalized JSON resolution, URN encoding inside `variables=()`, pagination trap, fluctuating root keys, 403=per-profile vs session-wide)
- Add a **"Cookbook"** at the end: 5-10 line snippets — fetch all conversations, identify mailbox URN, send a message safely, etc.
- Each quirk gets a name; code comments reference it (e.g. `# See: endpoints.md § Pagination trap`)

### Commit 3: `api:` split linkedin_extract.py into lnx/api/ modules
- `lnx/api/__init__.py`
- `lnx/api/client.py` — `LinkedInClient` class (the curl wrapper + high-level methods)
- `lnx/api/endpoints.py` — URL builders, query string assembly
- `lnx/api/encoding.py` — AttributedText unwrap (`fmt()`), URN encoding helpers
- `lnx/api/normalize.py` — `data.*elements` + `included[]` resolver
- Delete `scripts/linkedin_extract.py` (logic moved)
- Public surface: `from lnx.api import LinkedInClient`

### Commit 4: `auth + browser + cli:` user-facing surface
- `lnx/auth.py` — credential store at `~/.config/lnx/credentials.json` (cross-platform via `platformdirs`-style logic, but stdlib only). Functions: `load()`, `save()`, `clear()`, `test()`.
- `lnx/browser/__init__.py` + `fetch_profile.js` + `cache_profiles.js` (move from `scripts/` to `lnx/browser/` as data files; ship in wheel via `pyproject.toml.tool.hatch.build.targets.wheel.force-include`)
- `lnx/cli.py` — argparse top-level. Subcommands:
  - `lnx auth status|set|clear|test`
  - `lnx fetch me|invitations|network|conversations|messages|profile|profiles`
  - `lnx star <urn>` / `lnx unstar <urn>` / `lnx send <urn> "<text>"` (with `--yes` confirm-bypass)
  - `lnx browser fetch-profile|fetch-conversations|cache-profiles` — emits JS snippet to stdout
  - `lnx refresh` (placeholder; orchestrator added in commit 6)
  - `lnx config show|edit`
  - `lnx version`
- Delete `scripts/` directory entirely (everything migrated)

### Commit 5: `config + prompts + schemas:` static assets
- `lnx/config/tier_overrides.json` — TIER_5/4/3 prestige lists from the inline heredocs in this conversation
- `lnx/config/agencies.json` — known recruiting agencies
- `lnx/config/scoring.json` — composite score weights (prestige×2, comp tiers, status bonuses, recency, contacts)
- `lnx/config/dead_drop.json` — confirmed-dead companies (Oiler, Realm, MakerDAO SES, etc.)
- `lnx/prompts/classify_opportunities.md` — Phase 2 agent template
- `lnx/prompts/classify_connections.md` — Phase 3 template
- `lnx/prompts/research_companies.md` — Phase 4 (loose) template
- `lnx/prompts/verify_strict.md` — Phase 4 (strict) re-verification template
- `lnx/prompts/chrome_fallback.md` — Phase 4 Chrome MCP fallback
- `lnx/prompts/enrich_summaries.md` — gap-fill enrichment template
- All prompts use `{batch_path}`, `{output_path}`, `{victor_profile}` placeholders
- `lnx/schemas/opportunity.schema.json`, `useful_contact.schema.json`, `company.schema.json`, `profile.schema.json` — JSON Schema draft-2020-12

### Commit 6: `pipeline:` modules + report generators
- `lnx/pipeline/__init__.py`
- `lnx/pipeline/extract.py` — Phase 1 helpers (wraps `lnx/api/` + JS injectors)
- `lnx/pipeline/batch.py` — splits inputs into per-agent JSON batches; substitutes prompt templates; writes per-batch prompt files
- `lnx/pipeline/merge.py` — collects per-batch agent outputs into a single dataset
- `lnx/pipeline/score.py` — canonical-name dedup, prestige overrides, salary parsing, composite score
- `lnx/pipeline/report.py` — Markdown table generators (master, shortlist, salary trends, companies, contacts)
- `lnx/refresh.py` — orchestrator. Modes:
  - `lnx refresh` — runs all phases sequentially (Python-only steps); prints "PHASE 2 NEEDS AGENTS — read prompts/phase2-batch-*.md and dispatch N sub-agents" markers when it stops at agent-required steps
  - `lnx refresh --phase 2,3` — re-runs only specified phases
  - `lnx refresh --since 2026-01-01` — incremental cutoff override
  - `lnx refresh --output ./mydata/` — output dir
  - `lnx refresh --no-enrich` — skip Phase 4 web research
- Wire into `lnx/cli.py` (replace placeholder)
- Add `tests/`:
  - `tests/test_dedupe.py` — "ether.fi"/"Ether.fi" merges; "Mysten Labs"/"Mysten Labs (Sui)" merges
  - `tests/test_salary.py` — handles `$300k`, `$200-300k`, `up to $500k`, `240-270 PLN/h`, equity/tokens flag
  - `tests/test_score.py` — golden-file comparison on a fixture (Coinbase open + Cantina pitched + Oiler dead → expected ranking)
  - `tests/test_attributed_text.py` — recursive unwrap of `{text, attributes}` shapes
  - `tests/test_normalize.py` — invitations and connections normalized JSON resolves correctly

### Commit 7: `skill + docs:` SKILL.md + README + CHANGELOG
- Move `SKILL.md` → `skills/linkedin-toolkit/SKILL.md` (symlink target). Update with new CLI surface and zero-touch workflow recipes:
  - Trigger phrases ("refresh my LinkedIn data", "rebuild my opportunities table", "who's pitching me", "rank LinkedIn offers", "find which roles are still open", "send a LinkedIn message", "star this conversation")
  - Setup check: verify `lnx --version`, find or open a logged-in linkedin.com tab via Chrome MCP
  - Workflow: full refresh (calls `lnx refresh` and dispatches agents at the prompt markers)
  - Workflow: quick read (`lnx fetch <thing>` directly)
  - Workflow: write actions (always confirm with user first)
  - Workflow: report generation (`lnx pipeline report shortlist`)
- Update `README.md`:
  - Install: `uv tool install git+https://github.com/vicnaum/linkedin-toolkit`
  - Skill install: `ln -s ~/github/linkedin-toolkit/skills/linkedin-toolkit ~/.claude/skills/linkedin-toolkit`
  - First run: open linkedin.com in Chrome, ask Claude to "refresh my LinkedIn data"
  - Output files explained
  - Architecture diagram
  - Reference to `references/endpoints.md` for API spec
- Add `CHANGELOG.md`:
  - Schema versions for `opportunity.schema.json` etc.
  - Scoring formula version (changes to weights bump major)
  - Note when the curated tier list updates
- Add `ARCHITECTURE.md`:
  - The three-layer model (deterministic Python / LLM sub-agents / static config)
  - The phase pipeline diagram
  - How to add a new phase
  - How to add a new endpoint to the Voyager client

---

## Architecture decisions (locked in)

| Decision | Choice | Rationale |
|----------|--------|-----------|
| CLI name | `lnx` | Matches twx/tgx 3-letter pattern |
| Build system | uv + hatchling | Modern, fast, reproducible |
| Module name | `lnx/` (not `linkedin_toolkit/`) | Avoids `from linkedin_toolkit.pipeline import ...` redundancy |
| Auth default | Chrome MCP, zero-touch | HttpOnly `li_at` works automatically with `credentials: 'include'` |
| Headless auth | `~/.config/lnx/credentials.json` | Power-user opt-in; one-time DevTools paste |
| Sub-agent dispatch | Per-batch prompt files | Parallelizable, debug-friendly, idempotent |
| Browser snippets | `lnx browser <cmd>` → stdout | Composable; skill captures via `$(...)` and pastes into `javascript_tool` |
| Tests | Deterministic only | Dedup, salary, score, AttributedText, normalize. No LLM/web tests. |
| Auth fallback | env vars `LINKEDIN_LI_AT` / `LINKEDIN_JSESSIONID` | For cron jobs |

## State at handoff

- Branch: `refactor/structured-pipeline`
- Commits ahead of `main`: 1 (`build: pyproject.toml + lnx package skeleton`)
- Working tree: clean
- Files in repo:
  ```
  .git/ .gitignore README.md SKILL.md
  lnx/__init__.py
  pyproject.toml
  references/endpoints.md
  scripts/cache_profiles.js
  scripts/fetch_profile.js
  scripts/linkedin_extract.py
  scripts/test_fetch_profile.py
  ```

## Where to find the proof-of-concept artifacts

The original conversation and inline-bash workflows live in `~/github/linkedin/`:
- `linkedin-scraper/` — the legacy skill (now superseded by this repo)
- `opportunities_ranked_2026-04-26.json` — the merged dataset (the "ground truth" for tests/golden files)
- `OPPORTUNITIES_TABLE.md`, `SHORTLIST.md`, `SALARY_TRENDS.md` — example outputs to match in commit 6
- `profile_cache.json` — example profile cache shape (1795 entries)
- `useful_contacts_2026-04-25.json` — example useful-contacts output
- The Phase 2/3/4 inline Python heredocs in the conversation transcript define the canonical scoring/dedup/agency-list logic

## Resuming this work

In a fresh session, point Claude at this file and say "continue the refactor per `REFACTOR_PLAN.md`". Suggested order: commit 2 → 3 → 4 → 5 → 6 → 7 sequentially. Each commit independently reviewable.
