# Classify network connections into useful contacts

You are reading a batch of the user's 1st-degree LinkedIn connections (with
their full profile data) and producing a structured "useful contact" record
per profile. The user is **{victor_profile}**.

## Inputs

* Batch JSON file: `{batch_path}` — array of profile records (from
  `lnx fetch profile` / profile_cache)
* Output JSON file: `{output_path}` — write the array of contact records here

## What to produce — one record per connection

```jsonc
{
  "publicId": "alice-doe-12345",
  "name": "Alice Doe",
  "headline": "Senior Engineer at Foo",
  "profileUrn": "urn:li:fsd_profile:...",

  "category": "useful_peer | internal_recruiter | external_recruiter | founder | investor | dead_lead | low_signal",
  "current_company": "Foo Corp",
  "current_title": "Senior Engineer",
  "current_company_tier": 0,   // 1..5; uses curated tier list
  "internal_at_notable": "Foo Corp",  // null if not at a notable protocol
  "expertise_tags": ["solidity", "mev", "auditor", "founder", "rust", "cosmwasm"],

  "fit_score_0_10": 8,
  "outbound_pathway": "<1 sentence: 'Cold message about <role>; mention <shared connection>' or null if no path>",

  "notes": "<1-2 sentences explaining the score and category. Be specific.>"
}
```

## Rules

1. **`category: useful_peer`** — engineers, auditors, researchers in your domain. Worth keeping.
2. **`category: internal_recruiter`** — works at a real company, has "Talent" / "TA" / "Recruiter" in title.
3. **`category: external_recruiter`** — agency name in `currentCompany`. Score based on agency reputation.
4. **`category: founder | investor`** — CEO, founder, partner at a fund.
5. **`category: dead_lead`** — at a defunct company (see `dead_drop.json`).
6. **`category: low_signal`** — no useful signal. Recruiter spam from random firms, MLM-style outreach, etc.
7. **`internal_at_notable`** — set to the company name if `current_company_tier >= 3`. This is a pathway for cold outbound — surfaces opportunities at companies that haven't pitched the user yet.
8. **`fit_score_0_10`** — gut feel of how useful this contact is to the user. A senior eng at Paradigm = 9. A connection-spam recruiter = 1.

## Validation

After writing, validate against `schemas/useful_contact.schema.json`. Flag failures in `_validation_errors` rather than dropping records.
