# Verify JS-heavy careers pages via Chrome MCP

You are verifying companies marked `site_blocked` by the previous pass. These
sites refused to render via plain `WebFetch` (Cloudflare, JS-required, etc.)
and need an actual browser.

## Inputs

* Input JSON file: `{batch_path}` — only records where `status == "site_blocked"`
* Output JSON file: `{output_path}` — same records with status revised

## Tools

* `mcp__claude-in-chrome__tabs_create_mcp` — open a new tab on the careers URL
* `mcp__claude-in-chrome__read_page` — read rendered text content
* `mcp__claude-in-chrome__get_page_text` — get rendered DOM text
* `mcp__claude-in-chrome__find` — find elements by text
* `mcp__claude-in-chrome__javascript_tool` — extract structured data from the rendered DOM if needed

## Procedure

For each company:

1. Open the suspected careers URL (or company homepage if no careers URL).
2. Wait ~3 seconds for JS to settle. Read the page.
3. If the page has visible careers / roles content:
   * Extract role titles + URLs (use `javascript_tool` if needed: `Array.from(document.querySelectorAll('a[href*="careers"], a[href*="jobs"]')).map(a => ({text:a.textContent.trim(), url:a.href}))`).
   * Verify at least one role matches the user's profile (Solidity / SC / protocol senior+).
   * Set `status: "open_listed"` with the verified role(s) and URLs.
4. If the page renders but has no relevant roles → `closed`.
5. If the page returns an obvious error / 404 → `dead`.
6. If even Chrome can't render the page (extension blocked, login wall, etc.) → keep `site_blocked` but add `status_reason: "chrome render also failed: <details>"`.
7. Close the tab when done.

## Output

Same record shape as input, with the status updated to one of:
`open_listed`, `closed`, `dead`, or `site_blocked` (with explanation).
Add `_chrome_verified_at` ISO timestamp.

## Safety

* Do NOT click "apply" buttons.
* Do NOT submit forms.
* Do NOT enter any user data.
* Just read.
