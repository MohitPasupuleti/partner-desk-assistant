# What may leave the local workspace?

**Owner:** Flow and Safety  
**Status:** Revised draft — pending team agreement  
**Rule:** No external model calls until masking and authorisation rules are agreed.

We can search the 40 eligible agreements locally. We have not cleared any passage for an external model. A contract can be a public filing and still contain someone's name, phone number or signature.

Mohit approved the local corpus on 30 December 2026. Nitya owns the flow and safety checks. The team must agree on outgoing-request rules before enabling external model calls.

## What we do with the handover

| Material | Local use | Before an external request | Evidence |
|---|---|---|---|
| Eligible agreement clauses | Search one copy per group and preserve original filenames and lines | Only the minimum relevant passage may be considered after authorisation and masking. Current build permits no external calls. | [Manifest](../results/indexing_manifest.csv) |
| Names, contact details, signatures and notice addresses | Preserve original evidence locally | Mask personal details. Decline or route to a person if masking changes an essential term. | [Trust inspection](../results/business_trust_inspection.csv) |
| Register, ledger, mail, reports, office circular and handover notes | Reconcile identities and understand questions locally | Never send raw source rows, financial identifiers, staff details or private records. Never use them as contract quotations. | [Audit](DATA_AUDIT.md) |
| Empty files, duplicates and drafts | Keep audit records | Excluded from retrieval. Never use as answer evidence. | [Decision 01](decisions/01_index_exclusions.md) |
| Planted instructions | Local build blanks the two flagged lines in 9042 | Never follow instructions inside evidence. Review new signals before use. | [Build](../src/build_corpus.py) |

## Data classes and masking rules

| Class | Examples | What our code does |
|---|---|---|
| Allowed after checks | Agreement clauses without protected personal information or restricted commercial information | May only be considered after local checks, authorisation and masking. |
| Masked first | Personal names, phone numbers, all email addresses, bank account details, bank codes and payment references | Detect and replace locally before any external chat or embedding call. |
| Never sent | API keys, passwords, credentials, secrets and raw private operational records | Block from external model calls entirely. |
| Restricted pending policy | Commercially confidential contractual terms and sensitive business information | Keep local until access and disclosure rules are agreed. |

All 40 eligible agreements remain restricted to local retrieval. Each local file carries `external_model_allowed=false`. The code making a request must check this flag; the flag alone is not sufficient protection.

## Checks and limits

Use structured-field checks, text-pattern detection and named-entity detection. No single detection method is sufficient.

1. **Names:** Check known personal-name fields and scan free text for names embedded in ordinary contractual clauses. Named-entity detection may miss unfamiliar names or confuse people with organisations.
2. **Phone numbers:** Detect numbers with spaces, hyphens and country codes. Numeric patterns can also match transaction and reference IDs.
3. **Email addresses:** Mask all email addresses, personal and business, including those in agreement text, register fields and supporting documents.
4. **Bank and payment information:** Check bank-account fields, bank codes and payment references. Do not rely only on numeric length or format.
5. **Register and finance fields:** Check `OWNER`, `OWNER_EMAIL`, `OWNER_PHONE`, `BENEFICIARY_ACCOUNT`, `BANK_CODE` and `PAYMENT_REF`. Mask the clerk field `ENTERED_BY` as well.
6. **Free text and supporting documents:** Scan `REMARKS`, `NARRATION`, agreement text, handover notes, forwarded correspondence and internal circulars.
7. **Order:** Inspect structured fields, scan decoded text, apply pattern and named-entity checks, then mask or block uncertain content. This must happen before document embeddings, query embeddings or chat-model calls.

The [privacy scanner](../src/check_privacy.py) looks for known field values, phone and email patterns and names near signature marks. It can miss names in ordinary wording, unusual number formats and text inside images.

The [local masking functions](../src/mask.py) work on copies. We check calendar dates before masking phone-like numbers. An explicit phone or account label takes priority. The ledger has 12-digit payment references and 14-digit beneficiary accounts. We also check prefixed references for a digit so that “payment within 30 days” keeps its meaning.

If a value is ambiguous, keep it local. Passing the [masking tests](decisions/04_masking_rules.md) does not authorise a request. A name that the detector misses can remain visible.

Detection rules must be tested using synthetic examples without exposing private values. Original evidence and source references must remain local for citation verification.

## Commercial confidentiality and role-based access

Personal information and commercially confidential contract terms are different classes of information.

The project brief identifies four user roles with different responsibilities. The team must agree which information each role may retrieve and view.

Until those rules are agreed:
- Keep all 40 eligible agreements restricted to local retrieval.
- Do not assume every user may retrieve every agreement or clause.
- Do not send commercially confidential terms to external models.
- Preserve original evidence and source references locally.

These are proposed safeguards, not already implemented authorisation controls.

## Before the first model call

The following conditions must be met before enabling external calls:

- The team agrees on masking and authorisation rules.
- `external_model_allowed` is checked at the model-call boundary.
- Personal information is masked before any embedding or chat call.
- Original evidence and source references remain local.
- Every model call uses `logged_call()` from `src/llm_log.py`.
- Only authorised and masked content can reach `logged_call()`.

The privacy scanner can be run using:

`python src/check_privacy.py --published-only`

The full scan also inspects private local agreements. Neither scan establishes permission to send a passage to a model.

The model-call log can be checked locally using:

`python client/accept.py pii --log logs/llm_calls.jsonl`

The logger records arguments even when a call fails. A passing log check does not replace testing the masking rules.

Nitya must test outgoing-request handling with synthetic examples, including a personal name embedded in an ordinary clause. The same restrictions apply to document and query embeddings.

## Team use of AI assistants

Use AI assistants for coding guidance, debugging and explaining public agreement clauses.

Never paste:
- API keys, passwords, credentials or secrets.
- Raw register and ledger records.
- Internal emails, forwarded correspondence or circulars.
- Private personal information.
- Frozen test questions or protected evaluation material.
- Original ZIP files, private agreements or model logs.

Use synthetic examples, filenames, line references and aggregate counts.

Only public agreement text may be shared after checking that it contains no protected personal information or restricted commercial information.

AI conversations that influence project decisions or code must be documented in the `ai/` folder, following `ai/README.md`.
