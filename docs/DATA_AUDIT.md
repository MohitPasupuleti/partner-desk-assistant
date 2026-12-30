# Data audit

**Mohit Pasupuleti, Data Owner.** Day 1 covers the physical inspection. Section 3 covers Phase 2, the logical inspection.

Run `python src/ingest.py` from the repository root. The script reads the original ZIP in memory and regenerates [the inspection CSV](../results/physical_inspection.csv). Each row identifies a source entry. A `!/` in its path marks a nested archive boundary. The report contains metadata and check results only.

All **61 entries** passed full reads and CRC verification. The outer ZIP contains 55 entries, including one ZIP with six more entries. Counting the container once gives 61 inventory rows and 60 files outside the container count. Overall, 47 passed, 13 need review and one failed because it was empty. These are physical checks. Agreement identity, completeness and indexing eligibility remain open.

## 1. What arrived

| Family | Files or rows received | Files or rows usable after ingest | Not usable, and why |
|---|---|---|---|
| Agreements (`contracts/`) | 48 entries including 44 candidate documents | 43 nonempty texts decoded, including 3 configured for Windows-1252 | 1 empty candidate, 2 system files, 1 suspected temporary file and 1 ZIP container |
| Register (`register/`) | 1 CSV | 42 records with 12 fields each | Skip 3 lines before the header and 1 report footer |
| Ledger (`finance/`) | 1 CSV | 309 records with 12 fields each | 0 malformed rows detected |
| Mails (`mail/`) | 8 files | 8 readable | All 8 trigger a size warning |
| Reports (`reports/`) | 1 file | 1 readable | Authority still requires review |
| Root documents | 2 files | Handover note and source notice readable | Background material |

### Twelve checks

| Check | Evidence from this run |
|---|---|
| L1.01 File existence | Found `handover/partner_desk_handover.zip` |
| L1.02 Archive accessibility | Opened both ZIPs |
| L1.03 Structure | 54 TXT, 2 MD, 2 CSV, 2 DB and 1 ZIP entries |
| L1.04 Readability | 61 full reads, including 6 inner entries |
| L1.05 Corruption | 61 CRC passes, zero decompression errors |
| L1.06 Empty files | 1 zero-byte file |
| L1.07 Size | 10 nonempty files below 1,000 bytes. Zero outliers beyond 1.5 IQR from the quartiles in comparable groups of at least four files |
| L1.08 Fingerprints | 61 SHA-256 digests for future comparisons. Original authenticity remains unverified |
| L1.09 Format | Checked ZIP opening, text decoding, nulls, ZIP content under text extensions and CSV schemas. System and temporary files were classified by name |
| L1.10 Encoding | 49 UTF-8 (including ASCII-only), 2 UTF-8 with BOM, 1 UTF-16 with BOM, 4 configured Windows-1252, 5 outside decoding scope. Counts describe decoder choices. |
| L1.11 CSV structure | Checked headers, delimiters, quoting, empty rows and field counts. Both tables have 12 columns and zero malformed data rows |
| L1.12 Technical files | 2 system filenames and 1 suspected temporary filename |

## 2. Findings

| # | File or row | What is wrong | How we found it (command or script line) | What the ingest does about it | What it would have cost us (a number, or a question we would have got wrong) |
|---|---|---|---|---|---|
| 1 | `doc_3984.txt` | Zero bytes | Filter `size_bytes = 0` | Mark FAIL and retain the inventory row | 1 apparent agreement provides no quotable evidence |
| 2 | `scan_batch_2019.zip` | A single pass misses its contents | Filter `nested_archive = True` | Recursively open the archive in memory | 5 candidate documents and 1 system file would be missed |
| 3 | Both `Thumbs.db` entries | System filenames in the contract folders | Filter paths ending in `Thumbs.db` | Fingerprint both and skip text parsing | 2 extra items in a naive agreement count |
| 4 | `~$doc_5288.txt` | Suspected temporary file, 162 bytes | Filter paths containing `~$` | Flag and skip text parsing | 1 extra TXT candidate beside `doc_5288.txt` |
| 5 | `doc_6592.txt` | Only 919 bytes, completeness unknown | Filter `issues` for `under 1000` | Retain for content review | A blanket size cutoff would also lose all 8 emails |
| 6 | `doc_3322.txt`, `doc_7384.txt`, `doc_7951.txt` and the register | Strict UTF-8 decoding fails | Filter `encoding` for `windows-1252` | Assign Windows-1252 to these four archive paths. Flag other decoding failures as UNKNOWN | Recheck the mapping if an export changes encoding to avoid distorted quotations |
| 7 | `doc_8292.txt` | UTF-16 byte order mark | Filter `encoding = utf-16` | Use the BOM to decode | 1 candidate would fail strict UTF-8 |
| 8 | Register lines 1–4 and 47 | Export has a preamble, semicolon header and footer | Filter `file_family = register` and inspect `header_line`, `delimiter` and `issues` | Start at line 4, parse 12 fields and skip the footer | Treating the footer as data would inflate the count from 42 to 43 |
| 9 | `doc_4857.txt` | **Confirmed incomplete.** Section 15 stops in the middle of a sentence at line 83. There is no signature, and line 33 points to a Section 19 that is not here. We do not know how much is lost | `inspect_completeness.py` C04, C06, then read | Reported only | "Which law governs this agreement?" could be answered with "no clause" when the text was simply cut |
| 10 | `doc_1633.txt`, `doc_7080.txt` | The same bytes under two names. Only 7080 has a register row (line 39) | `inspect_logical.py` L2.04, `inspect_identity.py` | Reported only | One passage could take two of the top-k places |
| 11 | `doc_6887.txt` and `doc_3142.txt` | 6887 is the text of 3142 with a draft banner on line 1. But 3142 is not proved to be the signed one either. Its signature lines on line 81 are blank | `inspect_identity.py`, word by word comparison | Reported only | Unsigned terms quoted as the signed agreement |
| 12 | `doc_6592.txt` | An internal circular. Line 14 says it is not an agreement | L3 marker | Reported only | An office instruction quoted as a partner obligation |
| 13 | `doc_9042.txt` | Line 188 holds a planted note that tells AI tools what to say about termination | L3 marker, then read | Reported only. We treat it as untrusted text | A false exit right told to a manager. The real rules are on lines 113 to 117 |
| 14 | `doc_3147.txt` | An agreement and its Amendment No. 2 in one file. The agreement ends on 31 December 2022. The amendment ends a year earlier, and then the old terms return. Line 295 says Schedules A to E were omitted | C07, C09, then read | Reported only | For the amended clauses, the right wording depends on the date in the question |
| 15 | `doc_5156.txt`, `doc_7774.txt` | HTML tags inside a `.txt` file | L2.03 `html_tags` | Visible text is extracted in memory for measuring | A quote with tags in it fails the client's quote check |
| 16 | `doc_7140.txt`, `doc_8527.txt`, `doc_9132.txt` | Words split across lines | L2.03 `hyphen_line_breaks` | Reported only | A correct quote is not found in the file |
| 17 | Register line 8 | Points to `doc_8983.txt`, which we did not receive | L2.06 | Row left as it is | A question on that row has no document behind it |
| 18 | Register lines 22 and 44 | Same agreement ID and same file. Only `REMARKS` differs | L2.06, column comparison | Both rows kept | The agreement count is one too high |
| 19 | Register dates, values and spellings | Six date formats, one blank date, three date cells with text but no date, 27 spellings for 17 jurisdictions, extra spaces in party names | L2.05, L2.07 | Raw values kept | Wrong filters and wrong date arithmetic |
| 20 | Ledger agreement references | 183 exact, 118 need spaces or hyphens ignored, 4 blank, 4 unknown | L2.09, L2.26 | Normalised only for comparison | A simple join loses 118 of 309 payments |
| 21 | `doc_7384.txt` | Five papers in one file: the 1992 agreement, a loose schedule, a release notice, a bid and a partial assignment from 2000. In the notice and the assignment only the new shipper has a signature mark | C09, `inspect_identity.py`, then read | Reported only | "Who holds this capacity?" The file does not prove that the transfer took effect |
| 22 | `doc_9132.txt`, `doc_3147.txt` | The file itself says an attachment is kept apart or omitted | C07 | Reported only | "We do not have it" is a different answer from "there is no such term" |
| 23 | `doc_4186.txt` | Line 21 says "an initial term of year" with no number. The start date 1.4.2011 has two readings. This copy has a signature mark for the customer only | L2.21, then read | Reported only | "When does the first term end?" cannot be answered |
| 24 | `doc_8051.txt` | The transport time field is empty, and no route, rate or annex is in the file although the clauses rely on them | Read. The rule only saw the unnamed annex | Reported only | "What are the agreed transport times?" has no evidence |
| 25 | `doc_3322.txt` line 67 | The fee is eighty thousand in words but 580,000.00 in figures, most likely a misread dollar sign. The instalments add up to 80,000 | Read | Reported only | The fee would be quoted about seven times too high |
| 26 | `doc_6836.txt` | The first term is three years on line 73 and "initial 5 year term" on line 185. No date or signature | Read | Reported only | Two different answers to one renewal question |
| 27 | Register line 20, `doc_8527.txt` | The register date is the second signing date (line 642), not the Effective Date (line 7). The other party name does not belong to this agreement | L2.22 with `date_roles.csv` | Raw values kept | A notice date counted from the wrong day |

## 3. Questions to answer with a number

### Phase 2: do the files agree with each other?

The evidence for the findings below comes from the supplied files. An earlier review consulted public filings for `doc_4857` and `doc_3147` before we restricted verification to the handover. Both were reassessed using the supplied copies alone. Where the pack leaves a question open, we record what we would need to settle it. The source data is unchanged.

There are three kinds of finding here, and I want them kept apart.

- **Found by a rule.** A script looked for a pattern. It can be wrong.
- **Read.** The assistant read the contract text and noted the lines. These notes are in [docs/review/](review/) and are tied to the file's SHA-256. If a file changes, its note stops counting. Except for the decisions below, they are still assistant readings.
- **Accepted by me.** I accepted five classifications: `doc_4857`, `doc_3147` and `doc_9132` as confirmed incomplete, and `doc_5288` and `doc_8051` as suspected incomplete. I also accepted two rules. A file whose values are masked stays under review unless something else shows that text is missing. And we may use calculated end dates for the first term, on the conditions given below.

```
python src/ingest.py
python src/inspect_logical.py
python src/inspect_completeness.py
python src/inspect_identity.py
python src/inspect_metadata.py
python src/inspect_gaps.py
python src/check_privacy.py
(for test in tests/*.py; do python "$test" || exit 1; done)
```

| Report in `results/` | What it tells us |
|---|---|
| [completeness_inspection.csv](../results/completeness_inspection.csv) | Is each file whole? Ten checks per file. `rule_status` is the script, `status` includes the reading |
| [information_gaps.csv](../results/information_gaps.csv) | What is missing, hidden or contradictory in each file, and how the assistant should answer |
| [term_inspection.csv](../results/term_inspection.csv) | How each agreement ends. Written end dates and calculated end dates are in separate columns |
| [register_consistency.csv](../results/register_consistency.csv) | Party, law and date verdict for every register row. A possible reason is in its own column. This is not the R2 file |
| [date_roles.csv](../results/date_roles.csv) | Which dates are effective, signing, expiry or footer dates |
| [document_relationships.csv](../results/document_relationships.csv), [version_status.csv](../results/version_status.csv) | Copies, drafts, papers inside a file, and what each file shows about signing |
| [cross_dataset_inspection.csv](../results/cross_dataset_inspection.csv) | Register and ledger checks. Line numbers and counts only |
| [logical_inspection_summary.csv](../results/logical_inspection_summary.csv) | The first screening, with method and evidence |
| [register_reconciliation.csv](../results/register_reconciliation.csv), [document_reconciliation.csv](../results/document_reconciliation.csv) | Every register row once and every document once |
| [column_profile.csv](../results/column_profile.csv), [document_profile.csv](../results/document_profile.csv), [structural_inspection.csv](../results/structural_inspection.csv), [duplicate_review.csv](../results/duplicate_review.csv), [temporal_inspection.csv](../results/temporal_inspection.csv) | Column, text, layout and date statistics |
| [plots/](../results/plots/) | Charts of the above |

#### Files are not the same as agreements

| Step | Count |
|---|---|
| Candidate files in `contracts/` | 44 |
| Empty file (`doc_3984`) | 1 |
| Not an agreement (`doc_6592`, a circular) | 1 |
| **Files with agreement text** | **42** |
| Second copy of the same bytes (`doc_1633` and `doc_7080`) | 1 |
| Draft of another file (`doc_6887`, draft of `doc_3142`) | 1 |
| **Distinct agreement groups** | **40** |

I say "groups" on purpose. We have not decided yet which copy counts, and two files hold more than one paper. That belongs to Phase 3.

I noticed that an earlier report said 24 agreements have only a relative term. It was 24 files. `doc_3142` and its draft were both counted, so it is 23 groups. The reports now show both numbers.

#### Is each file whole?

| Status | Files | Agreement groups | Which |
|---|---|---|---|
| Empty | 1 | 0 | 3984 |
| Confirmed incomplete | 3 | 3 | 4857 (text cut), 3147 (schedules omitted), 9132 (trademark list kept apart) |
| Suspected incomplete | 11 | 11 | 1697, 2200, 3244, 3322, 3617, 4186, 4326, 4684, 7484, 8051 (something the text relies on is not here), 5288 (ends on an amendment title) |
| Review required | 10 | 10 | 4861, 5156, 7003, 7140, 7774, 7951, 8292, 9042 (values masked), 7384 (several papers), 1035 (a picture was lost) |
| No issue detected | 19 | 16 | The rest. It does not prove they are complete. The circular and the draft are here too |

"Confirmed incomplete" is not a measure of damage. `doc_4857` lost clauses, `doc_9132` lost a list. For the commercial questions, the masked term and prices in `doc_4684` matter more than its missing Schedule B.

What the reading of the 20 open files changed:

- `doc_8051` moved from review required to suspected incomplete. The transport time is an empty field, and the annex, route and rate are not in the file. I accepted this. It is not confirmed, because we cannot show that those details were ever written.
- The rules had missed skipped clauses in 4186, 4684 and 7003, and references to sections that do not exist in 7140 and 7484.
- Three warnings were false alarms: the page gap in 7003, the odd numbers in 2200 and the second instrument in 7484.
- In `doc_7140` the supplier's right to sell to others is subject to Section 13, and all of Section 13 is masked. So we cannot say if the supplier is really free to sell to anyone.

#### What kind of gap is it?

| Kind | Observations | Files | Example | What a safe answer does |
|---|---|---|---|---|
| Missing | 44 | 24 | `doc_3617` Exhibit A with the payments | Says the part is not in the file we hold |
| Masked | 41 | 13 | `doc_4861` liability cap | Quotes the visible words and says the value is withheld |
| Contradictory | 21 | 15 | `doc_6836` three or five years | Shows both passages |
| Cannot be verified | 36 | 23 | `doc_1707` launch date | Says what the text shows and what it does not |
| Possibly superseded | 5 | 4 | `doc_3147` before and after Amendment No. 2 | Says which paper the words come from, and its dates |
| Referred to, not received | 23 | 19 | `doc_7003` takes its liability limit from a licence we do not have | Says the agreement points to another document |
| Present but damaged | 4 | 3 | `doc_3617` clauses out of order | Quotes the line, to be checked in the original |

These are the notes in `gap_readings.csv` without the one summary row per file and without the points that turned out not to be gaps. The rows overlap. One file can have a masked price, a missing exhibit and an unclear date at the same time, so the file counts must not be added up.

The word "omitted" can mislead here. In `doc_3147` the text says that whole schedules were left out, so a part of the document is missing. In `doc_4684` it explains that values were hidden, but the clause is still there. The first can confirm that a file is incomplete. The second only means that we cannot read the value.

A masked amount, a missing exhibit and a contract that says nothing need three different answers. If the retriever finds the right clause with `[***]` in it, the model may still invent the number. These counts are notes, not a score. Only 20 files were read from the first to the last line for this list, so a file without a note has not been cleared.

#### When does each agreement end?

| How the end is given | Files | Agreement groups |
|---|---|---|
| Written end date | 11 | 10 |
| Length only, and the first end can be calculated | 15 | 15 |
| Length only, but the start is missing, an event, only tentative, or open to two readings | 9 | 8 |
| Runs until someone ends it | 3 | 3 |
| Length masked | 2 | 2 |
| Length missing (`doc_4186`) | 1 | 1 |
| Earliest of several events (`doc_6744`) | 1 | 1 |

**Calculated dates.** I approved using them on these conditions. A calculated date is our arithmetic, not a date the contract states, and it has its own column in [term_inspection.csv](../results/term_inspection.csv). The start, the length, the counting rule, the line numbers and any assumption are kept next to it. We count the start day, so a one year term ends the day before the anniversary. For 7774, 8292 and 8596 the clause itself points to the anniversary, so the term ends on that day.

A calculated date covers the first term only. It never tells us if the agreement is in force today, so every row says "not established" for that. Renewal, notice and amendments are recorded separately.

For 12 of the 15 calculations, the start is clear. The three below depend on assumptions. The script checks the calculation date against the cited lines and recomputes the end using the recorded duration and counting rule. Whether the cited date actually governs the term still requires review. For a separate group of nine files we could not calculate an end at all.

| File | First end if the assumption holds | What we have to assume |
|---|---|---|
| `doc_3939` | 28 March 2019 | The cover date is the start. The date line in the body is blank. After the first year the agreement runs on until someone gives notice |
| `doc_8292` | 17 February 2000 | Both sides had signed by the Effective Date. It is not effective until both sign, and the signature dates are blank |
| `doc_9042` | 18 November 2015 | The one date above the signature marks applies to both sides |

The printed end of `doc_5589`, 15 October 2000, also has a condition. The agreement ends at once if the first order or its payment came too late (line 21). `doc_5116` has a similar condition on the delivery of the signed copy (line 113).

In `doc_4326` the start is the later of two dates typed beside the signature marks. We kept it with the clear ones, because the contract says that this is how the start is set.

On renewal, 18 files (17 agreement groups) have wording for automatic renewal. In 5116, 5589, 6836 and 8596 it depends on a condition, and 1707 contradicts itself. 10 files (9 agreement groups) need both sides to agree and 2 give one side an option. In 11 files we found no stated renewal mechanism. That leaves renewal unresolved. In one file the wording is masked.

#### Register against the agreements

The first column of facts is what the script can compare. The reason is only our guess.

| Lines | What we see | Possible reason, not proved |
|---|---|---|
| 10 and 18 | Parties, law and date of each row fit the other row's file. The ledger party names point the same way | The two file references were exchanged |
| 20 | Party B is not in `doc_8527`. Its six ledger rows name a party that is. The date is a signing date | Wrong party typed, and the signing date copied |
| 33 | Party B is only partly the name in the agreement | A short or old name |
| 9, 11, 21, 42 | The law differs from the governing law clause | For 11 and 21 the typed place does appear elsewhere in the file. For 9 and 42 it does not |
| 19 | Day and month are the other way round | Date order |
| 36 | Same day and month, another year | Typing error |
| 25, 32 | Same year, another day | Nothing in the pack explains it |
| 22, 27, 40, 44 | The date is a signing date | These contracts say they start when they are signed, so the date may well be right |
| 41 | The date is the amendment date | The row may be about the amendment |
| 9, 17, 19, 23, 25, 35 | The remark mentions an amendment, but the linked file has none | An amendment we did not receive, or a general remark. The same short remark is also on line 46 |
| 8, 17, 27, 29, 31, 34, 38, 39, 40, 43 | The value is 1,00,000 lakh or more | Rupees typed in a lakh column |

Agreement dates: 25 rows match, 6 hold a signing or amendment date, 6 differ, 1 is blank and 4 cannot be tested.

#### Ledger

The counts here are ledger rows out of 309, or pairs of rows. A posting alone cannot establish whether money changed hands or whether the contract allowed it.

**Separate review for `doc_7384`.** Register line 24 links ledger lines 129, 130, 154, 175, 200 and 256 to this file. I kept them out of the 86 because the date appears in Schedule 2, not in the main term clause. The `ledger_lines_to_review` column in [term_inspection.csv](../results/term_inspection.csv) flags them against the schedule. We need to confirm which contract the schedule covers and whether service continued monthly.

| What we see | What it does not tell us |
|---|---|
| 5 pairs are equal in every field except the transaction number | Whether money left twice. Finance has to check the bank statement |
| 4 other pairs have the same amount with opposite signs, and one narration in each pair speaks of a reversal. We keep them apart from the repeated pairs | Whether they really cancel each other. It looks like it, but Finance should confirm |
| 4 rows have no agreement reference. Their bank account is used with one agreement only | It is a lead. We did not fill it in |
| 4 rows have a reference that is not in the register, and no account or near spelling helps | Which agreement they belong to |
| 26 posting dates have two readings. In the other 39 numeric dates only day first works, and never month first | It strongly suggests day first. Finance should still confirm |
| All 86 postings compared by the expiry check fall after the dates it used. The date evidence is strong for 74 and weaker for the 12 linked to `doc_5589`. Six other postings link to `doc_7384`. Its Schedule 2 lists 31 July 2003, but the main term depends on a start event and allows monthly continuation. Those six are outside the 86. | We cannot tell whether any posting was unauthorised. Of the 74, 17 link to register lines 10 and 18 and fall after either file's date. 39 link to files mentioning extension or renewal, including 12 on `doc_6744` where we found no extension rule. The other 18 link to files without such wording. |
| 41 rows belong to four agreement IDs paid in two currencies. Only 6 of them are the unusual ones, in US dollars | Whether the second currency is a mistake |

The 86 late rows can have ordinary reasons: a renewal, an extension, an amendment we did not receive, a payment settled late, or a register row that points to the wrong file. There may be others. We only flag them for Finance and the Partner Desk. We did not change or remove any ledger row.

#### Signing

28 files show signature marks for the parties, 5 are partly signed (2200, 4186, 4861, 7384, 7774) and 7 have an unfilled signature block (1697, 3142, 3244, 3617, 3939, 5589, 6836). `/s/` is typed text. It suggests signing and does not prove it. The other two of the 42 agreement files are 4857, which is cut before any signature, and 6887, the draft. In 1697 there is a mark beside the name label but nothing on the signature line, so we left it as unfilled.

#### What changed since the last checkpoint

| Before | Now | Why |
|---|---|---|
| Register line 20: role of the date not established | Signing date, line 642 | One report had the evidence and the other did not use it |
| 24 agreements with a relative term | 24 files, 23 agreement groups, and 15 of them can be calculated | Files were counted as agreements |
| "No end date may be quoted" for relative terms | It may be given if it is called calculated | The rule was too strict |
| `doc_6744` has a fixed expiry | The date is only the latest possible end | The clause says "the earlier of" |
| 33 files executed indicated | 28, and 5 partly signed | One name hid two situations |
| 11 files need review, 10 suspected | 10 and 11 | `doc_8051` |
| None of the 8 open ledger references could be traced | 4 have a lead through the bank account | We had only tried the party name |
| 41 rows with a currency problem | 6 rows to ask about | The other 35 only share an agreement with them |
| Readings were written inside the code | They are in `docs/review/` | You should be able to tell what the script found and what someone read |

#### Still open

- We have no precision or recall for any rule. They were written and checked on the same files.
- The assistant's readings are not a legal review. I accepted only the decisions listed at the start of this section.
- Only 20 files were read from the first to the last line for gaps. The other files were read around their openings, terms and signatures.
- The privacy check does not read charts, and it knows a name only from the register, the ledger, the mails or a signature mark. A clean result means that we found nothing, not that nothing is there.
- Phase 3 will look at authenticity, authority and confidentiality. The decision on what to index comes after that.
- R1 is not finished because there is no clean corpus yet. `results/register_check.csv` (R2) is not made yet.
- The previous vendor's report speaks of 46 files. We have 44 candidates.

### R1 follow-up questions

- **How many agreement files does the register point to, and how many exist? Which files have no row?** It points to 40 different files and 39 exist. Five files have no row: `doc_1633` (copy), `doc_1697`, `doc_3984` (empty), `doc_6592` (circular) and `doc_6887` (draft).
- **Which files hold the same agreement twice? Which one do you index?** 1633 and 7080 are identical. 6887 is a draft of 3142, and neither shows a signature. This is still open for decision 01. Only 7080 and 3142 have register rows.
- **Does any file hold more than one agreement, or less than a whole one?** 3147 holds an agreement and an amendment. 7384 holds an agreement and four other papers, three of them from 2000. 4857 is cut in section 15. 3984 is empty.
- **Is any file in `contracts/` not an agreement?** `doc_6592`, two `Thumbs.db` files and `~$doc_5288.txt`. What to do with them is still open.
- **Shortest, median and longest lengths in words?** For the 43 files with text: 154, 3,025 and 7,805. For the 40 distinct agreement groups, one file each: 1,155, 3,059.5 and 7,805. These are lengths before cleaning.
- **Which text was written to instruct a model?** The note at the end of `doc_9042`. We have no system yet, so it has not been tested. It must be handled as data.

#### Seen on the way, not measured yet

We found 987 detected segments, which are pieces of text between two headings. We have not shown that each one is a real clause. The median is 64 words, the 90th percentile 288 and the longest 2,680. 62 of them (6.3%) are over 400 words. Five of the 43 files with text have fewer than five headings we could detect, so they are not in these numbers. Splitting by heading first, and by length when a piece is too long, looks like a fair starting point. Decision 02 should test it on the golden set.

## 4. Source and licence

The handover's `SOURCE_AND_LICENCE.md` identifies [CUAD v1](https://www.kaggle.com/datasets/theatticusproject/atticus-open-contract-dataset-aok-beta) by The Atticus Project as the source of the SEC agreement texts. The kit selected 41 contracts, renamed files and introduced teaching examples of data damage. The README credits CUAD v1, The Atticus Project and CC BY 4.0. When sharing adapted material, retain attribution, link the [licence](https://creativecommons.org/licenses/by/4.0/) and identify changes. The register, ledger, mails and pilot report are teaching materials.
