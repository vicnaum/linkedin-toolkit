# Research companies — initial pass

You are researching a batch of companies that have either pitched the user
through LinkedIn DMs OR where the user has an internal contact. Goal: produce
a per-company record with what they do, what the user would build there, and
the careers-page status.

## Inputs

* Batch JSON file: `{batch_path}` — array of companies (canonical name + any pitched roles + any internal contacts)
* Output JSON file: `{output_path}` — write the array of company records here

## Tools available

* `WebSearch` — broad search for the company's homepage / careers page
* `WebFetch` — fetch a specific URL and extract its content
* (Fallback for JS-heavy sites) — Chrome MCP via `verify_strict.md` after this pass

## What to produce — one record per company

```jsonc
{
  "company": "<canonical name>",
  "tier": 0,                       // 1..5, override-aware
  "homepage": "https://...",
  "careers_url": "https://...",    // verified real URL
  "what_they_do": "<1-2 sentences. Concrete. No marketing fluff.>",
  "what_youd_build": "<1-2 sentences. Specific to user's profile and the role(s) on offer.>",
  "open_roles": [
    { "title": "Senior Solidity Engineer", "url": "https://...", "verified": true }
  ],
  "status": "open_listed | open_other | closed | stealth_or_no_site | site_blocked | dead",
  "status_reason": "<1 sentence justifying the status>",
  "internal_contacts": ["alice-doe-12345"],
  "research_sources": ["https://...", "https://..."]
}
```

## Status definitions (strict)

* **`open_listed`** — exact senior+ Solidity / protocol role on the careers page WITH a verified URL.
* **`open_other`** — has SC / protocol roles, but seniority or title differs from what the user would target.
* **`closed`** — careers page accessible, no relevant role.
* **`stealth_or_no_site`** — no public careers page; recruiter-only outreach.
* **`site_blocked`** — site requires JS render or is Cloudflare-protected; flag for `chrome_fallback.md` retry.
* **`dead`** — defunct, 404, or acquired into another company.

## Critical rules

1. **No fake URLs.** Every `open_listed` claim MUST have a real, verified URL pointing to the role. Do NOT fabricate URLs.
2. **No "active" / "live" / "researching" guesses.** If you can't verify, mark `site_blocked` or `stealth_or_no_site`.
3. **Concrete language.** "Builds an MEV searcher rollup" beats "decentralized blockchain solutions". If you can't extract concrete signal, the company gets `tier: 1`.
4. **Tier source of truth.** Use `lnx/config/tier_overrides.json` for the prestige tier. Default to 1 for unknowns; only bump above 1 if there's strong public signal (top-tier investors, named protocols, recognized founders).

## Validation

After writing, validate against `schemas/company.schema.json`. Flag failures in `_validation_errors`.
