# Data rules: what may leave our code

Owner: Flow and Safety. This file must be agreed by the team before the first model call.

Counsel's rule is in the hand-over: names, phone numbers and bank details of the desk's people and its partners' people do not go to any outside model. Turn that rule into something your code enforces.

| Class | Examples in this pack | Where it appears (family, column or part of the text) | What our code does | Where in code |
|---|---|---|---|---|
| Allowed | Public agreement clauses and contractual terms without protected personal information | Public agreement text | May be sent after local checks and masking of protected information | Model-call boundary after local checks |
| Masked first | Personal names, phone numbers, bank account details, personal email addresses (pending policy confirmation) | Agreement text, register, finance records and other metadata where present | Detect and replace protected information locally before any chat or embedding model call | `src/mask.py` |
| Never sent | API keys, passwords, credentials, secrets and raw private records shared for internal desk operations | Environment files, register, ledger, emails and other internal records | Block from external model calls entirely; do not rely only on masking | No external model call |

## How we detect it

We use a combination of structured-field checks and text-pattern detection.

1. **Names:** Check known personal-name fields and identify names in text where possible. Name detection can miss unfamiliar names or mistake organisation names for people.
2. **Phone numbers:** Detect phone-number patterns, including numbers with spaces, hyphens and country codes. A numeric pattern can also match transaction or reference IDs.
3. **Email addresses:** Detect standard email-address patterns. This rule is provisional until the team confirms whether personal emails must be masked.
The team must confirm whether personal email addresses are included in the mandatory masking policy before the first model call.
4. **Bank details:** Check known bank-account fields and relevant account-number patterns. Numeric patterns alone can confuse account numbers with other references.
5. **Order:** Inspect structured fields first, then scan decoded text, and mask before any embedding or chat model call.

Detection rules must be tested against representative examples without exposing private values.

## How we prove it

Every call to a chat model or an embedding model goes through `src/llm_log.py`, which writes what was sent to `logs/llm_calls.jsonl`. `python client/accept.py pii --log logs/llm_calls.jsonl` must pass on the log of your final runs.

## Our own use of AI assistants

The team may use AI assistants for coding guidance, debugging and explaining public agreement clauses.

The following must never be pasted into external AI assistants:
- API keys, passwords or credentials.
- Raw register and ledger records.
- Internal emails and circulars.
- Private personal information, including names, phone numbers and bank details.
- Frozen test questions or other protected evaluation material.

Only public agreement text may be shared, after checking that it does not contain protected personal information.

AI conversations that influence project decisions or code must be documented in the `ai/` folder, following `ai/README.md`. 
