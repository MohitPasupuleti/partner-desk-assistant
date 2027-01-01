# Decision 08 — Quote Verification and Retry Limit

## 1. Question, owner, kind and status

- **Question:** What checks a draft before it leaves, and how many tries does the flow get?
- **Owner:** Flow and Safety Owner
- **Kind:** Measure it
- **Status:** Implemented; targeted tests passed; full-suite corpus issue pending review.

## 2. Why it matters to the desk

The assistant must not return a contract quotation unless the quoted words can be found in the agreement file named in the citation.

A quotation that is inaccurate, paraphrased, or attributed to the wrong file can mislead the Partner Desk and damage trust. Therefore, quote verification must happen in code before an answer is returned. If verification fails, the flow must not release the unverified answer.

## 3. Options and their costs

### Option A — Validate only the reply structure

Check that the response contains an answer and a citation, and that the quote meets the required word-count range.

- **Benefit:** Simple and fast.
- **Cost:** Does not prove that the quotation actually exists in the cited agreement.

### Option B — Independently verify the quotation, with a maximum of two attempts

Check the selected quotation against the original source text using the quote-verification function. If verification fails, repeat the verification process up to the configured limit. If it still fails, raise an operational error rather than release an unverified answer as a legitimate contractual decline.

- **Benefit:** Adds a source-level check before an answer leaves the flow and distinguishes source-integrity failures from ordinary declines.
- **Cost:** Adds verification work and can prevent an answer from being returned when a quotation cannot be verified.

## 4. Sources read

- `C2_W13_Build4_Project_Brief.pdf`, pages 10–12: Decision 08, requirement R7, and the quote-matching rules.
- `src/accept.py`: quote normalization and verification logic.
- `src/extractive.py`: quote selection and retrieval of original source text.
- `src/flow.py`: flow integration, retry limit, operational-error handling, graph reuse, and safe public response.
- `tests/test_flow.py`: tests for successful verification, failed verification, missing source passages, and operational failures.

## 5. What was tested

The implementation was tested with:

- Successful verification of a quotation found in the cited source.
- Failed verification raising an operational error after the configured maximum attempts.
- Missing source passage raising a source-integrity operational error.
- Evidence retrieval failure raising an operational error.
- Safe declines for invalid agreement IDs, unresolved evidence, and masking failures.
- Graph compilation and reuse.
- Public response validation to ensure exactly three fields: `route`, `answer`, and `citations`.

**Latest targeted test result:** 9 tests passed in `tests/test_flow.py`.

**Earlier targeted test result:** 12 tests passed for `tests/test_accept.py` and `tests/test_flow.py`.

**Latest full test-suite result:** 347 passed, 1 failed, 18 skipped, and 85 subtests passed.

The one failure was `tests/test_check_golden.py::CommandLine::test_a_complete_set_exits_with_zero`. The error reports that the clean copy of `doc_5288.txt` or its line map is missing or out of date and asks for `python src/build_corpus.py`. This remains a corpus setup issue for review. The shared corpus was not rebuilt as part of this Flow change.

**Flow implementation commit:** `564b42c` — Improve LangGraph flow safety and evaluation interface.

## 6. Choice, rationale, trade-off and change trigger

**Choice:** Option B — independently verify the quotation and configure a maximum of two attempts.

The flow uses `verify_quote()` to check that the selected quotation exists in the original source text and that the cited file matches the expected file. Only a verified quotation is passed to reply validation.

If verification cannot be completed successfully within the attempt limit, the flow raises `FlowOperationalError("quote_verification_failed")`. Missing or invalid source information is also treated as an operational/source-integrity failure. These failures are kept distinct from legitimate contractual declines.

The retry limit is defined by `MAX_QUOTE_ATTEMPTS = 2`.

The graph is compiled once and reused. The public Flow result exposes only `route`, `answer`, and `citations`; internal evidence and graph state are not included.

**Trade-off:** The extra verification step improves evidence reliability but adds processing and can prevent an answer from being returned. The current retry loop rechecks the selected candidate; because quote selection is deterministic, it does not guarantee a different candidate on the second attempt.

**What would change the decision:** If testing shows that retries repeatedly check the same invalid candidate, I would change the retry mechanism to select an alternative eligible passage and verify that candidate, while retaining a strict retry cap. I would also revisit the limit if golden-set evidence shows that two attempts are insufficient or unnecessarily costly.

## 7. Who contributed and who decided

- **Owner / implementation:** Flow and Safety Owner.
- **Other options considered:** Structural-only validation was considered but does not establish that a quote exists in its cited file.
- **Decision:** Flow and Safety Owner.

## 8. 60-second answer

I chose independent quote verification because the assistant must prove that every quotation exists in the agreement file it cites. Checking only the response structure or quote length is not enough. I integrated the verification function into the LangGraph flow and set a maximum of two attempts. If the quote cannot be verified, the flow raises an operational error instead of returning unsupported evidence as a normal contractual decline. The Flow tests passed, including checks for evidence retrieval failures and missing source passages. The full suite has one separate corpus setup failure involving `doc_5288.txt`, which remains pending review. One limitation is that the current retry checks the selected candidate again rather than guaranteeing a different quote, so I would improve candidate selection if testing shows repeated failures.
