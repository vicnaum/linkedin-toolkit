# Verify careers-page claims (strict re-check)

You are doing a strict second-pass verification of the company records produced
by `research_companies.md`. Goal: kill any unverifiable `open_listed` claim
before the data lands in the user's reports.

## Inputs

* Input JSON file: `{batch_path}` — companies output by the first-pass research
* Output JSON file: `{output_path}` — same shape, with stricter status values

## Rules

1. For every record where `status == "open_listed"`:
   * Confirm the `careers_url` actually loads (HTTP 200) via `WebFetch`.
   * Confirm at least one entry in `open_roles` actually exists at the listed `url`. Any 404 / mismatch → demote to `open_other` or `closed`.
   * If `verified: false` for any role, demote it.
2. For every record where `status == "open_other"`:
   * Confirm the careers page exists; if 404, demote to `dead`.
3. For `stealth_or_no_site`:
   * Re-search briefly. If you find a careers page now, upgrade.
4. For `site_blocked`:
   * Skip — these are handled by `chrome_fallback.md`.
5. For `dead`:
   * Confirm: try the homepage. If it 404s or redirects to a competitor / acquirer, keep `dead`. Otherwise demote to `stealth_or_no_site`.

## Output

Same record shape as input, with possibly-changed `status`, `status_reason`,
and `open_roles` (failed roles removed). Add a `_strict_verified_at` ISO
timestamp. Do NOT modify other fields.

## Hard constraint

**Every surviving `open_listed` must have at least one `open_roles[i]` with `verified: true` AND a URL that resolved during this check.** No exceptions.
