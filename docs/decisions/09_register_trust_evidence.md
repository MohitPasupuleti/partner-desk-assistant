# Evidence for Decision 09: Some register rows are wrong. How far do you trust the register to pick the file for a question?

**Owner decision, 2 January 2027.** I want to verify which agreement applies before relying on a quotation. The earlier mapping measurements below describe the evidence available when we discussed the rule.

| | |
|---|---|
| Decision owner | Mohit Pasupuleti, Data Owner |
| Kind | Argue |
| Belongs to | Pipeline link B, from the brief. The requirement is for the owner to confirm. R2 looks closest |
| Status | Policy chosen by Mohit. Implementation and record review remain open. |

## What a mistake could cost the desk

An ID can lead to the wrong agreement even when every quote appears in the cited file. Checking the quote alone cannot establish agreement identity. If too many IDs are refused, the desk goes back to reading contracts by hand.

## Options

| Option | What it would cost |
|---|---|
| Follow every existing file reference | Risks opening the wrong agreement for the two disputed references |
| Allow only eligible files classified as `REGISTER_FITS` | Blocks files with a recorded difference but can still admit an untestable field |
| Apply the current [resolver](../../src/retrieve.py#L74) | Allows eligible local canonical files with `REGISTER_FITS` or `REGISTER_DIFFERS`. The latter carries a warning. Two disputed IDs and one missing link stay blocked |
| Model a swap of the two disputed references in the resolver | Could restore access if the proposed exchange is correct. Acting without confirmation risks misrouting six questions |

## Sources checked

| Source | What it covers | Why it bears on the question |
|---|---|---|
| Project brief, page 7 | What each data family is for | The register links an ID to a file. Where the two differ, the agreement wins |
| [Register comparison](../../results/register_consistency.csv) | Party, law and date for every row | A wrong date doesn't mean a wrong file |
| [Mapping review](../review/agreement_mapping.md) | How the label tool and retrieval treat disputed IDs | Both have to follow one rule before we score |

## Measurements

The [resolver tests](../../tests/test_retrieve.py#L60) account for 41 distinct IDs. Of these, 24 have `REGISTER_FITS`, 14 have `REGISTER_DIFFERS`, two are disputed and one is unresolved. The 38 routable IDs reach 37 groups because two IDs lead to the same group.

**Current mappings.** Of 48 draft questions, 39 have an ID that routes to the intended group across 13 groups. Of those questions, 24 route without a register warning and 15 carry `REGISTER_DIFFERS`. Nine questions still need an ID. Reaching the expected group does not verify legal identity, the applicable instrument or the answer.

| Option | Routable IDs | Potential question coverage, subject to the assumptions below |
|---|---|---|
| All references | 40 | 39 plus up to 3 if the two-ID case is resolved. Six more risk opening the wrong file |
| Matching register only | 24 | 24 questions across 8 groups |
| Current resolver | 38 | 39 currently mapped, up to 42 if the two-ID case is resolved |
| Hypothetical swap | 40 if the proposed swap is valid and implemented | Up to 48 only if both the swap and the two-ID case are resolved |

The projections use the [draft source assignments](../../tools/prepare_labels.py#L23) and [inventory](../../results/document_inventory.csv). They count access to candidate files. They do not measure wrong-file rates or retrieval quality.

- **Matching register only.** The [classification rule](../../src/inspect_business_trust.py#L327) tracks open points separately. Register lines 5, 15, 16, 17, 26, 28 and 33 have missing, unknown or ambiguous fields even though the file is marked `REGISTER_FITS`.
- **G28–G30.** Two IDs reach `doc_3147.txt`. The dates on lines 41 and 43 correspond to the amendment and original agreement respectively. Dates alone cannot establish what each ID means or which instrument applies to each question.
- **G37–G39 and G43–G45.** The parties, law and dates support a suspected exchange of references on lines 10 and 18. Neither replacement mapping has been confirmed.

## Where evaluation and retrieval differ

The [label tool](../../tools/prepare_labels.py#L50) can accept either candidate ID for the disputed pair when both files are marked disputed and the [review sheet](../../tools/prepare_labels.py#L80) supplies a basis. The [merge](../../tools/merge_labels.py#L137) stops while any mapping or disagreement remains open. Once a mapping is filled, the [golden checker](../../tools/check_golden.py#L80) checks it against the draft and review data. It does not call the retrieval resolver.

The [retriever](../../src/retrieve.py#L126) still returns `needs_review` with no passages for both disputed IDs. A blocked lookup could look like a retrieval miss or earn credit for a decline without checking the intended agreement. A proposed check before scoring is to compare the resolved group with the intended group for every retained question, including declines. Keep expected files and labels in evaluation only. Report blocked or mismatched routes separately.

## Points to weigh

- **Opening the wrong file:** the quote and file name are real, and the answer is about another partner.
- **Manual review.** The three blocked IDs need investigation. Their validity is unresolved.
- **Line 8.** The referenced file could not be located in the supplied pack.
- **`doc_1697.txt`:** it has no register row, so no ID reaches it.
- **Permission is separate:** an ID that resolves doesn't give anyone the right to read the contract.
- **What could change the picture:** written confirmation of lines 10 and 18 from the register owner, or a row that passes the party check and still opens the wrong contract.

The disputed mappings are not resolved here, and no routing or label rule has changed.

## How I’d handle a register warning

If two rows point to the same agreement, I check that the parties and the applicable instrument agree. If the references are disputed or I can’t establish the party’s identity, I decline. I don’t search another agreement for a similar clause.

If someone asks how much notice to give, they don’t need to supply a date. I can quote the deadline directly when the right agreement is clear and the register discrepancy has no bearing on that deadline. I keep the warning visible. If they ask which agreement applies today, I need to check the effective dates and what a later agreement actually replaces. A later signature on its own doesn’t settle that.

## What still needs checking

In the PR 23 trial, blocking the ambiguous party cost two correct answers on the development set. The party needs independent confirmation. The trial rule is outside this change. The nine held mappings remain unresolved. The [decision log](../DECISIONS.md) records the policy separately from implementation.
