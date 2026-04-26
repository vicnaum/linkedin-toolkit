# Changelog

All notable changes to this project will be documented here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning is [SemVer](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
- 47 pytest tests covering the deterministic surface (AttributedText unwrap, URL builders, normalized JSON resolver, target_profile, walk_positions, canonical_name, parse_salary, apply_prestige_tier, composite_score, dedupe_opportunities, full Phase 5 round-trip).

### Schemas

- `opportunity.schema.json` v1
- `useful_contact.schema.json` v1
- `company.schema.json` v1
- `profile.schema.json` v1

### Scoring

- `scoring.json` v2026-04 — Initial weights: prestige×2, comp×1, recency×0.5, internal_contact×1, fit_score×1. Status multipliers: open_listed=1.5, open_other=1.0, stealth=0.7, blocked=0.6, closed=0.3, dead=0.

[Unreleased]: https://github.com/vicnaum/linkedin-toolkit/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/vicnaum/linkedin-toolkit/releases/tag/v0.1.0
