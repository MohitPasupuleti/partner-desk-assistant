# D4: What does masking look for, in what order, and what would it miss?

| | |
|---|---|
| Owner | Nitya, Flow and Safety |
| Kind | Settle |
| Belongs to | Requirement R8, pipeline Link B |
| Status | Local masking tested. Team approval and outgoing request checks pending |

## 1. Why it matters to the desk

The Partner Desk handles agreements and records that may contain personal information such as names, phone numbers, email addresses and bank details. If this information reaches an external AI model without masking, it could expose private information and breach partner trust.

Masking must happen locally before any external chat or embedding model call. The original evidence and source references must remain local for citation verification.

## 2. Options we considered

| Option | What it would cost |
|---|---|
| Mask only structured CSV fields | Easier and faster to implement, but personal information in agreement paragraphs and free-text fields could still leak. |
| Mask structured fields and scan free-text paragraphs and documents | Requires more detection logic and testing, but reduces the risk of private information reaching external models. |

We chose the second option.

## 3. What we read

| Source | What we read or tried there | What we took from it |
|---|---|---|
| `docs/DATA_RULES.md` | Counsel's privacy requirements and reviewer feedback | Names, phone numbers, email addresses and bank details must not reach external models. |
| `docs/DATA_AUDIT.md` | Physical inspection of project files | Agreement, register, finance and supporting document families need privacy checks. |
| `docs/DECISIONS.md` | D4 ownership and responsibility | Flow and Safety owns the masking decision. |
| `src/ingest.py` | CSV headers and file inspection logic | Identified fields such as `OWNER`, `OWNER_EMAIL`, `OWNER_PHONE`, `BENEFICIARY_ACCOUNT`, `BANK_CODE` and `PAYMENT_REF`. |
| Project brief, pages 8–10 | Privacy requirements and pipeline diagram | Email addresses are protected; D4 belongs to Link B. |

## 4. What we tested ourselves

On 1 January 2027 we ran the [local tests](../../README.md#run-the-masking-tests) with spaCy 3.8.21 and en_core_web_sm 3.8.0. The initial implementation had 13 unit tests, and all 13 passed. The 17 synthetic acceptance tests also passed, but separate checks showed that a date and ordinary payment wording still disappeared.

Additional checks identified limitations in detecting unfamiliar names, including examples such as "May Grant" and "Will Price". Named-entity detection is not reliable enough to guarantee that all unknown names are detected.

We added nine regression tests. All 22 unit tests and 17 synthetic acceptance tests now pass. We checked that dates, notice periods, section numbers and agreement IDs survive, while emails in remarks, phone numbers in narration and financial identifiers are masked. We also checked repeated aliases, invisible separators, overlapping matches and a name inside a clause.

The eight alias examples use a list supplied by the tests. The application starts with an empty alias list. In a separate spot check, we substituted ten unfamiliar fictional names into the same notification clause. One full name remained visible. That small check shows why we still need a review step. It cannot estimate performance on new agreements.

These tests used no external model. We have yet to verify the outgoing payload and call log for both chat and embeddings. The client's R8 log check is still pending.

## 5. What we chose, and why

We chose to check structured fields and scan decoded free text before any external model call.

The detection approach combines:

1. Structured-field checks for known personal information.
2. Pattern detection for phone numbers, email addresses and bank/payment information.
3. Named-entity detection to identify personal names in ordinary text.
4. Local review or blocking when detection is uncertain.

All email addresses will be masked as a precaution, following the project brief and reviewer feedback.

Masking must cover document embeddings, query embeddings and retrieved context before any external embedding or chat model call.

The 40 eligible agreements remain restricted to local retrieval until the team agrees on masking and authorisation rules.

### Local privacy review before external model use

All retrieved passages must undergo local privacy review before external model use.

Automated masking is a supporting control, not proof that a passage is safe. Passages with uncertain or undetected personal information must remain local.

Only reviewed, appropriately masked and authorised content may proceed through logged model calls.

Privacy approval does not replace role-based access checks. A passage must pass both privacy and authorisation checks.

**Current restriction:** `external_model_allowed = false` until the team agrees on the policy and the complete outgoing-request safety checks pass.

## 6. What we gave up, and what would change our mind

This approach requires more implementation time and testing.

Name detection may miss unfamiliar names or mistakenly identify organisation names as people. Numeric patterns may confuse bank information with transaction IDs or other references. Pattern detection alone is not enough.

If useful contractual information is repeatedly masked, we will improve detection rules and test them again without weakening the privacy requirements.

Commercially confidential contract terms are a separate issue from personal information. The team must agree how these terms are classified and which of the four user roles may retrieve and view them.

If detection is uncertain, the system must use additional local checks or hold the content from external model calls rather than sending potentially sensitive information unmasked.

## 7. Who

| | Member |
|---|---|
| Whose idea was the option we chose? | Flow and Safety |
| Who argued for another option, and which one? | Not recorded |
| Who decided? | Pending team agreement |
| Who reviewed this record? | Mohit and Shivam provided feedback on `DATA_RULES.md`; D4 review pending |

## 8. The answer in 60 seconds

We chose to check both structured fields and free-text documents for sensitive information. Detection combines structured-field checks, patterns and named-entity detection. We will mask personal names, phone numbers, all email addresses, bank details, bank codes and payment references before any external embedding or chat call. We recognise that detectors can miss names or mistake company names and reference IDs for protected data, so uncertain content must be held for local review. Commercial confidentiality and role-based access need separate team agreement. Until masking and authorisation rules are agreed, all 40 eligible agreements remain restricted to local retrieval.
