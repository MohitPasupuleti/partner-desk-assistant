# Decision 7: How large must a change be before you keep it?

| | |
|---|---|
| Owner | Kunal, Evaluation Owner |
| Kind | Measure |
| Belongs to | Requirement R5, link E |
| Status | decided on 2027-01-01 |

## 1. Why it matters to the desk

If we keep a change that only looked better by luck, it can do worse on the desk's new questions. If we throw away a good change, the desk misses clauses it could have had.

## 2. Options we considered

| Option | What it would cost |
|---|---|
| Gain over 1 standard error, no extra false clause | Keeps a change that does nothing 50% of the time |
| Gain over 1 standard error, one extra false clause allowed | Keeps a change that does nothing 62% of the time |
| Gain over 2 standard errors, no extra false clause | Loses a small real gain 55% of the time |
| Gain over 2 standard errors, one extra false clause allowed | Keeps an unsafe change 25% of the time |

## 3. What we read

| Source, with its link | What we read or tried there | What we took from it |
|---|---|---|
| [The client's scorer](../../client/accept.py) | How it works out a standard error | On 27 questions, one question moves the score by 3.7 points |
| [The client's terms](../../client/README.md) | The limit on false clauses, 15% | We start at 1 of 12, and 2 of 12 would be over the limit |
| [Rule-check test](../../tools/rule_check.py) | Compared four candidate thresholds against simulated changes | How often each option keeps a change that does not help or introduces an unsafe result |

## 4. What we tested ourselves

Starting point, row 1 of the [evaluation log](../EVAL_LOG.md): right clause 0/27 (SE 0.0 points), false clause 1/12 (SE 8.0 points).

Test: `python tools/rule_check.py`, in the same commit as this record. It uses made-up changes whose true quality is set in advance, and works out how often each option keeps them. No real change had been scored at that point.

| Made-up change | Right, false rate | Should we keep it? | Over 1, no extra | Over 1, one extra | Over 2, no extra | Over 2, one extra |
|---|---|---|---|---|---|---|
| Does nothing | 4%, 8% | No | 50% | 62% | 2% | 2% |
| Small gain | 15%, 8% | Yes | 74% | 92% | 45% | 55% |
| Good gain | 30%, 8% | Yes | 75% | 93% | 74% | 92% |
| Large gain | 45%, 8% | Yes | 75% | 93% | 75% | 93% |
| Good gain, but unsafe | 30%, 30% | No | 9% | 25% | 8% | 25% |

Limits of the test: the rates are assumptions, and it treats the questions as independent. One more false clause would make 2/12 (16.7%), above the client's 15%.

## 5. What we chose, and why

We keep a change only if right clauses rise by more than 2 standard errors of the difference, with no extra false clause. Luck is the bigger risk: the easier rule keeps a change that does nothing 50% of the time, and this one 2%. A false clause costs the desk's trust, so I allow no extra one.

I chose the rule after seeing the baseline and before any change was scored. The gain it needs depends on the starting score: 4 more right clauses from 0 of 27, and 7 more from 14 of 27.

## 6. What we gave up, and what would change our mind

The rule misses a small real gain 55% of the time. I accepted that, because luck is the bigger risk.

Rows 2 to 4 of the evaluation log did not pass the rule. We kept them as data fixes, because later changes needed them, and the log says so for each row.

A bigger golden set, or more questions that must be declined, would change my mind. Luck would then play a smaller part, and one false clause would move the rate by less than 8 points.

## 7. Who

| | Member |
|---|---|
| Whose idea was the option we chose? | Kunal selected the rule after comparing the four alternatives and their measured trade-offs |
| Who argued for another option, and which one? | Nobody |
| Who decided? | Kunal |
| Who reviewed this record? | Mohit, review pending |

## 8. The answer in 60 seconds

TODO Kunal: Say it aloud first, then write it: the decision, the options, the evidence, the cost.
