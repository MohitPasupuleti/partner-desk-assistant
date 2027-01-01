# Can we use the same agreement IDs for labelling and retrieval?

Team review draft · 1 January 2027 · Decision 09 is open

I checked the 48 draft questions against the local register and the retrieval rules. For 39 questions, the ID leads to the group we expected. Nine still need a decision. We can label those from the source files while we check the IDs.

## Where the two tools disagree

Kunal's [label preparation script](../../tools/prepare_labels.py) accepts a documented choice of either candidate ID for the disputed pair. Shivam's [retriever](../../src/retrieve.py) returns `needs_review` for both IDs and gives us no passages. Filling in a spreadsheet alone could leave us scoring a mapping issue as a retrieval miss.

## What I suggest we do

| Questions | Evidence | Proposed handling |
|---|---|---|
| G28–G30 | Lines 41 and 43 both point to `doc_3147.txt`. Their dates match the amendment and original agreement respectively. | Check the instrument and period for each question. Record the ID and basis only where the evidence supports the choice. A matching date alone doesn't establish which ID the issuer intended. |
| G37–G39 | Line 10 points to `doc_3617.txt`, but the parties, law and date fit `doc_9159.txt`. | Keep the ID unresolved and request confirmation from the register owner. |
| G43–G45 | Line 18 points to `doc_9159.txt`, but those details fit `doc_3617.txt`. | Review both rows together. Keep the original register unchanged and avoid an automatic swap. |

See the [register checks](../../results/register_consistency.csv) and [data audit](../DATA_AUDIT.md). Line numbers refer to the supplied register.

## What I'd like us to check before we freeze the questions

- **Kunal** — Please label all 48 questions independently using the source files in your own sheet. Leave the nine unresolved IDs blank. Keep the sheet private until both first passes are complete. We can then compare our choices and check the evidence together. For this review, please flag any problems with the mapping rules without posting answers or quotations.
- **Mohit** — Record the evidence for each disputed row in R2. Keep any confirmed corrections separate from the original export.
- **Kunal and Shivam** — Check each proposed ID through the existing retrieval resolver before finalising the golden set. Compare the returned group with the expected group in the evaluation check only. Keep question IDs, expected files and labels out of routing decisions.
- **Shivam and Nitya** — Check that an unresolved ID produces no passages, no fallback search and no quotation. Ask for clarification or route it for review.

If a correction is confirmed, use the same approved ID-to-file mapping in both tools and retest all 48 questions. Keep the evidence for each question in the local mapping review sheet. If confirmation doesn't arrive, agree whether to replace the affected questions before freezing the set. The current merge tool blocks unresolved IDs. Report any partial run separately with its coverage.

Can we agree to keep disputed IDs blocked until we have confirmation and check every retained question before scoring? That includes declines. If the retriever cannot open the right agreement, a decline could get credit for the wrong reason.
