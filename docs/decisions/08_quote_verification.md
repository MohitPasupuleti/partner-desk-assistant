# Decision 08 — Quote Verification and Retry Limit

## 1. Question, owner, kind and status

- **Question:** What checks a draft before it leaves, and how many tries does the flow get?
- **Owner:** Flow and Safety Owner
- **Kind:** Measure it
- **Status:** Implemented; test review pending

## 2. Why it matters to the desk

The assistant must not return a contract quotation unless the quoted words can be found in the agreement file named in the citation.

A quotation that is inaccurate, paraphrased, or attributed to the wrong file can mislead the Partner Desk and damage trust. Therefore, quote verification must happen in code before an answer is returned. If verification fails, the flow must not release the unverified answer.

## 3. Options and their costs

### Option A — Validate only the reply structure

Check that the response contains an answer and a citation, and that the quote meets the required word-count range.

- **Benefit:** Simple and fast.
- **Cost:** Does not prove that the quotation actually exists in the cited agreement.

### Option B — Independently verify the quotation, with a maximum of two attempts

Check the selected quotation against the original source text using the quote-verification function. If verification fails, try the verification process again, up to the configured limit. If it still fails, decline safely.

- **Benefit:** Adds a source-level check before an answer leaves the flow.
- **Cost:** Adds verification work and can result in a decline when a quotation cannot be verified.

## 4. Sources read

- `C2_W13_Build4_Project_Brief.pdf`, pages 10–12: Decision 08, requirement R7, and the quote-matching rules.
- `src/accept.py`: quote normalization and verification logic.
- `src/extractive.py`: quote selection and retrieval of original source text.
- `src/flow.py`: flow integration, retry limit, and safe decline handling.
- `tests/test_flow.py`: tests for successful verification, failed verification, and missing source passages.

## 5. What was tested

The implementation was tested with:

- Successful verification of a quotation found in the cited source.
- Failed verification resulting in a safe decline after the configured maximum attempts.
- Missing source passage resulting in a safe decline.

**Targeted test result:** 12 tests passed for `tests/test_accept.py` and `tests/test_flow.py`.

**Full test-suite result:** 346 passed, 1 failed, 18 skipped, and 85 subtests passed.

The one failure was `tests/test_check_golden.py::CommandLine::test_a_complete_set_exits_with_zero`. The error reports that the clean copy of `doc_5288.txt` or its line map is missing or out of date and asks for `python src/build_corpus.py`. This is recorded as a corpus setup issue for review, not presented as a successful test.

**Commit:** To be filled in after the final Git commit.

## 6. Choice, rationale, trade-off and change trigger

**Choice:** Option B — independently verify the quotation and configure a maximum of two attempts.

The flow uses `verify_quote()` to check that the selected quotation exists in the original source text and that the cited file matches the expected file. Only a verified quotation is passed to reply validation. If verification cannot be completed successfully within the attempt limit, the flow returns a safe decline.

The retry limit is defined by `MAX_QUOTE_ATTEMPTS = 2`.

**Trade-off:** The extra verification step improves evidence reliability but adds processing and can cause a decline instead of returning an uncertain answer. The current retry loop rechecks the selected candidate; because quote selection is deterministic, it does not guarantee a different candidate on the second attempt.

**What would change the decision:** If testing shows that retries repeatedly check the same invalid candidate, I would change the retry mechanism to select an alternative eligible passage and verify that candidate, while retaining a strict retry cap. I would also revisit the limit if golden-set evidence shows that two attempts are insufficient or unnecessarily costly.

## 7. Who contributed and who decided

- **Owner / implementation:** Flow and Safety Owner.
- **Other options considered:** Structural-only validation was considered but does not establish that a quote exists in its cited file.
- **Decision:** Flow and Safety Owner.

## 8. 60-second answer

I chose independent quote verification because the assistant must prove that every quotation exists in the agreement file it cites. Checking only the response structure or quote length is not enough. I integrated the verification function into the LangGraph flow and set a maximum of two attempts. If the quote cannot be verified, the flow declines instead of returning unsupported evidence. The targeted tests passed. The full suite has one separate corpus setup failure involving `doc_5288.txt`, which I have documented for review. One limitation is that the current retry checks the selected candidate again rather than guaranteeing a different quote, so I would improve candidate selection if testing shows repeated failures.
