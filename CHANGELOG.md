# Changelog

All notable changes to this project will be documented here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning is [SemVer](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed (live API drift discovered via smoke test)

LinkedIn changed three messaging-GraphQL response shapes between the
toolkit's last live test and 2026-04-26. All three are now handled with
backward-compat fallbacks; legacy responses still parse.

- **§ Q-DATA-DOUBLE-WRAP** (new) — every `voyagerMessagingGraphQL` response
  now carries an extra `data` wrapper. The actual root key sits at
  `j.data.data.<key>`, not `j.data.<key>`. `LinkedInClient` now probes
  inner first, falls back to outer.
- **§ Q-CONVERSATIONS-NORMALIZED** (new) — the conversations endpoint
  switched to LinkedIn's normalized JSON shape: `*elements` is now a list
  of URN refs, and the actual `Conversation` records live in `included[]`
  filtered by `$type == com.linkedin.messenger.Conversation`. Same change
  for `messengerMessages*`. Resolver added to
  `fetch_conversations_by_category` and `fetch_messages_for_conversations`.
- **§ Q-MAILBOX-COUNTS-RENAMED** (new) — root key is now
  `messengerMailboxCountsByMailbox` (was `messengerMailboxCounts`); shape
  is `CollectionResponse.elements[]` instead of a bare array.
  `fetch_mailbox_counts` rewritten to return a flat
  `{category: unreadCount}` dict for ergonomics.

Doc updates in `references/endpoints.md` § 5/6/7 (sections), § 11 (named
quirks), § 12 (cookbook). The conversations cookbook snippet now resolves
via `included[]` and handles the double-wrap.

7 new tests in `tests/test_live_shape_handling.py` cover the new shapes
plus the legacy fallbacks (so we won't regress when LinkedIn rolls back,
either). Total tests: 83 (was 76).

### Fixed (smoke-test bugs)

- **`report.py` case-sensitive lookup** — opportunity `company='ether.fi'`
  did not resolve to company `company='Ether.fi'` in the report's
  company_index. Status badge fell back to `—` instead of 🟢 OPEN.
  Lookup now lowercases both sides; canonical_name still preserves casing
  for display.

### Removed (delegated to sub-agents)

- `lnx/pipeline/score.py` — `parse_salary` and the `_SALARY_RE_*` family of
  regexes. Salary extraction is now the Phase 2 sub-agent's responsibility
  (it reads the recruiter's message text directly and emits structured
  `comp_base_min_usd` / `comp_base_max_usd` / `comp_currency` /
  `equity_or_tokens` fields per `lnx/prompts/classify_opportunities.md`).
- `lnx/pipeline/score.py` — `_ALIASES` table (60+ hand-curated company-name
  variants). Aggressive aliasing (Sui→Mysten Labs, etc.) is the agent's
  job; `canonical_name` now does only mechanical normalization (legal-suffix
  strip, generic parenthetical strip, unicode-dash strip, whitespace
  collapse). Cosmetic-only differences ("Foo Labs" vs "Foo Inc") still
  collapse in dedup; brand-judgment cases stay distinct unless the agent
  canonicalized them upstream.
- `lnx/api/client.py` — `SALARY_PATTERN` and `extract_salary_mentions`
  method. Dead code from the legacy `--only salary` PoC mode.

### Fixed

- `lnx/pipeline/batch.py` — `write_batches` now removes the phase
  directory before writing. Previously, re-running phase 2 with fewer
  items left orphan `batch_NNN/output.json` from the larger prior run,
  which `merge_phase` then included in the merged dataset. New tests
  in `tests/test_batch.py` cover the rerun + empty-input paths.
- `lnx/pipeline/score.py` — `_NAME_NOISE` regex was anchored too tightly;
  `(formerly Bar)` was not actually being stripped. Pattern now uses
  `[^)]*` for the noise content, which matches `(formerly X)`,
  `(aka X)`, `(the X)` correctly.



## [0.1.0] — 2026-04-26

Initial release. End-to-end pipeline for LinkedIn inbox triage.

### Added

- `lnx` CLI with subcommands: `auth`, `fetch`, `star`, `unstar`, `send`, `browser`, `refresh`, `pipeline`, `version`.
- `lnx/api/` — Voyager API client split into `client`, `endpoints`, `encoding`, `normalize` modules.
- `lnx/auth.py` — credential store at `~/.config/lnx/credentials.json` with chmod 0600. Reads env vars first.
- `lnx/browser/` — `fetch_profile.js` (single profile) and `cache_profiles.js` (long-running batch). Pasteable into Chrome MCP `javascript_tool`.
- `lnx/pipeline/` — `extract`, `batch`, `merge`, `score`, `report` modules.
- `lnx/prompts/*.md` — sub-agent templates for Phase 2 (opportunities), Phase 3 (contacts), Phase 4 (research, strict verify, Chrome fallback, enrichment).
- `lnx/schemas/*.schema.json` — JSON Schema draft-2020-12 for opportunity, useful_contact, company, profile.
- `lnx/config/` — `tier_overrides.json` (curated TIER_5..TIER_1), `agencies.json` (recruiting agencies), `scoring.json` (composite weights, status multipliers, recency decay), `dead_drop.json` (defunct companies).
- `lnx/refresh.py` — orchestrator. Runs deterministic phases inline; prints `PHASE N NEEDS AGENTS` markers and prepares per-batch inputs+prompts at agent-driven phases.
- `references/endpoints.md` — canonical Voyager API spec with named quirks catalog (Q-CSRF-EXACT, Q-PAGINATION-TRAP, Q-NORMALIZED-RESOLVE, Q-VARIABLES-ENCODING, Q-FLUCTUATING-ROOT-KEY, Q-MEMBERIDENTITY-NO-FULL-URN, Q-MULTIPLE-PROFILES, Q-POSITION-GRAPH-WALK, Q-DATA-ELEMENTS-NESTED, Q-NO-UNREAD-CATEGORY, Q-503-WARMUP, Q-ATTRIBUTED-TEXT, Q-PROFILE-403-PER-PROFILE, Q-RATE-LIMIT-429, Q-SDK-BUSINESS-LOGIC, Q-HTTPONLY-LI-AT) + cookbook section with copy-paste JS/Python snippets.
- `skills/linkedin-toolkit/SKILL.md` — Claude Code skill wrapper.
- 75 pytest tests covering the deterministic surface (AttributedText unwrap, URL builders, normalized JSON resolver, target_profile, walk_positions, canonical_name, apply_prestige_tier, composite_score, dedupe_opportunities, batch rerun cleanup, schema validation, report formatters, full Phase 5 round-trip).

### Schemas

- `opportunity.schema.json` v1
- `useful_contact.schema.json` v1
- `company.schema.json` v1
- `profile.schema.json` v1

### Scoring

- `scoring.json` v2026-04 — Initial weights: prestige×2, comp×1, recency×0.5, internal_contact×1, fit_score×1. Status multipliers: open_listed=1.5, open_other=1.0, stealth=0.7, blocked=0.6, closed=0.3, dead=0.

[Unreleased]: https://github.com/vicnaum/linkedin-toolkit/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/vicnaum/linkedin-toolkit/releases/tag/v0.1.0
