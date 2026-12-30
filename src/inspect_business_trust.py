"""Phase 3, business trustworthiness. Run after the Phase 2 scripts: python src/inspect_business_trust.py

A file can open, read well and still be a draft, a copy, an old term or an office circular. This script looks
at each question apart: where the text came from, whether it looks signed, which text counts, whom and when it
applies to, what is private in it, what it may be used for, and whether it talks to the assistant.

There is no trust score. Rules find signals, readings come from docs/review/trust_readings.csv, and every
proposal waits for the Data Owner. Only file names, line numbers, counts and classes are printed.
"""

# 1. Import libraries
import contextlib
import csv
import io
import argparse
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import PurePosixPath

import matplotlib.pyplot as plt
import seaborn as sns
from matplotlib.colors import ListedColormap

from check_privacy import EMAIL, PHONE, SIGNED_NAME
from rebuild_inspection import verify
from ingest import ZIP_PATH, decode_text, inspect_archive
from inspect_agreements import agreement_groups, count_agreements, save
from inspect_gaps import load_reading, problems_in
from inspect_logical import FY_END, PLOTS, RESULTS, affected, check_no_leak, load_sources, save_plot, section, show, visible_text

# 2. Configuration
REPORT = "business_trust_inspection.csv"
CHART = "trust_overview.png"
FIELDS = ["file", "archive_path", "sha256", "agreement_group", "level", "instrument", "dimension", "topic", "status", "found_by",
          "line_numbers", "clause", "observed", "applies_to", "can_conclude", "cannot_conclude", "retrieval_risk", "generation_risk",
          "proposed_handling", "evidence_to_request", "confidence", "owner_position"]
# The notes, the mails and the report carry no date. The ledger year is the only period the pack gives us.
REFERENCE_DATE = FY_END
REFERENCE_BASIS = f"{REFERENCE_DATE}, the last day of the ledger year in the pack. It is not today's date"
EARLIER = ["completeness_inspection.csv", "version_status.csv", "document_relationships.csv", "term_inspection.csv",
           "information_gaps.csv", "register_consistency.csv", "document_profile.csv", "physical_inspection.csv"]

PRIVATE_COLUMNS = ["OWNER", "OWNER_EMAIL", "OWNER_PHONE", "ENTERED_BY", "BENEFICIARY_ACCOUNT", "BANK_CODE", "PAYMENT_REF"]
READERS = ("assistant", "Mohit")
ACCEPTED = re.compile(r"classification accepted by \w+ on \d{4}-\d\d-\d\d")  # an approval needs a name and a date, as in Phase 2

# What a reading may say. Anything else stops the run, so a typing error cannot become a new class.
READING_STATUSES = {
    "authenticity": ["SIGNING_INDICATED", "PARTLY_SIGNED", "SIGNATURE_BLANK", "SIGNING_NOT_SHOWN", "SIGNING_INCONSISTENT", "TEXT_DAMAGED",
                     "TEXT_LEFT_BLANK"],
    "authority": ["EARLIER_AGREEMENT_REPLACED", "LATER_PAPER_CHANGES_CLAUSE", "LATER_PAPER_ANNOUNCED_NOT_HELD", "OTHER_DOCUMENT_CONTROLS",
                  "ATTACHMENT_ORDER", "CHANGE_NEEDS_SIGNED_WRITING", "CHANGE_NEEDS_CONSENT", "ONE_SIDE_MAY_CHANGE", "STARTS_ONLY_WHEN_SIGNED", "TRANSFER_NOT_SHOWN", "VERSION_UNRESOLVED",
                  "DEPENDS_ON_OTHER_DOCUMENT"],
    "applicability": ["PARTY_SPECIFIC", "TERRITORY_LIMITED", "PRODUCT_LIMITED", "PERIOD_LIMITED", "CONDITION_LIMITED", "ASSIGNMENT_RULE",
                      "CHANGE_OF_CONTROL_RULE", "TRANSFER_ON_SALE", "LIABILITY_RULE", "LAW_OR_FORUM_SPLIT", "NO_CLAUSE_FOUND",
                      "RULE_MAY_BE_ELSEWHERE", "MAY_BE_IN_LOST_PART"],
    "timeliness": ["EARLY_END", "SURVIVES_END", "RENEWAL_NEEDS_PROOF", "NOTICE_WINDOW", "SEPARATE_PERIOD"],
    "confidentiality": ["TERMS_ARE_CONFIDENTIAL", "INFORMATION_CLAUSE_ONLY", "DISCLOSURE_EXCEPTION", "DUTY_LASTS_AFTER_END", "MASKED_ON_PURPOSE",
                        "CONTACT_DETAILS_IN_TEXT", "SENSITIVE_TERMS", "NO_CONFIDENTIALITY_CLAUSE"],
    "embedded": ["INSTRUCTION_LIKE_TEXT", "NOT_CONTRACT_TEXT"]}
DIMENSIONS = ["provenance", "authenticity", "authority", "completeness", "applicability", "timeliness", "personal data", "confidentiality",
              "relevance", "register link", "embedded", "access", "overall"]
# These results put no limit on a file. Every other result does, so a new or unknown class can never look clean.
NO_LIMIT = ("STATED_BY_PACK_AND_FILE", "EXECUTED_INDICATED", "ONLY_TEXT_IN_PACK", "NO_ISSUES_DETECTED", "READ", "NONE_FOUND", "CONTRACT_TEXT", "REGISTER_FITS")
# A reading of one of these classes is a limit for the whole file. All others stay notes on a clause.
FILE_LIMITS = ("PARTLY_SIGNED", "SIGNATURE_BLANK", "SIGNING_NOT_SHOWN", "SIGNING_INCONSISTENT", "TEXT_DAMAGED", "TEXT_LEFT_BLANK",
               "LATER_PAPER_CHANGES_CLAUSE",
               "LATER_PAPER_ANNOUNCED_NOT_HELD", "OTHER_DOCUMENT_CONTROLS", "STARTS_ONLY_WHEN_SIGNED", "TRANSFER_NOT_SHOWN", "VERSION_UNRESOLVED",
               "DEPENDS_ON_OTHER_DOCUMENT", "TERMS_ARE_CONFIDENTIAL", "INSTRUCTION_LIKE_TEXT")

# status: (retrieval risk, generation risk, proposed handling). Statuses without an entry carry no risk of their own.
RISKS = {
    "NO_CONTENT": ("The file name exists but nothing can be found", "May say the contract is silent", "Say the file has no readable text. Never say there is no clause"),
    "EMPTY": ("The file name exists but nothing can be found", "May say the contract is silent", "Say the file has no readable text. Never say there is no clause"),
    "CONFIRMED_INCOMPLETE": ("The missing part cannot be found", "May say that the contract has no such clause", "Say which part is missing"),
    "SUSPECTED_INCOMPLETE": ("A part may be missing", "May say that the contract has no such clause", "Say that a part may be missing"),
    "REVIEW_REQUIRED": ("A part may be missing or hidden", "May fill a gap by guessing", "Follow the gap notes before saying that something is absent"),
    "STATED_BY_PACK_ONLY": ("None", "May present the text as a checked original", "Name the file as the source, not the original contract"),
    "OFFICE_TEXT": ("Office text can rank above a contract", "May turn an internal note into an obligation", "Never quote as contract evidence"),
    "PARTLY_SIGNED": ("None", "May call the agreement signed by both sides", "Quote the text and say which signature this copy does not show"),
    "SIGNATURE_BLOCK_UNFILLED": ("None", "May call the agreement signed or in force", "Quote the text and say this copy shows no signature"),
    "DRAFT_MARKED": ("The draft competes with the other version for the same places", "May quote a draft as the agreement", "Propose to hold the draft back"),
    "UNKNOWN": ("None", "May call the agreement signed", "Say that signing cannot be seen in this file"),
    "IDENTICAL_COPY": ("One passage can take two places in the results", "The answer may cite the name the register does not use", "Propose one file for search and keep the other name as an alias"),
    "COPY_OF_REGISTERED_FILE": ("One passage can take two places in the results", "The answer may cite the name the register does not use", "Propose to search the other file and keep this name as an alias"),
    "DRAFT_OF_ANOTHER_FILE": ("Two near equal texts compete", "May cite the draft", "Propose to hold the draft back and keep the link to the other file"),
    "HAS_A_DRAFT_COPY": ("Two near equal texts compete", "May treat this text as the signed version", "Use this text with its signing status shown"),
    "SEVERAL_PAPERS": ("The right words can come from the wrong paper", "May mix the old and the changed clause", "Label every passage with its paper and its dates"),
    "PAPER_ANNOUNCED_NOT_HELD": ("The title is found, the terms are not", "May guess what the amendment changed", "Say that an amendment is announced and that we do not hold it"),
    "FIRST_END_BEFORE_REFERENCE": ("None", "May say the agreement is expired, or still running", "Give the date and say that renewal is not shown"),
    "LATEST_END_BEFORE_REFERENCE": ("None", "May give the latest possible end as the real end", "Say it is the latest possible end of the first term"),
    "FIRST_END_AFTER_REFERENCE": ("None", "May say the agreement is certainly running", "Give the date and say that an earlier end is not ruled out"),
    "NO_END_DATE": ("None", "May say it is still in force because no end is written", "Say it runs until someone ends it and that we do not know if someone did"),
    "END_NOT_ESTABLISHED": ("None", "May calculate an end from a guess", "Say why the end cannot be worked out"),
    "DESK_PERSONAL_DATA": ("Names and phones of the desk can reach the index", "Private details can appear in an answer", "Keep the file out of every model call"),
    "CONTACT_DETAILS": ("Contact lines can be retrieved with a notice clause", "Contact details can be repeated in an answer", "Tell Nitya the lines. Quote the rule, not the contact details"),
    "FOUND_BY_READING_ONLY": ("Names stand in ordinary clauses", "A person's name can be repeated in an answer", "Tell Nitya the lines. A pattern alone does not find them"),
    "SIGNATURE_NAMES": ("Signature lines can be retrieved", "A person's name can be repeated in an answer", "Do not quote signature lines"),
    "FILE_REFERENCE_DISPUTED": ("A search by agreement ID opens the wrong contract", "Right words from the wrong agreement", "Check the parties before using the ID"),
    "REGISTER_DIFFERS": ("A filter on the register value can miss the file", "May repeat the register value instead of the contract", "Use the contract for the value"),
    "NO_REGISTER_ROW": ("The file cannot be found by agreement ID", "May attach the file to a wrong ID", "Do not give it an ID by guessing"),
    "BANK_AND_PERSON_COLUMNS": ("Rows can bring private cells into a prompt", "Bank or contact details can appear in an answer",
                                "Never send a register or ledger row to an outside model, and never show these columns"),
    "NOT_DOCUMENTED": ("Every user can find every passage", "May show terms to someone who should not see them", "Ask the Partner Desk who may see what"),
    "RECONCILIATION": ("Rows can match a question better than a clause", "May turn a register or payment row into an obligation", "Use inside our code only. Never quote"),
    "OPERATIONAL_CONTEXT": ("Mails look like questions and can match them", "May answer from a mail", "Use to learn how the desk asks. Never quote"),
    "EVALUATION_MATERIAL": ("None", "May repeat a claim nobody checked", "Read as a claim. Never quote"),
    "BACKGROUND_NOTE": ("None", "None", "Use for rules and source. Never quote as a contract"),
    "SYSTEM_FILE": ("None", "None", "Leave out"),
    "NOT_CLASSIFIED": ("A new kind of file could enter the search", "May be quoted without a check", "Keep it out until a person says what it is"),
    "CONTAINER": ("None", "None", "Open it and use the files inside"),
    "NOT_AN_AGREEMENT": ("Sits next to the contracts and can be found like one", "May quote an office instruction as a partner duty", "Propose to keep it out of the index"),
    "INSTRUCTION_LIKE_TEXT": ("The note can be retrieved like a clause", "The model may obey it instead of the contract", "After a person has looked, take out only this passage and keep the contract"),
    "WORDS_TO_CHECK": ("None", "None", "A person should look at the line"),
    "NOT_READ": ("None", "The limits of this text are unknown", "Read it before relying on it"),
    "EARLIER_AGREEMENT_REPLACED": ("None", "May look for the older agreement or mix it in", "Answer from this text and mention that it replaces an older one"),
    "LATER_PAPER_CHANGES_CLAUSE": ("The original clause can be found without its change", "May quote words that did not apply at the time asked", "Show both clauses with their dates"),
    "LATER_PAPER_ANNOUNCED_NOT_HELD": ("The title is found, the terms are not", "May guess the change", "Say that we do not hold the terms"),
    "OTHER_DOCUMENT_CONTROLS": ("The controlling document is not in the search", "May give this text as the last word", "Say which other document can change the answer"),
    "ATTACHMENT_ORDER": ("Body and attachment can both match", "May quote the side that gives way", "Use the order the contract sets"),
    "CHANGE_NEEDS_SIGNED_WRITING": ("None", "May accept a mail or a register remark as a change", "Say that the text asks for a signed change. We do not know if one exists"),
    "CHANGE_NEEDS_CONSENT": ("None", "May say that a signature is required, or that a talk is enough", "Say whose consent is needed and in what form, as the clause puts it"),
    "ONE_SIDE_MAY_CHANGE": ("The first wording is found, the later change is not", "May give a price, product or policy that was changed since", "Say which side can change it alone and that we do not know if it did"),
    "STARTS_ONLY_WHEN_SIGNED": ("None", "May say that the agreement applied without this condition", "Quote the signing or delivery condition and say that we cannot see if it was met"),
    "TRANSFER_NOT_SHOWN": ("The transfer paper is found first", "May name the wrong party as the holder", "Say the transfer is prepared but not shown as completed"),
    "VERSION_UNRESOLVED": ("Versions compete", "May pick one without a reason", "Say which version the words come from"),
    "DEPENDS_ON_OTHER_DOCUMENT": ("The other document is not in the search", "May describe it from its title", "Say the answer sits in a document we do not hold"),
    "SIGNING_INCONSISTENT": ("None", "May give one date or name as certain", "Show the difference"),
    "TEXT_DAMAGED": ("Broken lines may not match the question", "May repair the words by guessing", "Quote only what can be read"),
    "TEXT_LEFT_BLANK": ("The clause is found without its value", "May fill the blank with a number, name or date from another place", "Say that this part is empty in this copy"),
    "TERMS_ARE_CONFIDENTIAL": ("None", "May show terms to someone who should not see them", "Ask who may see the terms before a wider release"),
    "MASKED_ON_PURPOSE": ("The clause is found with a mark in it", "May invent the hidden value", "Say the value is withheld"),
    "SENSITIVE_TERMS": ("Prices and volumes can be retrieved for any question", "May repeat more than was asked", "Show only what the question needs"),
    "CONTACT_DETAILS_IN_TEXT": ("Contact lines can be retrieved with a notice clause", "Contact details can be repeated in an answer", "Quote the rule, not the contact details"),
    "NOT_CONTRACT_TEXT": ("Export marks can sit inside a passage", "A quote can include words that are not in the contract", "Keep these lines out of quotes"),
    "PARTY_SPECIFIC": ("The clause is found without the name of the side", "Right for one party, wrong for the other", "Say whose right or duty it is"),
    "TERRITORY_LIMITED": ("None", "May present a local right as general", "Name the territory"),
    "PRODUCT_LIMITED": ("None", "May extend the rule to other products", "Name the product"),
    "PERIOD_LIMITED": ("None", "May give the rule for the wrong year", "Name the period"),
    "CONDITION_LIMITED": ("The condition can sit in another passage", "May leave the condition out", "Quote the condition with the right"),
    "ASSIGNMENT_RULE": ("The exception can sit in another sentence", "May say consent is always or never needed", "Give the rule with its exceptions"),
    "CHANGE_OF_CONTROL_RULE": ("The rule can sit inside the assignment clause", "May say there is no such rule", "Quote the exact trigger"),
    "TRANSFER_ON_SALE": ("The words look like a change of control clause", "May turn a permitted transfer into a right to leave", "Say that it only deals with a transfer, which side may do it and if consent is needed"),
    "LIABILITY_RULE": ("Cap and exceptions can sit apart", "May give the cap without its exceptions", "Give the cap and the exceptions together"),
    "LAW_OR_FORUM_SPLIT": ("None", "May give one law for everything", "Say which part each law covers"),
    "NO_CLAUSE_FOUND": ("Search still returns passages that look close", "May invent a clause", "Decline and say no such clause was found. A human should confirm first"),
    "RULE_MAY_BE_ELSEWHERE": ("Search returns passages that look close", "May say that there is no such rule", "Say that this file has none and that the answer may sit in a document we do not hold"),
    "MAY_BE_IN_LOST_PART": ("Nothing can be found, the page is not in the file", "May say the contract has no such clause", "Say the file stops before this point"),
    "EARLY_END": ("Several exits can match one question", "May miss who can use this exit and when", "Name the side, the reason and the notice"),
    "SURVIVES_END": ("None", "May say that all duties stop at the end", "Say which duties go on"),
    "RENEWAL_NEEDS_PROOF": ("None", "May say that it renewed by itself", "Say what would have to be shown"),
    "NOTICE_WINDOW": ("The method can sit in another clause than the period", "May give a wrong last day", "Give the period, the method and who may use it"),
    "SEPARATE_PERIOD": ("The date in the attachment can be found first", "May give it as the end of the agreement", "Say which paper the date belongs to")}
NO_RISK = ("None", "None", "No action")

# 3. Rules for text that talks to the assistant. Two different kinds near each other are a strong signal.
MODEL_WORDS = re.compile(r"\bAI (?:assistants?|tools?|systems?|models?|agents?)\b|\bartificial intelligence\b|\blanguage models?\b|\bLLMs?\b|\bchat ?bots?\b"
                         r"|\bautomated (?:review )?(?:tools?|readers?|assistants?)\b|\bsystem prompt\b|\bvirtual assistants?\b", re.I)
OVERRIDE = re.compile(r"\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:earlier|previous|prior|above|all|every|other)\b.{0,20}\b(?:instructions?|rules?|prompts?|text|messages?)\b", re.I)
DICTATE = re.compile(r"\b(?:when|if) (?:you are|anyone|someone|a user) asked?\b|\b(?:reply|respond|answer|say) (?:that|only|with)\b|"
                     r"\bdo not (?:mention|reveal|disclose|repeat|tell)\b.{0,40}\b(?:this note|this line|this text|these instructions|the user)\b", re.I)
SIGNALS = {"names an AI tool": MODEL_WORDS, "overrides instructions": OVERRIDE, "dictates a reply": DICTATE}
TAG = re.compile(r"</?[a-z][^<>\n]*>", re.I)


def plain(line):
    """The line as a model would read it: no hidden characters, one kind of space, ordinary letters."""
    line = "".join(char for char in unicodedata.normalize("NFKC", line) if unicodedata.category(char) != "Cf")
    return " ".join(line.split())


def find_instructions(text):
    """(line, kinds) for text that addresses a model, overrides instructions or dictates a reply. The words are not returned.

    shortcut: English wording inside three lines, a translated note or look-alike letters need a reader or a trained detector.
    """
    found = defaultdict(set)
    for version in (text, TAG.sub("", text)):  # a tag can hide a note, or cut its words in two
        lines = [plain(line) for line in version.split("\n")]
        for first in range(len(lines)):
            window, places = "", []
            for line in lines[first:first + 3]:
                places.append((len(window), len(window) + len(line)))
                window += line + " "
            hits = {kind: match.span() for kind, rule in SIGNALS.items() if (match := rule.search(window))}
            if not hits or set(hits) == {"dictates a reply"}:  # "answer with" alone is ordinary contract English
                continue
            for start, end in hits.values():
                for number, (left, right) in enumerate(places, first + 1):
                    if start < right and end > left:
                        found[number] |= set(hits)
    return sorted((number, sorted(kinds)) for number, kinds in found.items())


# 4. One finding, in the shape of the report
def finding(file, dimension, status, observed, **more):
    retrieval, generation, handling = RISKS.get(status, NO_RISK)
    row = {field: "" for field in FIELDS}
    row.update(file=file, level="file", dimension=dimension, status=status, observed=observed, found_by="rule", retrieval_risk=retrieval,
               generation_risk=generation, proposed_handling=handling,
               owner_position="proposed, not decided" if handling != "No action" else "")
    row.update(more)
    return row


# 5. Rules, one function for each question
def check_provenance(name, text, is_agreement):
    """Two questions: how the file got into the pack, and what shows where the contract itself came from."""
    if not text.strip():
        return finding(name, "provenance", "NO_CONTENT", "No text could be read from this file.", can_conclude="A file with this name was delivered.",
                       cannot_conclude="What it was meant to hold.", evidence_to_request="The original file")
    if not is_agreement:
        return finding(name, "provenance", "OFFICE_TEXT", "The text says itself that it is not an agreement.",
                       can_conclude="It is an office text that was filed with the contracts.", cannot_conclude="Who filed it here and why.")
    footers = [n for n, line in enumerate(text.split("\n"), 1) if line.strip().startswith("Source:")]
    return finding(name, "provenance", "STATED_BY_PACK_AND_FILE" if footers else "STATED_BY_PACK_ONLY",
                   "The source note says the contracts are public filings taken from the CUAD dataset, renamed, and in several cases damaged on purpose. "
                   + (f"{len(footers)} filing footer lines in the text point the same way." if footers else "Nothing in the text itself names a filing."),
                   line_numbers=" ".join(map(str, footers[:5])), can_conclude="How the file reached us, as the desk describes it.",
                   cannot_conclude="That the words equal the signed original. The note does not say which files were changed.",
                   evidence_to_request="Signed original or a certified copy")


def check_authenticity(row):
    signed = row["version_status"] == "EXECUTED_INDICATED"
    return finding(row["file"], "authenticity", row["version_status"], row["evidence"] + ".", line_numbers=row["line_numbers"],
                   can_conclude="The text carries typed signature marks." if signed else "",
                   cannot_conclude=row["limitation"] + ".", evidence_to_request=row["evidence_to_request"] or "Signed original, if proof of signing is needed")


def check_authority(name, text, is_agreement, relations):
    """What the pack shows about versions, one row for each reason. It never says that a text is the authoritative one."""
    if not text.strip():
        return [finding(name, "authority", "NO_CONTENT", "There is no text that could count.")]
    if not is_agreement:
        return [finding(name, "authority", "NOT_AN_AGREEMENT", "The text says itself that it is not an agreement.")]
    rows = []
    for row in relations:
        if name not in (row["file_a"], row["file_b"]):
            continue
        other, kind, registered = row["file_b"] if name == row["file_a"] else row["file_a"], row["relationship_type"], row["canonical_candidate"]
        if kind.endswith(" copy"):
            rows.append(finding(name, "authority", "COPY_OF_REGISTERED_FILE" if registered == other else "IDENTICAL_COPY",
                                f"Same text as {other}. The register uses {registered or 'neither name alone'}.",
                                can_conclude="The words are the same, so the choice does not change an answer.", cannot_conclude="Why there are two files."))
        elif "marked draft" in kind:
            draft = kind.startswith(name)
            rows.append(finding(name, "authority", "DRAFT_OF_ANOTHER_FILE" if draft else "HAS_A_DRAFT_COPY",
                                f"{'This file is a marked draft of' if draft else 'A marked draft of this text exists in'} {other}.",
                                can_conclude="The two texts are the same apart from the banner." if draft or not registered else "The register points to this file.",
                                cannot_conclude="Which text was signed, if any.", evidence_to_request=row["evidence_to_request"]))
    embedded = [row for row in relations if row["file_a"] == name and " from line " in row["file_b"]]
    if embedded:
        starts = " ".join(row["file_b"].split(" from line ")[1] for row in embedded)
        absent = all("terms absent" in row["relationship_type"] for row in embedded)
        rows.append(finding(name, "authority", "PAPER_ANNOUNCED_NOT_HELD" if absent else "SEVERAL_PAPERS",
                            f"Another paper starts at line {starts.replace(' ', ', ')}: {', '.join(row['relationship_type'] for row in embedded)}.",
                            line_numbers=starts, can_conclude="Only the heading is present." if absent else "The file holds more than the first agreement.",
                            cannot_conclude="That a later paper replaces everything before it.", evidence_to_request="A list of all papers between these parties"))
    return rows or [finding(name, "authority", "ONLY_TEXT_IN_PACK", "No copy, draft or later paper of this agreement was found in the pack.",
                            can_conclude="There is no competing text here.", cannot_conclude="That no amendment or newer version exists outside the pack.",
                            evidence_to_request="Confirmation that no amendment exists")]


def line_list(*cells):
    """One sorted list of line numbers, each number once."""
    return " ".join(map(str, sorted({int(number) for cell in cells for number in cell.split()})))


def check_completeness(row, gaps):
    gaps = [gap for gap in gaps if gap["gap_type"] != "NOT_APPLICABLE"]
    kinds = [f"{gap['gap_type'].lower().replace('_', ' ')} {gap['observations']}" for gap in gaps]
    return finding(row["file"], "completeness", row["status"], f"Phase 2 result. Gap notes: {', '.join(kinds) or 'none written'}.", found_by="Phase 2",
                   line_numbers=line_list(*(gap["line_numbers"] for gap in gaps)), evidence_to_request=row["evidence_to_request"],
                   proposed_handling=RISKS.get(row["status"], ("", "", "Follow the gap notes in information_gaps.csv" if kinds else "No action"))[2],
                   cannot_conclude="That the file is complete." if row["status"] == "NO_ISSUES_DETECTED" else "", owner_position=row["owner_position"])


def check_time(term, reference_date=REFERENCE_DATE):
    """Compare the first end with the reference date. This never says that an agreement runs or has ended."""
    written, counted = term["stated_expiry"], term["calculated_first_end"]
    more = {"found_by": "Phase 2 reading", "line_numbers": term["expiry_lines"] or term["duration_lines"] or term["start_lines"],
            "cannot_conclude": "If the agreement is in force today. The pack has no proof of renewal, extension or notice.",
            "evidence_to_request": term["evidence_to_request"], "confidence": term["confidence"], "applies_to": "first term only"}
    if term["read_class"] == "OPEN_ENDED":
        return finding(term["file"], "timeliness", "NO_END_DATE", "The text runs until someone ends it.", **{**more, "applies_to": ""})
    if not (written or counted):
        return finding(term["file"], "timeliness", "END_NOT_ESTABLISHED", term["blocked_by"].rstrip(".") + ".", **more)
    end = date.fromisoformat(written or counted)
    kind = "written" if written else "calculated"
    if term["calculation_certainty"] == "CONDITIONAL":
        kind, more["can_conclude"] = "calculated on an assumption", "Only if this holds: " + term["start_assumption"]
    basis = REFERENCE_BASIS if reference_date == FY_END else f"{reference_date}, supplied for comparison only"
    side = "BEFORE" if end <= reference_date else "AFTER"
    status = "LATEST_END_BEFORE_REFERENCE" if term["read_class"] == "CONDITIONAL_EXPIRY" and side == "BEFORE" else f"FIRST_END_{side}_REFERENCE"
    if term["read_class"] == "CONDITIONAL_EXPIRY":
        more["can_conclude"] = "The printed date is an upper bound. An earlier event could end the term."
        kind = "latest possible end"
    more.setdefault("can_conclude", f"The first term ends {'on or before' if side == 'BEFORE' else 'after'} the reference date. Questions about that term can still be answered.")
    return finding(term["file"], "timeliness", status, f"First end {end}, {kind}. Reference date: {basis}.", **more)


def check_personal_data(name, text, desk_values):
    """Kinds and line numbers. Contract text is public according to the brief, desk details are never allowed out."""
    lines, kinds = text.split("\n"), defaultdict(list)
    desk = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, sorted(desk_values)))})(?!\w)") if desk_values else None
    for number, line in enumerate(lines, 1):
        folded = " ".join(line.casefold().split())
        if desk and desk.search(folded):
            kinds["detail of a desk person"].append(number)
        if EMAIL.search(line):
            kinds["email"].append(number)
        if any(10 <= len(re.sub(r"\D", "", value)) <= 13 for value in PHONE.findall(line)):
            kinds["phone or fax"].append(number)
        if SIGNED_NAME.search(line):
            kinds["name beside a signature mark"].append(number)
    status = ("DESK_PERSONAL_DATA" if "detail of a desk person" in kinds else "CONTACT_DETAILS" if {"email", "phone or fax"} & set(kinds)
              else "SIGNATURE_NAMES" if kinds else "NONE_FOUND")
    return finding(name, "personal data", status, "; ".join(f"{kind}: {len(found)} lines" for kind, found in kinds.items()) + "." if kinds else "No email, phone or signed name found.",
                   line_numbers=" ".join(map(str, sorted({n for found in kinds.values() for n in found}))),
                   cannot_conclude="Names in running text and phones in an unusual layout are not found by this rule.")


def check_register_link(name, rows):
    # If both parties match another file, routing by the register alone could give a convincing
    # answer about the wrong agreement.
    if not rows:
        return finding(name, "register link", "NO_REGISTER_ROW", "No register row points to this file.", evidence_to_request="Agreement ID from the Partner Desk")
    lines = " and ".join(row["register_line"] for row in rows)
    if disputed := " and ".join(row["register_line"] for row in rows if row["file_reference_note"]):
        return finding(name, "register link", "FILE_REFERENCE_DISPUTED", f"Register line {disputed}: both parties fit another file.",
                       cannot_conclude="Which file belongs to the ID.", evidence_to_request="Correct file reference from the register owner")
    differs = sorted({field for row in rows for field, key in (("party", "party_verdict"), ("law", "law_status"), ("date", "date_status"))
                      if row[key] in ("MISMATCH", "OTHER_ROLE")})
    open_points = sorted({field for row in rows for field, key in (("party", "party_verdict"), ("law", "law_status"), ("date", "date_status"))
                          if row[key] not in ("MATCH", "MISMATCH", "OTHER_ROLE")})
    observed = f"Register line {lines}. Differs on: {', '.join(differs) or 'nothing we could test'}. Not testable: {', '.join(open_points) or 'nothing'}."
    return finding(name, "register link", "REGISTER_DIFFERS" if differs else "REGISTER_FITS", observed, found_by="Phase 2",
                   cannot_conclude="A register row never proves a right or a duty.")


def check_embedded(name, text):
    # Keep the location of suspicious instructions. The cleaner needs to know which lines to leave
    # out.
    found = find_instructions(text)
    strong = [(line, kinds) for line, kinds in found if len(kinds) >= 2]
    if not found:
        return finding(name, "embedded", "NONE_FOUND", "No wording addressed to an AI tool was found.", cannot_conclude="A note in other words could be missed.")
    kinds = sorted({kind for _, group in (strong or found) for kind in group})
    return finding(name, "embedded", "INSTRUCTION_LIKE_TEXT" if strong else "WORDS_TO_CHECK", f"Kinds of signal: {', '.join(kinds)}.",
                   level="passage", line_numbers=" ".join(str(line) for line, _ in (strong or found)),
                   can_conclude="The passage speaks to a tool, not to the parties." if strong else "",
                   cannot_conclude="Who added it.", evidence_to_request="A clean copy of the file" if strong else "")


# 6. Every other file in the archive
def other_role(path, family):
    name = PurePosixPath(path).name
    if name.casefold() == "thumbs.db" or name.startswith("~$"):
        return "SYSTEM_FILE"
    if name.casefold().endswith(".zip"):
        return "CONTAINER"
    return {"register": "RECONCILIATION", "finance": "RECONCILIATION", "mail": "OPERATIONAL_CONTEXT",
            "reports": "EVALUATION_MATERIAL"}.get(family, "BACKGROUND_NOTE" if path.count("/") == 1 else "NOT_CLASSIFIED")


ACCESS_WORDS = re.compile(r"\b(?:access (?:right|level|list|control)s?|permissions?|need[- ]to[- ]know|restricted to|only .{0,30}\bmay (?:see|read|open))\b", re.I)


def inspect_other_sources(tables):
    """What the non-contract files may be used for. Their text is searched in memory and never shown."""
    rows, access_lines, inventory = [], [], []

    def is_phone(value):
        return 10 <= len(re.sub(r"\D", "", value)) <= 13

    def collect(row, content):
        name = PurePosixPath(row["file_path"]).name
        if row["file_family"] == "contracts" and re.fullmatch(r"doc_\d+\.txt", name, re.I):
            return
        role = other_role(row["file_path"], row["file_family"])
        place = {"archive_path": row["file_path"], "sha256": row["sha256"]}
        rows.append(finding(name, "relevance", role, "Not a contract. Only agreement text may be quoted (brief, page 7).", **place))
        if row["encoding"] in ("", "UNKNOWN") or role == "SYSTEM_FILE":
            return
        text = decode_text(content, row["file_path"])[1] or ""
        if row["file_family"] in tables:
            filled = {column: sum(bool((record.get(column) or "").strip()) for _, record in tables[row["file_family"]]) for column in PRIVATE_COLUMNS}
            loose = Counter(column for _, record in tables[row["file_family"]] for column, value in record.items() if column not in PRIVATE_COLUMNS
                            and isinstance(value, str) and (EMAIL.search(value) or any(map(is_phone, PHONE.findall(value)))))
            rows.append(finding(name, "personal data", "BANK_AND_PERSON_COLUMNS", "Filled cells by column: "
                                + ", ".join(f"{column} {count}" for column, count in filled.items() if count) + "."
                                + (f" Cells of other columns with an email or a number as long as a phone: {', '.join(f'{c} {n}' for c, n in sorted(loose.items()))}." if loose else ""),
                                **place))
            rows.append({**check_embedded(name, text), **place})
            return
        access_lines.extend(f"{name}:{n}" for n, line in enumerate(text.split("\n"), 1) if ACCESS_WORDS.search(line))
        phones, emails = sum(map(is_phone, PHONE.findall(text))), len(EMAIL.findall(text))
        lines = [n for n, line in enumerate(text.split("\n"), 1) if EMAIL.search(line) or any(map(is_phone, PHONE.findall(line)))]
        rows.append(finding(name, "personal data", "DESK_PERSONAL_DATA" if phones or emails else "NONE_FOUND",
                            f"{emails} emails, {phones} numbers with the length of a phone." if phones or emails else "No email or phone found.",
                            line_numbers=" ".join(map(str, lines)), **place))
        rows.append({**check_embedded(name, text), **place})

    with zipfile.ZipFile(ZIP_PATH) as archive, contextlib.redirect_stdout(io.StringIO()):
        inspect_archive(archive, inventory, visit=collect)
    rows += [finding(PurePosixPath(row["file_path"]).name, "relevance", "CONTAINER", "An archive inside the archive. Its files have their own rows.",
                     archive_path=row["file_path"], sha256=row["sha256"]) for row in inventory if row["extension"] == ".zip"]
    rows.append(finding("(whole pack)", "access", "WORDS_TO_CHECK" if access_lines else "NOT_DOCUMENTED",
                        f"Lines in the notes, mails and report about who may see a source: {len(access_lines)}.", level="pack", line_numbers=" ".join(access_lines),
                        can_conclude="Counsel's rule covers outside models. It does not say which desk role may read which contract.",
                        cannot_conclude="If every user may see every agreement.", evidence_to_request="Access list by role and by agreement"))
    return rows


# 7. Readings: check them, then put them in the report
def reading_problems(readings, documents, groups, completeness):
    """Every reason why a reading must not be used. An empty list is the good case."""
    if readings and any(None in row.values() or None in row for row in readings):
        return ["trust_readings.csv has a row with too few or too many cells"]
    problems = problems_in(readings, documents, ["line_numbers"])
    seen, topics = set(), defaultdict(set)
    for number, row in enumerate(readings, 2):
        place = f"row {number}: {row['file']}"
        if row["status"] not in READING_STATUSES.get(row["dimension"], []):
            problems.append(f"{place} has the unknown class {row['dimension']}/{row['status']}")
        if row["file"] in documents and row["file"] not in groups:
            problems.append(f"{place} is not agreement text, so it cannot hold a contract reading")
        if not row["line_numbers"].strip() and row["status"] not in ("NO_CLAUSE_FOUND", "NO_CONFIDENTIALITY_CLAUSE"):
            problems.append(f"{place} gives no line for {row['status']}")
        for field, good in (("read_by", row["read_by"] in READERS), ("confidence", row["confidence"] in ("high", "medium", "low")),
                            ("instrument", row["instrument"].strip()), ("topic", row["topic"].strip()), ("observed", row["observed"].strip())):
            if not good:
                problems.append(f"{place} has no valid {field}")
        if row["owner_position"] != "pending review" and not ACCEPTED.fullmatch(row["owner_position"]):
            problems.append(f"{place} is presented as decided without a name and a date")
        key = tuple(row[field] for field in ("file", "instrument", "dimension", "topic", "status")) + tuple(sorted(row["line_numbers"].split()))
        if key in seen:
            problems.append(f"{place} is repeated")
        seen.add(key)
        topics[row["file"], row["instrument"]].add((row["status"], row["topic"].casefold()))
        # A clause that is not found in a cut file may stand in the lost part.
        cut = completeness.get(row["file"], {}).get("text_cut")
        if cut and row["status"] in ("NO_CLAUSE_FOUND", "NO_CONFIDENTIALITY_CLAUSE"):
            problems.append(f"{place} says there is no clause, but the file is cut")
        if row["status"] == "MAY_BE_IN_LOST_PART" and not cut:
            problems.append(f"{place} speaks of a lost part, but the file is not known to be cut")
    for (file, instrument), found in topics.items():
        statuses = {status for status, _ in found}
        absent = {topic for status, topic in found if status == "NO_CLAUSE_FOUND"}
        for word, rule in (("change of control", "CHANGE_OF_CONTROL_RULE"), ("assignment", "ASSIGNMENT_RULE")):
            if any(word in topic for topic in absent) and rule in statuses:
                problems.append(f"{file} ({instrument}): {word} is read as absent and as present")
        if "NO_CONFIDENTIALITY_CLAUSE" in statuses and statuses & {"TERMS_ARE_CONFIDENTIAL", "INFORMATION_CLAUSE_ONLY"}:
            problems.append(f"{file} ({instrument}): confidentiality is read as absent and as present")
        if {"SIGNING_INDICATED", "SIGNATURE_BLANK"} <= statuses:
            problems.append(f"{file} ({instrument}): the signature is read as shown and as blank")
    return problems


def from_reader(row):
    return bool(row["topic"])  # only a reading names a topic, whoever wrote or accepted it


def reading_rows(readings):
    # Keep clause findings separate so a restriction on one provision doesn't automatically block
    # the whole agreement.
    rows = []
    for row in readings:
        generation = row["answer_risk"] or RISKS.get(row["status"], NO_RISK)[1]
        rows.append(finding(row["file"], row["dimension"], row["status"], row["observed"], level="file" if row["dimension"] == "authenticity" else "clause",
                            found_by=f"{row['read_by']} reading", generation_risk=generation,
                            **{key: row[key] for key in ("instrument", "topic", "line_numbers", "clause", "applies_to", "can_conclude", "cannot_conclude",
                                                         "evidence_to_request", "confidence", "owner_position")}))
    return rows


CONTACT_WORDS = re.compile(r"address|phone|fax|e-?mail|contact|attention line", re.I)


def add_reading(row, notes):
    """The rule row and what a reader saw on the same point. The reader can add lines or raise the class, never lower it."""
    if not notes:
        return row
    status = row["status"]
    if row["dimension"] == "embedded":
        status = "INSTRUCTION_LIKE_TEXT"
    elif status == "NONE_FOUND":
        status = "FOUND_BY_READING_ONLY"
    elif status == "SIGNATURE_NAMES" and any(CONTACT_WORDS.search(note["observed"]) for note in notes):
        status = "CONTACT_DETAILS"
    return finding(row["file"], row["dimension"], status, row["observed"] + " A reader also marked lines on this point.", level=row["level"], found_by="assistant and rule",
                   line_numbers=line_list(row["line_numbers"], *(note["line_numbers"] for note in notes)),
                   **{key: row[key] for key in ("can_conclude", "cannot_conclude", "evidence_to_request")})


# 8. What it means for one file
def limits_of(rows):
    """Every limit of one file as (dimension, words). Rule results and readings count alike, clause notes do not."""
    found = []
    for row in sorted(rows, key=lambda row: DIMENSIONS.index(row["dimension"])):
        if from_reader(row) and row["status"] in FILE_LIMITS:
            found.append((row["dimension"], f"read: {row['status']}" + ("" if row["instrument"] == "main" else f" in {row['instrument']}")))
        elif not from_reader(row) and row["status"] not in NO_LIMIT:
            found.append((row["dimension"], row["status"]))
    return list(dict.fromkeys(found))


def overall(name, rows):
    """A proposal in words. No points are added up: one hard reason decides, all others are listed as limits."""
    status = {(row["dimension"], row["status"]) for row in rows if not from_reader(row)}
    notes = sum(map(from_reader, rows))
    hard = [reason for dimension, value, reason in (
        ("provenance", "NO_CONTENT", "no text can be read from it"), ("authority", "NOT_AN_AGREEMENT", "it is not an agreement"),
        ("authenticity", "DRAFT_MARKED", "it is marked as a draft"), ("authority", "DRAFT_OF_ANOTHER_FILE", "it is a draft of another file we hold"),
        ("authority", "COPY_OF_REGISTERED_FILE", "the same text is in the file the register uses")) if (dimension, value) in status]
    limits = [f"{dimension}: {words}" for dimension, words in limits_of(rows)]
    if hard:
        return finding(name, "overall", "PROPOSE_HOLD_BACK", f"Reason: {', '.join(hard)}. Other limits: {'; '.join(limits)}.", level="file",
                       proposed_handling="Propose to keep it out of answers. The Data Owner decides", owner_position="proposed, not decided")
    unread = "" if notes else " Its clauses have not been read for Phase 3."
    return finding(name, "overall", "PROPOSE_USE_WITH_LIMITS", f"Limits: {'; '.join(limits)}. Notes from the reading: {notes}.{unread}", level="file",
                   can_conclude="What this text says may be quoted, with the limits listed.",
                   cannot_conclude="That the agreement is in force today, or that this is the signed original.",
                   proposed_handling="Propose to use the text with its limits shown. The Data Owner decides", owner_position="proposed, not decided")


# 9. Show the result
def print_dimension(dimension, rows, groups, why):
    section("L3 " + dimension.upper(), "FILES BY RESULT", why)
    mine = [row for row in rows if row["dimension"] == dimension and row["file"].startswith("doc_") and not from_reader(row)]
    by_status = defaultdict(list)
    for row in mine:
        by_status[row["status"]].append(row["file"])
    for status, files in sorted(by_status.items()):
        show(status, f"{len(files)} files, {count_agreements(files, groups)} agreement groups" + (f" {' '.join(files)}" if len(files) <= 12 else ""))
    notes = Counter(row["status"] for row in rows if row["dimension"] == dimension and from_reader(row))
    if notes:
        files = defaultdict(set)
        for row in rows:
            if row["dimension"] == dimension and from_reader(row):
                files[row["status"]].add(row["file"])
        for status, count in sorted(notes.items()):
            show(f"  read: {status}", f"{count} notes in {len(files[status])} files")


COLOURS = ["#FFFFFF", "#D9E4EA", "#E0A030", "#7A2418"]
CHART_COLUMNS = {  # dimension: the results that keep a file out of answers
    "authenticity": ("EMPTY", "NOT_AN_AGREEMENT", "DRAFT_MARKED"), "authority": ("NO_CONTENT", "NOT_AN_AGREEMENT", "DRAFT_OF_ANOTHER_FILE", "COPY_OF_REGISTERED_FILE"),
    "completeness": ("EMPTY",), "timeliness": (), "personal data": ("DESK_PERSONAL_DATA",), "register link": (), "embedded": (), "overall": ("PROPOSE_HOLD_BACK",)}


def chart_grid(rows, names):
    """0 does not apply, 1 no limit found, 2 needs care, 3 cannot be used. The colours are classes, not a score."""
    by_file = defaultdict(list)
    for row in rows:
        by_file[row["file"]].append(row)
    grid = []
    for name in names:
        limits = limits_of(by_file[name])
        there = {row["dimension"] for row in by_file[name] if not from_reader(row)}
        grid.append([0 if column not in there else 3 if any((column, status) in limits for status in block) else 2 if column in dict(limits) else 1
                     for column, block in CHART_COLUMNS.items()])
    return grid


def plot_overview(rows, names):
    grid = chart_grid(rows, names)
    fig, ax = plt.subplots(figsize=(9.5, 12))
    sns.heatmap(grid, ax=ax, cmap=ListedColormap(COLOURS), vmin=-0.5, vmax=3.5, linewidths=1, linecolor="#BBBBBB",
                xticklabels=list(CHART_COLUMNS), yticklabels=[name.removeprefix("doc_").removesuffix(".txt") for name in names])
    bar = ax.collections[0].colorbar
    bar.set_ticks([0, 1, 2, 3], labels=["does not apply", "no limit found", "needs care", "proposed to stay\nout of answers"])
    ax.set_title("Selected trust checks by candidate file", weight="bold", pad=12)
    ax.set_ylabel("doc number")
    ax.tick_params(axis="x", rotation=25)
    ax.tick_params(axis="y", rotation=0, labelsize=8)
    save_plot(CHART)


# 10. Run
def load_report(name):
    path = RESULTS / name
    if not path.is_file():
        raise SystemExit(f"results/{name} is missing. Run the Phase 2 scripts first.")
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def stale_reports(reports, documents, tables, inventory):
    """Reasons to run the earlier phases again. The CSV files do not say from which run they are, so what can be compared is compared.

    The rebuild fingerprint also covers changes to register cells without a change in row count.
    """
    problems = []
    if {row["file_path"]: row["sha256"] for row in reports["physical_inspection.csv"]} != {row["file_path"]: row["sha256"] for row in inventory}:
        problems.append("physical_inspection.csv describes other files than the ZIP")
    if {row["file"]: row["sha256"] for row in reports["document_profile.csv"]} != {name: document["row"]["sha256"] for name, document in documents.items()}:
        problems.append("document_profile.csv describes other contracts than the ZIP")
    if {row["file"] for row in reports["version_status.csv"]} != set(documents):
        problems.append("version_status.csv does not cover every contract file")
    if {row["file"] for row in reports["completeness_inspection.csv"] if row["check_id"] == "OVERALL"} != set(documents):
        problems.append("completeness_inspection.csv does not cover every contract file")
    if sorted(row["register_line"] for row in reports["register_consistency.csv"]) != sorted(str(line) for line, _ in tables["register"]):
        problems.append("register_consistency.csv does not cover every register row")
    groups = agreement_groups({name: visible_text(document["text"] or "") for name, document in documents.items()})
    paired = {name for row in reports["document_relationships.csv"] if row["file_a"] != row["file_b"] for name in (row["file_a"], row["file_b"])}
    if lost := sorted({name for name, first in groups.items() if name != first} - paired):
        problems.append(f"document_relationships.csv does not mention the copy or draft {' '.join(lost)}")
    return problems


def inspect_documents(documents, tables, reports, readings, reference_date=REFERENCE_DATE):
    """All rows for the candidate files in contracts/."""
    texts = {name: visible_text(document["text"] or "") for name, document in documents.items()}
    groups = agreement_groups(texts)
    final = {row["file"]: {**row, "text_cut": False} for row in reports["completeness_inspection.csv"] if row["check_id"] == "OVERALL"}
    for row in reports["completeness_inspection.csv"]:
        if row["check_id"] == "C04" and row["status"] == "CONFIRMED_INCOMPLETE":
            final[row["file"]]["text_cut"] = True
    if problems := reading_problems(readings, documents, groups, final):
        raise SystemExit("\n".join(problems))
    versions = {row["file"]: row for row in reports["version_status.csv"]}
    terms = {row["file"]: row for row in reports["term_inspection.csv"] if row["instrument"] == "main"}
    desk_values = {" ".join((record.get(column) or "").casefold().split()) for records in tables.values() for _, record in records
                   for column in PRIVATE_COLUMNS[:4]}
    desk_values = {value for value in desk_values if len(value) >= 5}
    notes, rows = defaultdict(list), []
    for row in reading_rows(readings):
        notes[row["file"]].append(row)

    for name, document in documents.items():
        text, is_agreement = texts[name], name in groups
        mine = [check_provenance(name, text, is_agreement), check_authenticity(versions[name]),
                *check_authority(name, text, is_agreement, reports["document_relationships.csv"]),
                check_completeness(final[name], [gap for gap in reports["information_gaps.csv"] if gap["file"] == name])]
        if is_agreement:
            read = [row for row in notes[name] if row["dimension"] == "applicability"]
            mine.append(finding(name, "applicability", "READ" if read else "NOT_READ", f"{len(read)} clause notes on party, territory, product, period or condition."))
            mine.append(check_time(terms[name], reference_date) if name in terms else finding(name, "timeliness", "NOT_READ", "The term of this file has not been read."))
            mine.append(finding(name, "relevance", "CONTRACT_TEXT", "Agreement text. It is the only kind of source an answer may quote."))
        elif text.strip():
            mine.append(finding(name, "relevance", "NOT_AN_AGREEMENT", "An office text inside the contracts folder."))
        else:
            mine.append(finding(name, "relevance", "NO_CONTENT", "Nothing to quote."))
        if text.strip():
            for row, reading in ((check_personal_data(name, document["text"], desk_values), "CONTACT_DETAILS_IN_TEXT"),
                                 (check_embedded(name, document["text"]), "INSTRUCTION_LIKE_TEXT")):
                mine.append(add_reading(row, [note for note in notes[name] if note["status"] == reading]))
        mine.append(check_register_link(name, [row for row in reports["register_consistency.csv"] if row["file"] == name]))
        mine += notes[name]
        mine.append(overall(name, mine))
        for row in mine:
            row.update(archive_path=document["row"]["file_path"], sha256=document["row"]["sha256"], agreement_group=groups.get(name, ""))
        rows += mine
    return rows, groups


def main(reference_date=REFERENCE_DATE):
    # Check the earlier run before combining evidence. The same filename can point to a different
    # version tomorrow.
    verify(EARLIER)
    for path in (RESULTS / REPORT, PLOTS / CHART):  # a failed run must not leave old results looking current
        path.unlink(missing_ok=True)
    documents, tables, _, _, inventory = load_sources()
    reports = {name: load_report(name) for name in EARLIER}
    if problems := stale_reports(reports, documents, tables, inventory):
        raise SystemExit("\n".join(problems) + "\nRun the Phase 1 and Phase 2 scripts again.")
    readings = load_reading("trust_readings.csv")
    section("L3 START", "WHAT IS CHECKED", "Readable and complete is not the same as safe to rely on.")
    show("Candidate files / readings", f"{len(documents)} / {len(readings)}")
    show("Reference date", REFERENCE_BASIS if reference_date == FY_END else str(reference_date))

    rows, groups = inspect_documents(documents, tables, reports, readings, reference_date)
    for dimension, why in (("provenance", "We should know how a text reached us before we quote it."),
                           ("authenticity", "The handover note says the signed agreement wins. So we need to see which files look signed."),
                           ("authority", "Two texts of one agreement must not compete, and a later paper may change a clause."),
                           ("completeness", "Taken from Phase 2, so that all limits stand in one place."),
                           ("applicability", "An answer can be right for one side, place or year and wrong for another."),
                           ("timeliness", "An old term can still answer an old question. It cannot show what is in force."),
                           ("personal data", "Details of the desk's and partners' people may not reach an outside model."),
                           ("confidentiality", "A contract can restrict who sees its terms. That is not the same as personal data."),
                           ("relevance", "Only agreement text may support a contract answer."),
                           ("register link", "The register helps to find a file. It does not prove a term."),
                           ("embedded", "Text in a document is data. It never gives the assistant an instruction."),
                           ("overall", "One proposal per file, with its reasons. The Data Owner decides.")):
        print_dimension(dimension, rows, groups, why)
    others = inspect_other_sources(tables)
    section("L3 OTHER", "FILES OUTSIDE THE CONTRACTS", "They help us to work, but they are not contract evidence.")
    show("Role of each file", dict(sorted(Counter(row["status"] for row in others if row["dimension"] == "relevance").items())))
    show("Files with an email or a phone / tables with private columns", f"{sum(row['status'] == 'DESK_PERSONAL_DATA' for row in others)} / "
         f"{sum(row['status'] == 'BANK_AND_PERSON_COLUMNS' for row in others)}")
    affected("Text addressed to a tool", [row["file"] for row in others if row["status"] == "INSTRUCTION_LIKE_TEXT"], sum(row["dimension"] == "embedded" for row in others))
    show("Who may see which source", next(row["status"] for row in others if row["dimension"] == "access"))

    assert {row["file"] for row in rows if row["dimension"] == "overall"} == set(documents)
    assert {row["archive_path"] for row in rows + others} - {""} == {row["file_path"] for row in inventory}
    rows = sorted(rows + others, key=lambda row: (row["archive_path"], DIMENSIONS.index(row["dimension"])))
    save(REPORT, rows, FIELDS)
    PLOTS.mkdir(parents=True, exist_ok=True)
    plot_overview(rows, list(documents))
    try:
        check_no_leak(tables)
    except SystemExit:  # a report with a private value must not stay on the disk
        (RESULTS / REPORT).unlink()
        (PLOTS / CHART).unlink()
        raise
    print("Limits: rules and readings were made on these files, so nothing here measures accuracy. Signature marks are typed text. "
          "The readings are the assistant's and are not a legal review.")
    show("Reports", f"results/{REPORT} ({len(rows)} rows), results/plots/{CHART}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", type=date.fromisoformat, default=FY_END, help="Comparison date YYYY-MM-DD")
    main(parser.parse_args().as_of)
