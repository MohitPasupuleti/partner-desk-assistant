# Decision 08 — Quote Verification and Retry Limit

## 1. Question, owner, kind and status

- **Question:** What checks a draft before it leaves, and how many tries does the flow get?
- **Owner:** Flow and Safety Owner
- **Kind:** Measure it
- **Status:** Implemented; quotation retry and register-warning integration completed; targeted tests passed. Exact passage and instrument binding in final Flow verification remains under review. Full golden-set evaluation remains pending.

## 2. Why it matters to the desk

The assistant must not return a contract quotation unless the quoted words can be found in the agreement file named in the citation.

A quotation that is inaccurate, paraphrased, or attributed to the wrong file can mislead the Partner Desk and damage trust. Therefore, quote verification must happen in code before an answer is returned. If verification fails, the flow must not release the unverified answer.

The flow must also distinguish between a genuine absence of relevant evidence and a quotation that cannot be verified. The latter requires operational review rather than being counted as a legitimate contractual decline.

## 3. Options and their costs

### Option A — Validate only the reply structure

Check that the response contains an answer and a citation, and that the quote meets the required word-count range.

- **Benefit:** Simple and fast.
- **Cost:** Does not prove that the quotation actually exists in the cited agreement.

### Option B — Independently verify the quotation, with a maximum of two attempts

Check the selected quotation against the original source text using the quote-verification function.

If verification fails, exclude the rejected quotation and attempt to select a different eligible quotation. Equivalent quotations must also be excluded to prevent repeated selection of effectively identical evidence.

If verification still fails or no alternative candidate is available after a verification failure, raise an operational error rather than treating the failure as a genuine contractual decline.

- **Benefit:** Adds source-level verification, supports alternative quotation selection, and distinguishes verification failures from ordinary declines.
- **Cost:** Adds verification work and can prevent an answer from being returned when no candidate can be verified.

## 4. Sources read

- `C2_W13_Build4_Project_Brief.pdf`, pages 10–12: Decision 08, requirement R7, and the quote-matching rules.
- `src/accept.py`: quote normalization and verification logic.
- `src/extractive.py`: quote selection, rejected-quotation exclusion, and retrieval of original source text.
- `src/flow.py`: LangGraph integration, retry limit, operational-error handling, register discrepancy warning, graph reuse, and safe public response.
- `src/run.py`: R3 evidence, masking, register discrepancy and answer construction.
- `tests/test_flow.py`: tests for successful verification, alternative quotation selection, exhausted retries, missing source passages, and operational failures.
- `tests/test_extractive.py`: tests for quotation selection and rejection of duplicate or equivalent candidates.

## 5. What was tested

The implementation was tested with:

- Successful verification of a quotation found in the cited source.
- Rejection of a quotation that fails source verification.
- Selection and verification of an alternative quotation.
- Exclusion of previously rejected quotations from subsequent attempts.
- Prevention of equivalent quotations being selected across retry attempts.
- Exhausted verification retries raising an operational error when no alternative candidate exists.
- Genuine absence of relevant evidence remaining a normal decline.
- Missing source passages raising a source-integrity operational error.
- Evidence retrieval failure raising an operational error.
- Safe declines for invalid agreement IDs, unresolved evidence, and masking failures.
- Graph compilation and reuse.
- Public response validation to ensure exactly three fields: `route`, `answer`, and `citations`.

The LangGraph answer construction also preserves the register discrepancy warning when `context.register_differs` is true. The original citation object remains unchanged.

**Latest targeted test result:** 18 passed, 2 skipped, and 6 subtests passed across `tests/test_flow.py` and `tests/test_extractive.py`.

The two skipped tests require the local index, which was unavailable in the test environment.

**Earlier full test-suite result:** 1 failed, 353 passed, 18 skipped, and 85 subtests passed. The failure was in `tests/test_check_golden.py::CommandLine::test_a_complete_set_exits_with_zero`, involving the clean corpus copy of `doc_5288.txt` or its line map.

A subsequent review confirmed that the Windows golden checker issue is resolved when combined with the latest dev changes. The corpus rebuild is not considered necessary for this particular failure. The complete suite should still be rerun after the remaining integration work.

**Flow integration commit:** `5f11b0e` — Fix LangGraph quotation verification and register warning.

**Quotation retry implementation:** Mohit's PR #14, merged into the branch before the current integration work.

## 6. Choice, rationale, trade-off and change trigger

**Choice:** Option B — independently verify quotations and allow a maximum of two selection attempts.

The selector checks candidate quotations against eligible passages, including their source chunk metadata and line ranges. The final Flow verification uses `verify_quote()` against the original source text and checks the cited filename.

However, the final verification does not independently bind the quotation to the exact selected chunk, instrument and passage line range. This limitation has been identified for review and must not be treated as a completed end-to-end verification guarantee.

The retry mechanism excludes previously rejected quotations and equivalent quotations from subsequent selection attempts. This prevents the deterministic selector from repeatedly returning the same rejected evidence.

Only a verified quotation is passed to reply validation.

The flow distinguishes between these outcomes:

1. **No relevant quotation found initially:** Return a genuine decline with reason `no_verified_relevant_quote`.
2. **Quotation fails verification and an alternative exists:** Attempt to select and verify the alternative.
3. **Quotation fails verification and no alternative exists:** Raise `FlowOperationalError("quote_verification_failed")`, requiring operational/manual review.