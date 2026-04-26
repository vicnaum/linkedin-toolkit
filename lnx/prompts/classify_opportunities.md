# Classify recruiter pitches into structured opportunities

You are reading a batch of LinkedIn inbox conversations and producing a single
structured opportunity record per conversation. The user is **{victor_profile}**
— treat ambiguous fields from their perspective.

## Inputs

* Batch JSON file: `{batch_path}` — array of `{conversation, sender_profile}` pairs
* Output JSON file: `{output_path}` — write the array of opportunity records here

## What to produce — one record per conversation

```jsonc
{
  "conversation_urn": "<from input>",
  "person": {
    "name": "...",
    "headline": "...",
    "type": "internal_recruiter | external_recruiter | freelance_headhunter | founder | engineer | unknown",
    "employer": "<company name as best-guessable>",
    "is_internal_hire": true,    // true if recruiter works at the hiring company
    "agency": "<agency name if external_recruiter; else null>"
  },
  "opportunity": {
    "company": "<canonical name; collapse common variants>",
    "company_known_score": 0,    // 1=unknown..5=top-tier (Coinbase/Paradigm/etc.)
    "role_title": "Senior Solidity Engineer",
    "role_seniority": "junior | mid | senior | staff | principal | head | unknown",
    "role_remote": "remote | hybrid | onsite | unknown",
    "role_location": "...",
    "comp_base_min_usd": 250000, // null if not stated
    "comp_base_max_usd": 250000,
    "comp_currency": "USD",      // or original currency
    "equity_or_tokens": true,
    "comp_notes": "<free text — bonuses, vesting, ranges>"
  },
  "score": {
    "tier": "S | A | B | C | D",
    "fit_score_0_10": 9,         // gut feel from victor's perspective
    "act_now_score_0_10": 8,
    "gut_feel": "<1-2 sentences. Honest. Roast spammers; praise real ones.>"
  },
  "messages": {
    "first_at": 1745099000000,
    "last_at":  1745200000000,
    "victor_replied": false,
    "raw_recruiter_message_excerpt": "<first 200 chars of opening pitch>"
  }
}
```

## Rules

1. **Honest gut-feel.** The user wants real signal. Recruiters spamming "exciting opportunity" with no detail get a 1-3. Real opportunities with identifiable companies, comp ranges, and concrete roles get 7-10.
2. **Canonical company names.** Merge variants ("Mysten Labs" / "Mysten Labs (Sui)" → "Mysten Labs"). Strip "Inc.", "Labs" only when redundant.
3. **External vs internal.** If the recruiter's `currentCompany` matches the agency list (substring match), they are external. Otherwise internal.
4. **Compensation parsing.** Handle `$300k`, `$200-300k`, `up to $500k`, `240 PLN/h`, `~250k base + tokens`. If only equity is mentioned without base, set base to null and `equity_or_tokens: true`.
5. **Tier mapping.**
   * S = top-of-market money + top-tier company + senior+ seniority
   * A = top-tier company OR top-of-market money
   * B = solid company, decent money
   * C = okay
   * D = spam / agency-only / nothing concrete
6. **`act_now_score_0_10`** ranks responsiveness urgency: how quickly should the user reply? S-tier with senior role = 9; cold spam = 1.

## Validation

After writing, validate against `schemas/opportunity.schema.json`. Any record that fails validation should be flagged in a `_validation_errors` array at the end of the output file rather than dropped silently.
