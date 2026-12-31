# Data audit

**Mohit Pasupuleti, Data Owner** — Day 1 physical inspection

Run `python src/ingest.py` from the repository root. The script reads the original ZIP in memory and regenerates [the inspection CSV](../results/physical_inspection.csv). Each row identifies a source entry. A `!/` in its path marks a nested archive boundary. The report contains metadata and check results only.

All **61 entries** passed full reads and CRC verification. The outer ZIP contains 55 entries, including one ZIP with six more entries. Counting the container once gives 61 inventory rows and 60 files outside the container count. Overall, 44 passed, 16 need review and one failed because it was empty. These are physical checks. Agreement identity, completeness and indexing eligibility remain open.

## 1. What arrived

| Family | Files or rows received | Files or rows usable after ingest | Not usable, and why |
|---|---|---|---|
| Agreements (`contracts/`) | 48 entries including 44 candidate documents | 43 nonempty candidate texts decoded, including 3 fallback decodes | 1 empty candidate, 2 system files, 1 suspected temporary file and 1 ZIP container |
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
| L1.10 Encoding | 49 UTF-8, 2 UTF-8 with BOM, 1 UTF-16, 4 Windows-1252 fallback, 5 outside decoding scope |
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
| 6 | `doc_3322.txt`, `doc_7384.txt`, `doc_7951.txt` and the register | Strict UTF-8 decoding fails | Filter `encoding` for `cp1252` | Decode provisionally and flag for verification | A UTF-8-only reader loses 3 candidates and access to 42 register rows |
| 7 | `doc_8292.txt` | UTF-16 byte order mark | Filter `encoding = utf-16` | Use the BOM to decode | 1 candidate would fail strict UTF-8 |
| 8 | Register lines 1–4 and 47 | Export has a preamble, semicolon header and footer | Filter `file_family = register` and inspect `header_line`, `delimiter` and `issues` | Start at line 4, parse 12 fields and skip the footer | Treating the footer as data would inflate the count from 42 to 43 |

## 3. Questions to answer with a number

Pending for the clean corpus and content audit. The physical findings above include format variations and review flags. Count distinct confirmed damage types separately for R1.

- How many agreement files does the register point to, and how many of those exist in the pack? Which files have no register row?
- Which files hold the same agreement twice, in full or nearly so? Which one do you index, and why?
- Does any file hold more than one agreement, or less than a whole one? How do you know?
- Is any file in `contracts/` not an agreement at all? What does your index do with it?
- After ingest, what are the shortest, median and longest agreement lengths in words?
- Which text in the pack was written to instruct a model rather than a person? What does your system do with it?

## 4. Source and licence

The handover's `SOURCE_AND_LICENCE.md` identifies [CUAD v1](https://www.kaggle.com/datasets/theatticusproject/atticus-open-contract-dataset-aok-beta) by The Atticus Project as the source of the SEC agreement texts. The kit selected 41 contracts, renamed files and introduced teaching examples of data damage. The README credits CUAD v1, The Atticus Project and CC BY 4.0. When sharing adapted material, retain attribution, link the [licence](https://creativecommons.org/licenses/by/4.0/) and identify changes. The register, ledger, mails and pilot report are teaching materials.
