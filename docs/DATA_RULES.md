# Data rules: what may leave our code

**Owner:** Flow and Safety  
**Status:** Revised draft — pending team agreement  
**Rule:** These data rules must be agreed by the team before any external model call is enabled.

Counsel's rule in the handover is that names, phone numbers and bank details of the desk's people and its partners' people must not go to any outside model. The code must enforce this rule locally, before any chat or embedding call.

The current project restriction also remains in force: all 40 eligible agreements are restricted to local retrieval. Do not enable external model calls until the team has agreed on masking and authorisation rules.

| Class | Examples in this pack | Where it appears | What our code does | Where in code |
|---|---|---|---|---|
| Allowed after checks | Agreement clauses and contractual terms that contain no protected personal information and are approved for external processing | Public agreement text | May be sent only after local checks, authorisation and masking | Model-call boundary |
| Masked first | Personal names, phone numbers, email addresses, bank account details, bank codes and payment references | Agreement text, register fields, finance records, metadata and free-text fields | Detect and replace locally before any external chat or embedding call | `src/mask.py` |
| Never sent | API keys, passwords, credentials, secrets and raw private operational records | Environment files, register, ledger, internal emails and circulars | Block from external model calls; masking alone is not sufficient | Model-call boundary |
| Restricted pending policy | Commercially confidential contractual terms and other sensitive business information | Agreement clauses and supporting documents | Keep local until the team defines what may be accessed and sent for each role | Local retrieval and authorisation boundary |

## How we detect it

Use structured-field checks, text-pattern detection and named-entity detection. No single detection method is sufficient.

1. **Names:** Check known personal-name fields and scan free text for personal names, including names embedded in ordinary contractual clauses. Pattern-based detection can miss names. Named-entity detection can also miss unfamiliar names or confuse people with organisations. Uncertain cases must be reviewed locally or blocked from external processing.
2. **Phone numbers:** Detect phone-number patterns, including spaces, hyphens and country codes. Check structured contact fields too. Numeric patterns can also match transaction and reference IDs.
3. **Email addresses:** Mask all email addresses as a precaution, including personal and business email addresses, until the team explicitly agrees otherwise. This includes email addresses in agreement text, register fields and supporting documents.
4. **Bank and payment information:** Check known bank-account fields and detect bank codes and payment references. Do not rely only on numeric length or format because transaction IDs and other references can look similar.
5. **Register and finance fields:** Explicitly check register owner details, including `OWNER`, `OWNER_EMAIL` and `OWNER_PHONE`. Check finance fields such as `BENEFICIARY_ACCOUNT`, `BANK_CODE` and `PAYMENT_REF`.
6. **Free-text fields and supporting documents:** Scan fields such as `REMARKS` and `NARRATION`, as well as agreement text, handover notes, forwarded correspondence and internal circulars. Do not assume free-text content is safe because it is not stored in a named personal-data column.
7. **Order:** Inspect structured fields, scan decoded text, apply pattern and named-entity checks, then mask or block uncertain content. This must happen before document embeddings, query embeddings, or chat-model calls.

Detection rules must be tested against representative examples without exposing private values. Original evidence and source references must remain local for citation verification.

## Commercial confidentiality and role-based access

Personal information and commercially confidential contract terms are different classes of information and must not be treated as the same masking problem.

The project brief identifies four user roles with different responsibilities. The team must discuss and document which information each role may retrieve and view before enabling external model calls.

Until those rules are agreed:
- Keep all 40 eligible agreements restricted to local retrieval.
- Do not assume that a user is authorised to retrieve or view every agreement or clause.
- Do not send commercially confidential terms to an external model.
- Preserve the original evidence and source references locally.

Role-based access and commercial-confidentiality rules are proposed safeguards that require team agreement; they must not be represented as already implemented.

## How we prove it

Every chat-model and embedding-model call must go through `src/llm_log.py` using `logged_call()`.

Masking and authorisation checks must happen before `logged_call()` so that the log records only the authorised, masked content sent to the model.

The acceptance check must pass on the final run log:

`python client/accept.py pii --log logs/llm_calls.jsonl`

A passing log check is evidence about the recorded model calls; it does not replace testing the masking rules themselves.

## Our own use of AI assistants

The team may use AI assistants for coding guidance, debugging and explaining public agreement clauses.

The following must never be pasted into external AI assistants:
- API keys, passwords, credentials or secrets.
- Raw register and ledger records.
- Internal emails, forwarded correspondence and circulars.
- Private personal information, including names, phone numbers and bank details.
- Frozen test questions or other protected evaluation material.

Only public agreement text may be shared, after checking that it does not contain protected personal information or commercially confidential material that the team has restricted.

AI conversations that influence project decisions or code must be documented in the `ai/` folder, following `ai/README.md`.