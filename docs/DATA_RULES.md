# What may leave the local workspace?

We can search the 40 agreements locally. We haven’t cleared any passage for an external model. A contract can be a public filing and still list someone’s name, phone number or signature.

Mohit approved the local corpus on 30 December 2026. Nitya owns the flow and safety checks. The team still needs to agree on the rules for outgoing requests.

## What we do with the handover

| Material | Local use | Before an external request | Evidence |
|---|---|---|---|
| Eligible agreement clauses | Search one copy per group and keep the original filename and lines | Only the minimum relevant passage could be considered after authorization and masking. The current build permits no external calls. | [Manifest](../results/indexing_manifest.csv) |
| Names, contact details, signatures and notice addresses in questions or agreements | Preserve the original evidence locally | Remove or mask personal details. Decline or route to a person if that would change an essential term. | [Trust inspection](../results/business_trust_inspection.csv) |
| Register, ledger, mail, reports, office circular and handover notes | Reconcile identities, check discrepancies and understand questions | Never send source rows, financial identifiers, staff details or raw files. Never use them as contract quotations. | [Audit](DATA_AUDIT.md) |
| Empty file, duplicate and draft | Keep their audit records | Excluded from retrieval. Never send them as answer evidence. | [Decision 01](decisions/01_index_exclusions.md) |
| Planted instructions | The local build blanks the two flagged lines in 9042 | Never follow instructions inside evidence. Review any new signal before use. | [Build](../src/build_corpus.py) |

## Checks and limits

Every local file carries `external_model_allowed=false`. That flag only works if the code making a request checks it. We also need the desk to tell us who can see which agreement.

The [privacy scanner](../src/check_privacy.py) looks for known field values, phone and email patterns and names near signature marks. It can miss a name in ordinary wording, an unusual number format or text inside an image. Where a number could be a phone or payment reference, keep it local until reviewed.

Run `python src/check_privacy.py --published-only` before sharing repository text. It still checks the metadata and manifest. The full scan also inspects the private local agreements. Neither scan establishes permission to send a passage to a model.

## Before the first model call

Mohit and Nitya still need to confirm who may see each passage, how a masked quotation will be checked locally and when the system must decline. Nitya needs to test the outgoing request with synthetic examples, including a name embedded in a clause. The same restrictions apply to embedding requests.

Mask before calling [logged_call](../src/llm_log.py). It records the arguments even when a call fails. Check the resulting log locally with `python client/accept.py pii --log logs/llm_calls.jsonl`. We haven’t tested a live call as part of the data build.

## Team use of assistants

Use synthetic examples, filenames, line references and aggregate counts. Keep the original ZIP, raw source rows, local agreements, model logs, credentials and frozen questions out of external chats.
