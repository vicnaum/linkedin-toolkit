# Architecture

A short orientation for contributors.

## The three-layer model

```
┌─────────────────────────────────────────────────────────────┐
│ Layer 3:  Static config (data, not code)                    │
│   lnx/config/*.json                                         │
│   - tier_overrides.json   (curated prestige TIER_5..TIER_1) │
│   - agencies.json         (recruiting agency substrings)    │
│   - scoring.json          (composite weights, multipliers)  │
│   - dead_drop.json        (defunct companies, exclude list) │
│   User-editable JSON. No code changes required to fork.     │
└─────────────────────────────────────────────────────────────┘
                          ▲
                          │ load_all()
                          │
┌─────────────────────────────────────────────────────────────┐
│ Layer 2:  LLM-driven phases (sub-agent prompts)             │
│   lnx/prompts/*.md                                          │
│   - classify_opportunities.md                               │
│   - classify_connections.md                                 │
│   - research_companies.md                                   │
│   - verify_strict.md                                        │
│   - chrome_fallback.md                                      │
│   - enrich_summaries.md                                     │
│   Templates with {batch_path}/{output_path}/{victor_profile} │
│   placeholders. Substituted by lnx/pipeline/batch.py.       │
└─────────────────────────────────────────────────────────────┘
                          ▲
                          │ load_template()
                          │
┌─────────────────────────────────────────────────────────────┐
│ Layer 1:  Deterministic Python                              │
│   lnx/api/        — Voyager client                          │
│   lnx/auth.py     — credential store                        │
│   lnx/browser/    — JS snippets for Chrome MCP              │
│   lnx/pipeline/   — extract / batch / merge / score / report │
│   lnx/refresh.py  — top-level orchestrator                  │
│   lnx/cli.py      — argparse CLI                            │
│   Same input → same output. Tested in tests/.               │
└─────────────────────────────────────────────────────────────┘
```

The phase boundaries are JSON files. Layer-1 reads/writes them; Layer-2 (sub-agents) reads/writes them. No in-memory handoff means everything is debuggable, resumable, and parallelizable.

## Phase execution model

`lnx refresh` runs five phases. Phases 1 and 5 are deterministic Python and run inline. Phases 2, 3, 4 are LLM-driven and follow this dance:

1. The orchestrator splits its input into N chunks and writes them as `phaseN/batch_NNN/input.json`.
2. For each chunk it substitutes `{batch_path}` / `{output_path}` / `{victor_profile}` into the matching prompt template and writes `phaseN/batch_NNN/prompt.md`.
3. The orchestrator prints `PHASE N NEEDS AGENTS — M batches prepared` and exits.
4. The user's Claude session sees the marker, dispatches one Task sub-agent per `prompt.md`, and waits for them to write `output.json` next to each prompt.
5. `lnx pipeline merge N` (or the next `lnx refresh --phase=N+1` invocation) collects every batch output into `phaseN_merged.json`.

Idempotency: re-running an agent on the same batch overwrites its `output.json`. Re-running `merge` is safe.

## Data flow

```
LinkedIn Voyager API
      │
      ▼ Phase 1 (lnx/pipeline/extract.py)
invitations.json, network.json, conversations.json, starred.json
      │
      ▼ Phase 2 (sub-agents)        ▼ Phase 3 (sub-agents)
phase2/batch_*/output.json          phase3/batch_*/output.json
      │                                   │
      ▼ merge                              ▼ merge
phase2_merged.json (opportunities)   phase3_merged.json (useful contacts)
      │                                   │
      └────────────────┬──────────────────┘
                       │
                       ▼ Phase 4 (sub-agents)
                phase4/batch_*/output.json
                       │
                       ▼ merge
                phase4_merged.json (companies)
                       │
                       ▼ Phase 5 (lnx/pipeline/score.py + report.py)
      OPPORTUNITIES_TABLE.md, SHORTLIST.md, SALARY_TRENDS.md,
      COMPANIES.md, CONTACTS.md
```

## How to add a new endpoint

1. Add a URL builder to `lnx/api/endpoints.py`. If it's a GraphQL endpoint, also add the queryId constant.
2. Add a method to `LinkedInClient` in `lnx/api/client.py` that uses the URL builder. If the response is normalized JSON, use `lnx/api/normalize.py` helpers (`build_index`, `resolve`, `target_profile`).
3. Add an endpoint section to `references/endpoints.md` with method + URL + parameters + response shape + worked example. If you discovered a new quirk, add it to the Gotchas catalog with a stable name (e.g. `Q-NEW-QUIRK-NAME`) and reference that name in the code comment.
4. Add a test to `tests/test_endpoints.py` for the URL builder. If response parsing is non-trivial, add a fixture-based test to `tests/test_normalize.py`.
5. (Optional) Wire the endpoint into the CLI as a `lnx fetch <thing>` subcommand in `lnx/cli.py`.

## How to add a new pipeline phase

1. Create a prompt template at `lnx/prompts/<phase_name>.md` with the input/output JSON shape, validation rules, and `{batch_path}` / `{output_path}` placeholders.
2. Add a JSON schema at `lnx/schemas/<phase_name>.schema.json` that the agent's output must conform to.
3. Add a phase function to `lnx/refresh.py` that reads the upstream merged dataset and calls `batch_mod.write_batches(template=<phase_name>, ...)`.
4. Wire the phase number into `_parse_phases()` and the main flow in `lnx/refresh.py`.
5. Update `skills/linkedin-toolkit/SKILL.md` to mention the new phase.
6. Update `CHANGELOG.md` with the new phase + new schema version.

## How to change scoring

1. Edit `lnx/config/scoring.json` — weights, comp tiers, status multipliers, recency decay window, shortlist cutoffs.
2. Update `tests/test_score.py` if you changed the algorithm shape (not just weights). Bump scoring version in `_version`.
3. Re-run `lnx pipeline score` against existing merged datasets — no extraction needed.
4. Note the change in `CHANGELOG.md`.

## How to add a curated company tier

Edit `lnx/config/tier_overrides.json`. The match is case-insensitive on the canonical name (after `lnx/pipeline/score.py:canonical_name()` normalization, which strips legal suffixes and parentheticals — `"Foo Inc"`, `"Foo Labs"`, `"Foo (formerly Bar)"` all collapse to `"Foo"`). For variants the mechanical normalizer doesn't catch (e.g. `"Sui"` vs `"Mysten Labs"`), trust the Phase 2 sub-agent — `lnx/prompts/classify_opportunities.md` instructs it to canonicalize variants per the prompt's "merge variants" rule. The toolkit does NOT keep a hand-curated alias table any more; that belongs to the agent.

## Testing philosophy

Tests cover the deterministic parts: encoding, URL builders, normalization, scoring, dedup, report generation. They do NOT make live API calls and do NOT exercise sub-agents. Run with:

```bash
uv venv && . .venv/bin/activate && uv pip install -e ".[dev]"
pytest tests/ -q
```

Sub-agent prompts are exercised by running the actual pipeline against real LinkedIn data; there's no automated test for "does the LLM produce sensible output" — that's covered by JSON schema validation at phase boundaries plus user review of the merged dataset.

## Security boundary

The toolkit handles two kinds of credentials:

- **`li_at`** (HttpOnly) — only readable from DevTools or via `chrome.cookies.getAll()` (Chrome extension privilege). Stored at `~/.config/lnx/credentials.json` (chmod 0600) when the user runs `lnx auth set`.
- **`JSESSIONID`** — readable from `document.cookie`. Same storage when `lnx auth set` is used.

The browser-mode workflows never need either value: `credentials: 'include'` attaches `li_at` automatically, and `JSESSIONID` is read fresh from `document.cookie` per call.

The CLI never logs credential values. `lnx auth status` prints sanitized presence flags only.

### Known limitation: cookies in `curl` argv

`LinkedInClient._curl` (`lnx/api/client.py`) builds the curl command by passing
the cookie jar as the `-b` argument (`-b 'li_at=...; JSESSIONID="..."'`). On
multi-user systems anyone can read the full argv via `ps -ef` for the duration
of the request — both cookies are exposed.

For solo-laptop and single-user-VM deployments this is acceptable (the only
process owner is you). For shared hosts it is a credential leak; treat the
toolkit as not yet hardened for that scenario.

Mitigations to consider if this matters:
- Switch to `curl -K /dev/stdin` and pipe the cookie config in via stdin (curl
  reads it before fork+exec, so it never lands in argv).
- Replace the curl subprocess with `urllib.request` or `requests` (pure-Python
  request, no subprocess at all).

Both options change the TLS fingerprint relative to system curl, which was the
original reason for the subprocess approach (`requests` once tripped LinkedIn's
edge in our testing). If a future LinkedIn change makes that no longer matter,
swapping in `requests` is the simplest fix.
