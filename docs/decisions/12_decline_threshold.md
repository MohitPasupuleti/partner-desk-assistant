# Decision 12 — Decline threshold

**Owner:** Nitya
**Requirement:** R6 (provisional; confirm against project brief)
**Pipeline link:** To be confirmed
**Status:** Draft — owner decision pending

## 1. Question

When should the assistant decline to answer rather than risk returning an unsupported contractual clause?

A wrong decline costs the user time because a valid clause may be missed. A false clause damages trust because the assistant presents unsupported contractual information.

## 2. Proposed requirement

The assistant must decline when it cannot establish a valid, relevant and verifiable evidence path for answering the user's question.

It must not return an unsupported contractual clause when:
- The agreement identifier is invalid or unresolved.
- Evidence retrieval cannot establish usable evidence.
- Privacy masking fails.
- No relevant quotation can be verified against the original source.
- The request requires manual review because the evidence is ambiguous or contradictory.

A successful answer must pass the applicable evidence, privacy and quotation checks before being returned.

A safe decline must not contain unsupported contractual claims or citations.

## 3. Implementation evidence

The current Flow and Safety implementation provides the following controls:

- `src/flow.py` — coordinates the LangGraph flow and routes failure cases to safe decline or operational failure handling.
- `tests/test_flow.py` — tests safe declines for invalid agreement IDs, unresolved evidence and masking failures.
- `src/mask.py` — implements local privacy masking.
- `src/acceptance_test.py` — contains masking acceptance checks.
- `docs/flow_graph.md` — documents the flow and its safety routes.
- `docs/decisions/08_quote_verification.md` — documents quotation verification and retry behaviour.

## 4. Evaluation evidence

The baseline in `docs/EVAL_LOG.md` records:

- 39 questions: 27 answerable and 12 expected declines.
- Right clause: 0/27.
- False clause: 1/12.
- Quotes found: 2/2.
- Of 37 declines, 11 were correct and 26 missed an available clause.

This baseline shows that avoiding false clauses is not enough. The assistant must also avoid unnecessary declines when usable evidence exists.

No later golden-set result is currently recorded in the evaluation log. Therefore, the effect of the current Flow and Safety changes on the decline rate has not yet been established.

## 5. Decision and rationale

**Owner to complete:**

Record the decline threshold you choose, why you chose it, and how you balance the cost of a wrong decline against the cost of a false clause.

## 6. Trade-offs and limitations

- A conservative decline policy reduces the risk of unsupported contractual answers but may reject answerable questions.
- A less conservative policy may answer more questions but increases the risk of false clauses.
- Unit and flow tests establish behaviour for tested failure cases; they do not establish golden-set performance.
- The final threshold should be evaluated against both right-clause and false-clause measurements.

## 7. Evidence still required

- Later golden-set evaluation and comparison against the baseline.
- Evidence that the change is larger than the evaluation noise.
- Confirmation of the exact R6 wording and pipeline link from the project brief.
- Owner's final decision and rationale.

## 8. Final status

**Pending owner decision and evaluation evidence.**
