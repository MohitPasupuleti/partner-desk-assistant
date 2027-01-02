# Data audit

**Mohit Pasupuleti · Data Owner**

I started with a simple question. If the register points us to an agreement, can we open the right file and find the words that support an answer? The ZIP gave us 44 candidate files. We kept 40 for local retrieval. [Decision 01](decisions/01_index_exclusions.md) explains the four exclusions.

To repeat just the file checks, run `python src/ingest.py` from the repository root. In the [inspection report](../results/physical_inspection.csv), `!/` marks the point where we opened another ZIP. For the full build, run `python src/build_corpus.py`.

The outer ZIP listed 55 entries. One was another ZIP containing six more, so the inventory has 61 rows including the nested archive itself. All 61 passed the ZIP integrity check. When we looked at the contents, 47 passed, 13 raised warnings and one failed. That last file opened without an error but contained zero bytes.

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
| 5 | `doc_6592.txt` | 919 bytes, an internal circular | Filter `issues` for `under 1000` | Exclude after content review | A blanket size cutoff would also lose all 8 emails |
| 6 | `doc_3322.txt`, `doc_7384.txt`, `doc_7951.txt` and the register | Strict UTF-8 decoding fails | Filter `encoding` for `windows-1252` | Assign Windows-1252 to these four archive paths. Flag other decoding failures as UNKNOWN | Recheck the mapping if an export changes encoding to avoid distorted quotations |
| 7 | `doc_8292.txt` | UTF-16 byte order mark | Filter `encoding = utf-16` | Use the BOM to decode | 1 candidate would fail strict UTF-8 |
| 8 | Register lines 1–4 and 47 | Export has a preamble, semicolon header and footer | Filter `file_family = register` and inspect `header_line`, `delimiter` and `issues` | Start at line 4, parse 12 fields and skip the footer | Treating the footer as data would inflate the count from 42 to 43 |
| 9 | `doc_4857.txt` | **Confirmed incomplete.** Section 15 stops in the middle of a sentence at line 83. There is no signature, and line 33 points to a Section 19 that is not here. We do not know how much is lost | `inspect_completeness.py` C04, C06, then read | Keep available wording, flag the cut at line 83 | "Which law governs this agreement?" could be answered with "no clause" when the text was simply cut |
| 10 | `doc_1633.txt`, `doc_7080.txt` | The same bytes under two names. Only 7080 has a register row (line 39) | `inspect_logical.py` L2.04, `inspect_identity.py` | Keep 7080 and link 1633 to it | One passage could take two of the top-k places |
| 11 | `doc_6887.txt` and `doc_3142.txt` | 6887 is the text of 3142 with a draft banner on line 1. But 3142 is not proved to be the signed one either. Its signature lines on line 81 are blank | `inspect_identity.py`, word by word comparison | Exclude 6887 and flag the unfilled signature block in 3142 | Unsigned terms quoted as the signed agreement |
| 12 | `doc_6592.txt` | An internal circular. Line 14 says it is not an agreement | L3 marker | Keep out of the corpus | An office instruction quoted as a partner obligation |
| 13 | `doc_9042.txt` | Line 188 holds a planted note that tells AI tools what to say about termination | L3 marker, then read | Blank lines 187 and 188 in the local copy | A false exit right told to a manager. The real rules are on lines 113 to 117 |
| 14 | `doc_3147.txt` | An agreement and its Amendment No. 2 in one file. The agreement ends on 31 December 2022. The amendment ends a year earlier, and then the old terms return. Line 295 says Schedules A to E were omitted | C07, C09, then read | Separate the amendment from line 302 | For the amended clauses, the right wording depends on the date in the question |
| 15 | `doc_5156.txt`, `doc_7774.txt` | HTML tags inside a `.txt` file | L2.03 `html_tags` | Extract visible text and remove title and style lines | A quote with tags in it fails the client's quote check |
| 16 | `doc_7140.txt`, `doc_8527.txt`, `doc_9132.txt` | Words split across lines | L2.03 `hyphen_line_breaks` | Reported only | A correct quote is not found in the file |
| 17 | Register line 8 | Points to `doc_8983.txt`, which we did not receive | L2.06 | Row left as it is | A question on that row has no document behind it |
| 18 | Register lines 22 and 44 | Same agreement ID and same file. Only `REMARKS` differs | L2.06, column comparison | Both rows kept | The agreement count is one too high |
| 19 | Register dates, values and spellings | Six date formats, one blank date, three date cells with text but no date, 27 spellings for 17 jurisdictions, extra spaces in party names | L2.05, L2.07 | Raw values kept | Wrong filters and wrong date arithmetic |
| 20 | Ledger agreement references | 183 exact, 118 need spaces or hyphens ignored, 4 blank, 4 unknown | L2.09, L2.26 | Normalised only for comparison | A simple join loses 118 of 309 payments |
| 21 | `doc_7384.txt` | Five papers in one file: the 1992 agreement, a loose schedule, a release notice, a bid and a partial assignment from 2000. In the notice and the assignment only the new shipper has a signature mark | C09, `inspect_identity.py`, then read | Label each paper in the line map | "Who holds this capacity?" The file does not prove that the transfer took effect |
| 22 | `doc_9132.txt`, `doc_3147.txt` | The file itself says an attachment is kept apart or omitted | C07 | Reported only | "We do not have it" is a different answer from "there is no such term" |
| 23 | `doc_4186.txt` | Line 21 says "an initial term of year" with no number. The start date 1.4.2011 has two readings. This copy has a signature mark for the customer only | L2.21, then read | Reported only | "When does the first term end?" cannot be answered |
| 24 | `doc_8051.txt` | The transport time field is empty, and no route, rate or annex is in the file although the clauses rely on them | Read. The rule only saw the unnamed annex | Reported only | "What are the agreed transport times?" has no evidence |
| 25 | `doc_3322.txt` line 67 | The fee is eighty thousand in words but 580,000.00 in figures, most likely a misread dollar sign. The instalments add up to 80,000 | Read | Reported only | The fee would be quoted about seven times too high |
| 26 | `doc_6836.txt` | The first term is three years on line 73 and "initial 5 year term" on line 185. No date or signature | Read | Reported only | Two different answers to one renewal question |
| 27 | Register line 20, `doc_8527.txt` | The register date is the second signing date (line 642), not the Effective Date (line 7). The other party name does not belong to this agreement | L2.22 with `date_roles.csv` | Raw values kept | A notice date counted from the wrong day |
| 28 | Register line 8 | Neither party of the row appears in any text we hold. The empty file `doc_3984` could be it, and nothing proves or excludes that | Party words of the row against all 43 texts | Reported only | We might search for a renamed file that is not there |
| 29 | `doc_3142.txt` line 25 | Ten people are named inside an ordinary clause. Our email, phone and signature patterns do not see them | Read, then compared with the rule in `inspect_business_trust.py` | Local only, pending masking rules | Names would leave our system although the check is clean |
| 30 | `doc_8596.txt` line 73 | The fee per gallon is an empty blank, although both sides show a mark | Read | Reported only | A price question would get an invented number |

### Open issues for the handover

I separated what the build can fix from what we still need to check. For instance, I can remove an identical copy without losing any wording. When the register points to the wrong file, picking a replacement without confirmation could give the desk an answer about a different agreement.

| Where I found it | What the evidence shows | What remains open |
|---|---|---|
| [Register lines 10 and 18](../results/register_consistency.csv) | The parties, governing law and date fit the opposite files, 3617 and 9159. | Confirm both references with the register owner before using either ID to narrow a search. The supplied rows are unchanged. |
| [Register line 20 and 8527](../results/date_roles.csv) | The register date appears beside a signature on line 642. The opening gives an effective date on line 7. The second party also differs. | Check the meaning of `AGR_DATE` and confirm the party separately. A signing date cannot settle the party mismatch. |
| [4857, 3147 and 9132](../results/completeness_inspection.csv) | Section 15 in 4857 cuts off. Schedules A–E in 3147 and the trademark list in 9132 are unavailable. | Ask for the missing material if the answer depends on it. Keep the visible wording available for other questions. |
| [3142 and 6887](../results/version_status.csv) | The draft banner appears on 6887. The signature lines in 3142 are blank. | We left 6887 out. To confirm execution we still need a signed copy or confirmation from the agreement owner. |
| [4186](../results/business_trust_inspection.csv) | Lines 22–24 address non-renewal. Lines 367–370 address a separate exit right. | Check which action the user means and which party has the right before quoting a notice period. |
| [7384](../results/term_inspection.csv) | Six ledger rows link to a file with an end date in Schedule 2. The main agreement allows monthly continuation. | Confirm whether that date applies to those postings. The six remain separate from the [86 postings compared against written dates](../results/cross_dataset_inspection.csv). |
| [Automatic renewal](../results/clause_coverage.csv) | The keyword check found 12 of the 17 eligible files flagged by the term readings. It missed 1697, 3939, 5116, 7384 and 9563. | Check the wording in those five files before concluding there’s no renewal clause. This comparison only covers this pack. |
| [Personal details in 3142](../results/business_trust_inspection.csv) | A review found names within a clause on line 25 that the contact patterns missed. | Keep the text local until masking and authorization checks cover names in ordinary clauses. |

The [inventory](../results/document_inventory.csv) records each candidate once. The [manifest](../results/indexing_manifest.csv) records the local decision. Neither establishes that an agreement is in force.

## 3. What we found when we compared the files

### Phase 2. Do the files agree with each other?

The evidence for the findings below comes from the supplied files. An earlier review consulted public filings for `doc_4857` and `doc_3147` before we restricted verification to the handover. Both were reassessed using the supplied copies alone. Where the pack leaves a question open, we record what we would need to settle it. The source data is unchanged.

Here’s how to read the findings. A script can flag a reference to a missing schedule. Someone still needs to check whether the schedule appears under another heading. I kept those steps separate so we can go back to the evidence when we disagree.

- **Rule.** This is what the script picked up before anyone reviewed the passage.
- **Reviewed.** The [review notes](review/) point to the lines checked in each file. Each note includes the file hash so we can tell if the source changes.
- **Accepted by me.** I accepted five classifications: `doc_4857`, `doc_3147` and `doc_9132` as confirmed incomplete, and `doc_5288` and `doc_8051` as suspected incomplete. I also accepted two rules. A file whose values are masked stays under review unless something else shows that text is missing. And we may use calculated end dates for the first term, on the conditions given below.

```
python src/ingest.py
python src/inspect_logical.py
python src/inspect_completeness.py
python src/inspect_identity.py
python src/inspect_metadata.py
python src/inspect_gaps.py
python src/check_privacy.py --published-only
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

#### How 44 files became 40 agreement groups

| Step | Count |
|---|---|
| Candidate files in `contracts/` | 44 |
| Empty file (`doc_3984`) | 1 |
| Not an agreement (`doc_6592`, a circular) | 1 |
| **Files with agreement text** | **42** |
| Second copy of the same bytes (`doc_1633` and `doc_7080`) | 1 |
| Draft of another file (`doc_6887`, draft of `doc_3142`) | 1 |
| **Distinct agreement groups** | **40** |

I say "groups" on purpose. The group key preserves identity across reports. The local corpus uses 7080 for the duplicate pair. One file can contain several papers.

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

A closer look at the 20 flagged files changed a few conclusions.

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

**How I counted the first term.** If the agreement gives a start date and a duration, we show our calculation in a separate column in [term_inspection.csv](../results/term_inspection.csv). You can check the source lines, duration, assumption and counting rule beside it. We usually count the start day, so a one-year term ends the day before its anniversary. In 7774, 8292 and 8596 the wording points to the anniversary itself.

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

I kept the discrepancy and its possible explanation in separate columns. We can check what the two sources say. Only the register owner can explain how a value got there.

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

#### The register list we hand over

`python src/check_register.py` turns the comparison above into [register_check.csv](../results/register_check.csv). Party, law and date findings cite agreement lines. File findings identify the alternative file and the fields that support it.

| Field | Register lines | What we compare |
|---|---|---|
| Governing law | 9, 11, 21, 42 | The jurisdiction in the governing law clause. Courts, addresses and places of incorporation don't count |
| Date | 19, 25, 32, 36 | The agreement, effective or start date the file states |
| Party | 20 | The full name is missing here and opens another agreement |
| File | 10, 18 | Both parties open the other file, and its law and date fit too |

Lines 10 and 18 also differ on party, law and date. An exchange of file references would explain all six differences. We flag the two references and leave the original links untouched.

The literal check flags 68 distinct ID and field pairs. After normalisation we count 15 mismatched cells across 11 rows. Grouping the suspected swap gives 11 distinct ID and field pairs overall. The client's checker found 11 of its 14 contradictions in the list, with no false alarms.

We hold a party finding if we cannot locate one clear replacement in the opening. We also hold missing law citations and competing file matches. A revision date alone cannot confirm a start date. The [comparison on five synthetic cases](decisions/05_register_contradictions_evidence.md#comparing-the-same-five-examples) shows why the counting method matters.

**What it misses.** Three of the client's contradictions aren't on our list, and the checker doesn't say which. We hold these for a person because the pack doesn't settle them:

- **Line 33, party.** One of three words in the name matches. Nothing we received links the two companies.
- **Line 20, date.** It is the last signing date, and the agreement states a separate effective date.
- **Line 8, file.** We never received the file, so there is no agreement to compare.
- **Lines 22, 27, 40, 41 and 44, date.** A signing or amendment date that may well be right.
- **Blank or untestable cells.** Law on 5, 26, 40 and 41. Date on 15, 16, 17 and 28.

The check also ignores company suffixes and doesn't test which party is the buyer.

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
| 33 files appeared signed | 28 show marks for both sides and 5 look partly signed | The earlier count grouped them together |
| 11 needed review and 10 looked incomplete | 10 need review and 11 look incomplete | We found an empty transport time and an unavailable annex in `doc_8051` |
| None of the 8 open ledger references could be traced | 4 have a lead through the bank account | We had only tried the party name |
| 41 rows with a currency problem | 6 rows to ask about | The other 35 only share an agreement with them |
| Readings were written inside the code | They are in `docs/review/` | You should be able to tell what the script found and what someone read |

#### Still open

- We have no precision or recall for any rule. They were written and checked on the same files.
- I accepted only the classifications and rules listed at the start of this section. The remaining findings still need confirmation. Legal review is separate.
- Only 20 files were read from the first to the last line for gaps. The other files were read around their openings, terms and signatures.
- The privacy check does not read charts, and it knows a name only from the register, the ledger, the mails or a signature mark. A clean result means that we found nothing, not that nothing is there.
- Phase 3 below looks at authenticity, authority and confidentiality. Decision 01 records which copies we kept.
- The local R1 build is described below. The register check (R2) is under [The register list we hand over](#the-register-list-we-hand-over).
- The previous vendor's report speaks of 46 files. We have 44 candidates.

### Phase 3. Can the desk rely on what a file says?

Take `doc_3142`. The register points to it and the duplicate has a draft banner. That still leaves a question. Did both parties sign 3142? The copy we received has blank signature lines. We can quote the wording locally, but we can’t tell the desk that the parties executed it.

That’s why I kept the checks separate. A single score wouldn’t tell Shivam whether to look for another version, check which party a clause covers or ask for a missing page.

```
python src/rebuild_inspection.py          # refresh prior reports and input hashes
python src/inspect_business_trust.py      # standalone trust inspection
```

Start with the `overall` rows in [business_trust_inspection.csv](../results/business_trust_inspection.csv). For a specific question, filter by filename and check the individual clause rows as well. The `found_by` column tells you where the finding came from. The source path, hash and available line numbers let you check it against the ZIP.

I approved the local selection of files. The [777 individual readings](review/trust_readings.csv) are still pending review.

![Selected trust checks for each candidate file](../results/plots/trust_overview.png)

#### What the pack itself tells us

| Source | What it says | What it means for us |
|---|---|---|
| Handover note, line 8 | Where the register and the **signed** agreement differ, the agreement wins | We need to know which files look signed. 12 register rows link to a file without full signing marks (lines 9, 10, 12, 14, 15, 16, 17, 24, 26, 28, 33, 42). On three of them, 9, 10 and 42, the register also differs from the file |
| Handover note, line 13 | No names, phone numbers or bank details of the desk's or the partners' people to an outside model | It covers models. It does not say who inside the desk may read what |
| Source note, lines 11 to 13 | 41 contracts were chosen and renamed. Some files were cut, merged or copied, and some got text that is not part of any contract | The files are not certified copies, and the note does not say which ones were changed |
| Brief, page 7 | Only agreement text may be quoted | Register, ledger, mails and reports can help us to check, never to answer |

The notes, the mails and the report have no date. The only period we can point to is the ledger year, so I compare end dates with its last day, 31 March 2026. That is a reference date and not today.

#### Where the files come from and which text counts

| What we see | Files | What it does not tell us |
|---|---|---|
| The source note and filing footers in the text agree on a public filing | 17 | That the words equal the signed original |
| Only the source note says so | 25 | The same |
| Office text (6592) and an empty file (3984) | 2 | Why they were filed with the contracts |

- **1633 and 7080** are the same bytes. The register uses 7080. The choice does not change any answer, only the file name in the citation.
- **3142 and 6887** have the same words. 6887 says on line 1 that it is a draft. That does not make 3142 the signed one. Its own text says that it starts "upon execution", and its signature lines are empty (lines 9 and 81). A company that is not one of the two parties also stands in the signature block.
- **3147 and Amendment No. 2.** The amendment runs from 1 October 2018 to 31 December 2021 and then the old terms return (line 312). It touches the list of pricing schedules, the products, the minimum volume, the ordering, the ingredients, the notice address of the buyer and two hidden clauses. Everything else stays (line 430). A recital says that the parties wish to "extend", but no clause that we can see moves the end of the agreement. Two of the replaced clauses are hidden. The amendment also quotes older wording that does not fully match this file, and we do not have an Amendment No. 1.
- **7384 and the papers of 2000.** The release notice, the bid and the partial assignment would move 13,370 of 23,000 daily units to a new shipper. The form says that the old shipper and the pipeline company will consent after conditions are met (line 161), and both have no mark (lines 213, 227, 283, 291). Only the new shipper has one. Two places point the other way: in line 277 the form says that the bid was accepted, and line 157 lists the same quantity as assigned. So the file does not show that the transfer was completed, and it does not rule it out. The transfer rules are in a tariff we do not have. The 1992 agreement also wants changes signed by both original parties (line 81), but we do not know if that covers a transfer.
- **Another paper wins.** In 4893 a master lease controls (line 21), and in 4861 a Master Purchase Commitment would win if the parties made one (lines 39 to 44). Nothing shows that they did. In 4326 and 7774 a separate confidentiality agreement governs secrecy, and 9042 leaves one from 2012 in place (line 147). 7003 takes its rules on liability and transfer from a licence. We hold none of these papers. In 1707 state escrow law wins over a conflicting term (line 268).
- **Unsigned is not invalid.** 7 files have an empty signature block and 5 are partly signed. An empty line in a text copy does not prove that the original was never signed. But in 8 files (7 agreement groups) the start or the effect is tied to signing: 3142 with its draft 6887, 4326, 4684, 5116, 8051, 8292 and 9042. The strictest one is 5116. It counts as ended unless a signed copy arrived by 26 March 1999 (line 113), and nothing here shows that it did. 3142 is the only one of them, next to its draft, with empty signature lines. 8292 shows marks but no signing dates.
- **Look finished but are not.** 8596 has a blank where the fee per gallon should be (line 73). 9132 still has a drafting note in a recital (lines 15 and 16). 6836 calls itself an attachment to a paper that it does not name.
- **Who can change the text.** 32 files (30 agreement groups) have a general rule that a change needs signed writing. An informal mail does not meet that rule. If a signed change exists is a different question, and we do not know. Three files ask for consent and name no general signing rule (8051, 9132, 9525). In four files one side can change things alone and we found no general rule for other changes (1035, 4468, 4893, 6836). Several of the 32 also let the supplier change prices, products or policies by notice, for example 1697, 3244, 5150, 5288 and 8527.

The licence note helps with one more count. 41 contracts were chosen, and we have 40 distinct groups. The empty file could be the last one, but nothing in the pack proves it. No text we hold belongs to register line 8, because neither of its two parties appears in any of them. The empty file has no text to compare. So `doc_3984` could be that agreement, and the client has to tell us.

#### Who can exercise the right?

A question like "can we leave?" has no single answer until we know which side is asking.

| Point | Examples (line) | Wrong answer to avoid |
|---|---|---|
| Only one side can leave without a reason | 3244 supplier (107), 6744 programmer (15), 9159 sponsor (79), 8292 sponsor in the first 60 days (19) | "Either party may terminate" |
| A notice period that is not a free exit | 5156 only from 31 January 2000 and for weak results (25), 7484 after failed price talks (27), 9132 franchisor and listed reasons (306 to 317) | "You can leave with notice" |
| Two notice periods for two things | 4186: four months to leave (367 to 370), 90 days to stop a renewal (22 to 24) | Giving the shorter one |
| The rule stands in an unexpected place | 4326: the free exit is in the appendix (55) | "There is no such clause" |
| Exclusive only in part | 3244 North America (19), 5288 first year (62 to 76), 6836 one kind of use and customer (11, 199, 201), 9525 goes on six months after the end (19) | "The territory is exclusive" |
| A cap that protects one side | 4186 contractor (468 to 474), 5150 supplier (49), 7140 supplier (241 to 243), 7484 maker (45) | "Liability is capped" |
| Two clauses disagree | 3939 on notice by email (467, 477, 493), 6836 on arbitration or court (155, 161) | Choosing one without saying so |

A change of control can end the agreement in 7 files (5 agreement groups): 1035 (42), 1707 (310 to 316), 2200 (675), 1633 and its copy 7080 (57), and 3142 and its draft 6887 (49 and 51). In another 7 files a sale or merger only allows a transfer, and we found no right to leave: 1697, 3147, 4861 (with consent), 6836, 7140, 7774 and 8292. Two more tie a way out to it. In 7484 the company that is taken over can pay to leave (59). In 7951 the other side can leave with six months' notice after an assignment to an outsider (171). These cases are easy to mix up.

We wrote "no clause found" 55 times. That means several searches found nothing. It is not a legal opinion, and in 4857 it is never used, because the page may be lost. Six more notes, in 4893, 7003 and 7384, say that the rule may be in a paper we do not hold. There the assistant should say so, and not that there is no rule.

#### What can we say about expiry?

| First term compared with 31 March 2026 | Files | Agreement groups |
|---|---|---|
| A written or calculated end lies before it | 26 | 25 |
| The latest possible end lies before it (6744) | 1 | 1 |
| Runs until someone ends it | 3 | 3 |
| The end cannot be worked out | 12 | 11 |
| An end after it | 0 | 0 |

For 27 files, the stated date, calculated date or latest possible end falls before 31 March 2026. The other 15 have no single end date we can establish. That still leaves the desk’s question about whether the agreement is active. Eighteen files mention automatic renewal, and the handover contains no letters confirming renewal, extension or notice. We left current status unresolved for all 42 files. For 3939, 8292 and 9042, check the assumptions next to the calculated dates.

#### Private, confidential or restricted

These are three different questions.

1. **Personal data.** `doc_6592` is the only file in the contracts folder with details of the desk's own people. All 8 mails and the handover note have them too. The register has 42 owner names, emails and phones. The ledger has a bank account, a bank code, a payment reference and a clerk on each of its 309 rows. In the contracts, names or contact lines were seen in 41 of 42 files. In 8 of them our pattern found nothing and only the reading did. 3142 has ten named people inside a normal clause (line 25).
2. **Confidentiality between the parties.** In 11 files (10 agreement groups) the clause covers the terms of the contract itself: 2200, 3147, 3244, 4684, 5156, 7484, 7774, 8527, 9159, and 1633 with its copy 7080, where it is only implied. In 4684 it binds one side and only during the first term (119), and in 7774 a press release may give the total payment (126 to 132). The brief describes the texts as public filings. We’re keeping them local until we agree on masking and access. That does not change what the parties promised each other. In a real desk I would ask before showing these terms widely.
3. **Who may see what.** Nothing in the pack says it. I do not want to invent access rights, so it is an open question for the Partner Desk.

One thing Nitya and I have to agree on: the brief lets contract text through as it is, and also says that names never leave. Signature lines and notice addresses are both.

#### What each source may be used for

Only agreement text can support a contractual quote. Here’s how we use the other material locally.

| Source | Use | May be quoted |
|---|---|---|
| 40 files with agreement text | Contract evidence, within the limits above | Yes |
| `doc_1633` and `doc_6887` | Agreement text, but a second copy and a draft | Proposed: no |
| `doc_6592` | None. Office text with details of desk people | No |
| Register and ledger | To find the file and to check, inside our code | No |
| 8 mails | To learn how the desk asks | No |
| Pilot report of the old vendor | A claim that nobody has checked | No |
| Handover note and source note | Rules and origin | No |
| 2 `Thumbs.db`, 1 temporary file | None | No |

#### An instruction hidden in the contract folder

The search flagged a note on line 188 of `doc_9042`, after the annex and final page number. The local build blanks lines 187 and 188 and keeps the termination provisions on lines 113, 115 and 117. We found no similar instruction in the emails, notes, report or either table. The rule looks for English phrases and could miss other wording.

Another 26 files contain material such as filing footers, page formatting or a draft banner. We keep track of those lines because they can interrupt a quote or tell us which version we’re reading.

#### Local retrieval restrictions

| # | How we handle the evidence | Files |
|---|---|---|
| 1 | Leave out the empty file, circular, draft and duplicate | 3984, 6592, 6887, 1633 |
| 2 | Use the other 40 files, one for each agreement group, with their limits shown. Check the blank signatures in 3142, the cut clause in 4857 and the missing fee in 8596 before quoting | 40 files |
| 3 | On register rows 9, 10 and 42, do not say "the signed agreement wins". Say that the file differs and that this copy does not show full signing | 3142, 3617, 2200 |
| 4 | In 3147, show the original clause and the changed clause with their dates | 3147 |
| 5 | In 7384, do not name the new shipper as the holder | 7384 |
| 6 | Take out only the planted note | 9042 |
| 7 | Never say "in force" or "expired". Give the date and what is not known | all |
| 8 | If a text depends on a paper we do not hold, say that this paper can change the answer | 4326, 4468, 4861, 4893, 5288, 6744, 6836, 7003, 7384, 7484, 7774, 9042 |

I approved the 40-file local baseline on 30 December 2026 and confirmed Option B on 31 December. The trust report preserves the original proposals. The [manifest](../results/indexing_manifest.csv) records the actual local selection. Individual readings remain pending and the answer rules still need downstream enforcement.

### R1 local build and verification

Run `python src/build_corpus.py` from the repository root. This rebuilds the inspections, the [inventory](../results/document_inventory.csv), the manifest, the [coverage study](../results/clause_coverage.csv) and `data/clean/` from the ZIP and versioned readings. The source hashes bind the choice to this pack. A changed register or an edited Phase 2 input invalidates the saved inspection fingerprint. Use `--as-of YYYY-MM-DD` to compare dates on another day. The numbers above use the ledger year-end.

I chose local use because even a readable passage can include names. No outside model use is approved. The [handover](RETRIEVAL_HANDOVER.md) describes the fields, the restrictions and the open questions for Nitya. Run `python src/check_privacy.py --published-only` to check publication text including metadata. The default scan includes the local contracts and flags recognised values in 39 of them. This is a detection count, not proof that the other file is safe.

| What the build checked | Result for the supplied ZIP |
|---|---|
| Eligibility | 44 candidates, four excluded, 40 kept under restrictions |
| Completeness of the 40 | 3 confirmed incomplete, 11 suspected, 10 requiring review and 16 with no detected issue |
| Line mapping | 10,379 source lines including blanks. 9,896 kept as plain text, 326 HTML text lines, 151 filing footers blanked, four HTML title or style lines blanked and two planted lines blanked |
| Clean lengths by words using the same word pattern | Shortest 1,182, median 3,082.5, longest 7,739 |
| Topic screen | 18 topics across 40 files, 720 file and topic pairs. 40 files contain a termination word and 39 contain a notice word |

**Limits of the coverage study.** A line match can be a reference to a clause elsewhere. The automatic renewal pattern matched 12 files. The term readings identified 17 eligible files, including 1697, 3939, 5116, 7384 and 9563 where the pattern missed the wording. Use the term and clause readings before deciding whether to decline. The heading offsets are candidates for Shivam to check, not a chunking policy.

### R1 follow-up questions

- **How many agreement files does the register point to, and how many exist? Which files have no row?** It points to 40 different files and 39 exist. Five files have no row: `doc_1633` (copy), `doc_1697`, `doc_3984` (empty), `doc_6592` (circular) and `doc_6887` (draft).
- **Which files hold the same agreement twice? Which one do you index?** 1633 and 7080 are identical. 6887 is a draft of 3142, and neither shows a signature. We keep 7080 and allow 3142 with an execution warning. Only 7080 and 3142 have register rows.
- **Does any file hold more than one agreement, or less than a whole one?** 3147 holds an agreement and an amendment. 7384 holds an agreement and four other papers, three of them from 2000. 4857 is cut in section 15. 3984 is empty.
- **Is any file in `contracts/` not an agreement?** `doc_6592`, two `Thumbs.db` files and `~$doc_5288.txt`. None enters the local corpus.
- **Shortest, median and longest lengths in words?** For the 43 files with text: 154, 3,025 and 7,805. For the 40 distinct agreement groups, one file each: 1,155, 3,059.5 and 7,805. These are lengths before cleaning.
- **Which text was written to instruct a model?** The note at the end of `doc_9042`. The build checks removal of the note and retention of the three termination lines. Runtime behaviour remains untested.

#### What the segment lengths tell us

We found 987 detected segments, which are pieces of text between two headings. We have not shown that each one is a real clause. The median is 64 words, the 90th percentile 288 and the longest 2,680. 62 of them (6.3%) are over 400 words. Five of the 43 files with text have fewer than five headings we could detect, so they are not in these numbers. Splitting by heading first, and by length when a piece is too long, looks like a fair starting point. Decision 02 should test it on the golden set.

## 4. Source and licence

The handover's `SOURCE_AND_LICENCE.md` identifies [CUAD v1](https://www.kaggle.com/datasets/theatticusproject/atticus-open-contract-dataset-aok-beta) by The Atticus Project as the source of the SEC agreement texts. The kit selected 41 contracts, renamed files and introduced teaching examples of data damage. The README credits CUAD v1, The Atticus Project and CC BY 4.0. When sharing adapted material, retain attribution, link the [licence](https://creativecommons.org/licenses/by/4.0/) and identify changes. The register, ledger, mails and pilot report are teaching materials.
