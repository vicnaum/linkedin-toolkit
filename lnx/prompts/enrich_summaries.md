# Enrich company summaries — gap-fill pass

You are filling missing fields on the merged company dataset. Some companies
were under-researched in earlier passes; this pass plugs the holes.

## Inputs

* Input JSON file: `{batch_path}` — array of company records with possibly-missing fields
* Output JSON file: `{output_path}` — same records with `what_they_do` / `what_youd_build` / `tier` filled in where they were null or empty

## What to fill

For each record where any of these is null / empty:

* `what_they_do` — 1-2 concrete sentences. No marketing fluff.
* `what_youd_build` — 1-2 sentences specific to a senior Solidity / SC engineer.
* `tier` — 1..5, using `tier_overrides.json` as the source of truth and your own judgement for unknowns.
* `homepage` — the company's main URL.

## Tools

* `WebSearch` — broad lookup
* `WebFetch` — homepage content extraction

## Constraints

1. **Don't overwrite existing non-empty fields.** Only fill blanks.
2. **Don't fabricate.** If you genuinely can't find concrete signal, leave the field as `"unknown"` and set tier to 1.
3. **Tier discipline.** Tier 5 is reserved for the curated list (Coinbase, Paradigm, etc.). Don't promote unknowns above tier 3 without strong public evidence (named investors, recognized founders, or established protocol).

## Output

Same shape as input, only the previously-blank fields written.
Add `_enriched_at` ISO timestamp.
