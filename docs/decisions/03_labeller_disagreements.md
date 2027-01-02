# Decision 3: What happens to a question on which your two labellers disagree?

| | |
|---|---|
| Owner | Kunal, Evaluation Owner |
| Kind | Settle |
| Belongs to | Requirement R4 |
| Status | decided on 2027-01-01 |

## 1. Why it matters to the desk

If a wrong label stays in the golden set, we give the desk a false score. They may trust the assistant when it does not really meet their limits.

## 2. Options we considered

| Option | What it would cost |
|---|---|
| Discuss each question with the agreement open, and keep the label we both accept | Time for both labellers |
| Always use one person's label | That person's mistakes stay in the golden set |
| Drop the questions we disagree on | Three fewer questions, and they are the hard ones |

Mohit and I only discussed the questions. We did not consider the other two options at the time. I added them afterwards to see what they would have changed (section 4).

## 3. What we read

| Source, with its link | What we read or tried there | What we took from it |
|---|---|---|
| [Both label sheets](../../golden/labels_1.csv), [second sheet](../../golden/labels_2.csv) | Our first answers to G01, G14 and G47, made alone | We disagreed on 3 of 39 questions |
| [The golden set rules](../../golden/README.md) | How two labellers settle a disagreement | Read the agreement together and agree on one label |

## 4. What we tested ourselves

Mohit and I labelled 39 questions alone. We agreed on 36 (92%), and Cohen's kappa is 0.82.

On 2 January, after we had settled the labels, we scored the same final version under each option. This did not choose the rule. It shows how much the rule matters.

| Labels used for G01, G14 and G47 | Right clause | False clause | Client's limits |
|---|---|---|---|
| Settled together | 21 of 27 (77.8%, SE 8.0 points) | 1 of 12 (8.3%, SE 8.0 points) | Meets both |
| Kunal's first labels | 20 of 26 (76.9%, SE 8.3 points) | 2 of 13 (15.4%, SE 10.0 points) | Fails false clauses |
| Mohit's first labels | 21 of 27 (77.8%, SE 8.0 points) | 1 of 12 (8.3%, SE 8.0 points) | Meets both |
| The three questions dropped | 20 of 25 (80.0%, SE 8.0 points) | 1 of 11 (9.1%, SE 8.7 points) | Meets both |

## 5. What we chose, and why

We talked about each question and kept the label we both agreed on. If a clause deals with the question, we mark it as answered, even when the answer for the desk is "no".

| Question | Kunal first | Mohit first | Settled | Why |
|---|---|---|---|---|
| G01, minimum purchase | No clause | Clause | No clause | Lines 123 to 125 only set the smallest size of each order, if Ingram Micro places one. Nothing there makes it buy anything, so there is no overall minimum amount. |
| G14, leaving for no reason | Clause | No clause | Clause | We both thought the answer to the desk was no. Because of that, Mohit first marked it as not addressed. In our discussion we agreed that the clause does address the question, and the answer to the desk is still no. |
| G47, a similar product | No clause | Clause | Clause | Mohit's reasoning convinced me, because most of our reasoning pointed to the same thing. |

## 6. What we gave up, and what would change our mind

One label does not follow this rule yet. G04 also asks about leaving without a reason, and that agreement also lists the allowed reasons (sections 6.2 and 6.3). We both marked it "no clause". Under the G14 rule it would be "clause", and our score would be 21 of 28 (75.0%) right and 1 of 11 (9.1%) false.

We kept the G04 label as it is. Every version in the evaluation log was scored with it, and both of the client's limits are met either way.

Many more disagreements would change my mind. 3 of 39 is few enough to discuss one by one. With many more, I would write a clearer labelling rule first, and then we would label again.

## 7. Who

| | Member |
|---|---|
| Whose idea was the option we chose? | The course's rule, in `golden/README.md` |
| Who argued for another option, and which one? | Nobody argued for another way to settle them. We read G01, G14 and G47 differently at first. |
| Who decided? | Kunal and Mohit together |
| Who reviewed this record? | Mohit, review pending |

## 8. The answer in 60 seconds

TODO Kunal: Say it aloud first, then write it: the decision, the options, the evidence, the cost.
