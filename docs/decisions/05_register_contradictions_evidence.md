# Evidence for Decision 05: What tells a real contradiction in the register from one fact written two ways?

**Decision for R2.** Normalise the values first, check whether the differences have a common cause, and report only what the agreement evidence can establish. Keep uncertain cases open for the desk.

| | |
|---|---|
| Decision owner | Mohit Pasupuleti, Data Owner |
| Kind | Measure |
| Belongs to | Requirement R2. The brief gives this decision no pipeline link |
| Status | Decided by Mohit on 2 January 2027. Comparative measurement remains open. |

## Why I check the file reference first

Take register lines 10 and 18. On each row, the parties, law and date disagree with the linked file. All three fit the other file. If the desk started by changing six fields, it could overwrite correct information and still leave both rows pointing to the wrong agreements. The first thing to check is the two file references. The original links stay in place until someone confirms them.

Line 20 shows why each field needs its own evidence. The party difference has a source line. The date matches a signing date, but the agreement also gives a separate effective date. Until the register owner explains what `AGR_DATE` means, the date stays open. On line 33, a shared word alone cannot settle whether two names refer to the same company.

The cost is that the desk still has to investigate uncertain cases. Revisit the rule if a fresh, independently checked register shows that another method catches more real contradictions without adding false alarms, or if the desk supplies field definitions that settle the held cases.

## What a mistake could cost the desk

If the check flags every difference in spelling, the desk checks dozens of rows that are fine and stops reading the list. If it explains away a real difference, someone may plan an exit from the wrong date or under the wrong law.

## Options

| Option | What it would cost |
|---|---|
| Search for the typed cell in the contract | Simple to build. Spelling and date formats can trigger a flag even when the facts agree |
| Normalise dates, names and jurisdictions, then flag every mismatch | Lines 10 and 18 each produce three field mismatches. This comparison alone misses the suspected file swap |
| Group related differences by likely cause and report supporting evidence (current R2 script) | More rules to explain. A real error can stay on hold when the evidence is incomplete |
| Include doubtful rows alongside grouped findings | Might find more. It presents open questions as proven errors |

## Sources checked

| Source | What it covers | Why it bears on the question |
|---|---|---|
| Project brief, pages 7 and 11 | How the register was keyed, and when R2 passes | Agree which spellings mean the same thing before comparing |
| [Client checker](../../client/accept.py), the public `register` command | How the list is counted | It counts ID and field pairs, not rows |
| [Data audit](../DATA_AUDIT.md#the-register-list-we-hand-over) | The evidence behind each row | A signing date can be correct without being the start date |

## Measurements

The register has 42 rows. A pair means one normalised agreement ID and one field. A cell means one field verdict on one register row. The same ID can appear on more than one row.

| Option | Count and unit | How to check it |
|---|---|---|
| Literal comparison | 68 distinct ID and field pairs | [Literal comparison](../../src/check_register.py#L179) also flags an unresolved file link |
| Normalised comparison | 15 mismatch cells across 11 rows | Count `MISMATCH` in [the comparison report](../../results/register_consistency.csv) across `party_verdict` (3), `law_status` (6) and `date_status` (6) |
| Grouped findings | 11 distinct ID and field pairs | [The R2 list](../../results/register_check.csv) contains 4 law, 4 date, 1 party and 2 file findings |

For lines 10 and 18, grouping replaces six symptoms with two file findings. The [file check](../../src/check_register.py#L37) requires a single alternative file supported by both party names and at least one matching law or date. Both law and date fit here. Flagging a reference does not authorise changing it.

Run `python src/check_register.py` from the repository root to regenerate the reports and print these counts. The [summary](../../src/check_register.py#L221) does not compute overlap between the options. The counts use different units and cannot establish an accuracy improvement.

Only the grouped method has a recorded client score. The original run and a separate verification of the unchanged ID and field pairs both found **11 of 14 with zero false alarms**. That is 78.6%, with an approximate binomial standard error of 11 percentage points. The [scorer](../../client/accept.py#L347) checks the pairs and does not grade the evidence text or identify the three missed cases. The command is `python client/accept.py register --file results/register_check.csv`. The R2 implementation is in `087663c`.

The [party and law checks](../../src/check_register.py#L88) hold a party difference if the opening yields no unique replacement with a line reference. A law finding needs a jurisdiction and a line. File findings cite the alternative file and matching fields. These are clues for review. They cannot establish legal identity or authorise a change to the register.

### Comparing the same five examples

Run `python tests/test_check_register.py Comparison` from the repository root. The [synthetic comparison](../../tests/test_check_register.py#L261) uses one formatting-only case, three single-field errors and a swap involving two records. We count each ID and field pair once per example. For the swap we expect two file findings. Reporting the downstream differences counts as extra flags.

| Method | Expected pairs found | Extra pairs | Missed pairs |
|---|---:|---:|---:|
| Literal comparison | 3 | 11 | 2 |
| Normalised comparison | 3 | 6 | 2 |
| Grouped findings | 5 | 0 | 0 |

We built these examples around known problems. They check how the rules behave when the cause is known. They give no independent golden-set score or estimate for another register.

## Points to weigh

- **Flagging too much:** someone at the desk reads each false alarm. The client allows at most five.
- **Flagging too little:** a wrong date or law stays in the register unnoticed. Three of the client's 14 aren't on the list.
- **Line 33, still open:** one of three words in the party name matches, and nothing in the pack connects the two companies.
- **Line 20, still open:** the date is the last signing date, and the contract states a separate effective date.
- **Limits of the rules:** they were written and checked on the same register, so a new export could break them.
- **What could settle more rows:** the register owner saying what `AGR_DATE` means, or a document that explains line 33.

## Remaining measurement

The [Measure criterion](../DECISIONS.md#the-three-kinds) calls for a comparison on the golden set. Only the grouped method has a client score. Keep the five synthetic examples separate from that comparison. I chose to require evidence before reporting a contradiction. The synthetic comparison alone cannot tell us how the other methods would score on the client check.
