"""Edge cases for inspect_metadata.py. Run: python tests/test_metadata.py

Every fixture is synthetic and in memory. The client archive is never opened here.
"""

import contextlib
import io
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import inspect_metadata as metadata
from ingest import CSV_HEADERS


# 1. Small builders
def quiet(function, *arguments):
    metadata.checks.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*arguments)


def documents(text):
    return {"doc_1.txt": {"row": {}, "text": text}}


def roles_in(text):
    return [(row["role"], row["evidence_strength"]) for row in metadata.find_date_roles(documents(text))]


def issues_in(text):
    pack = documents(text)
    return quiet(metadata.inspect_chronology, pack, metadata.find_date_roles(pack))


def payment(**values):
    row = {column: "same" for column in CSV_HEADERS["finance"]}
    row.update({"POSTING_DATE": "2025-06-20", "AGR_REF": "AGR-1", "AMOUNT": "100.00", "CURRENCY": "INR", "DR_CR": "DR",
                "PAYMENT_REF": "R1", "PARTY": "Acme Foods"})
    row.update(values)
    return row


def ledger_checks(rows):
    record = {column: "filled" for column in CSV_HEADERS["register"]}
    record.update({"AGR_ID": "AGR-1", "PARTY_A": "Acme Foods Inc", "PARTY_B": "Blue River Ltd"})
    tables = {"register": [(5, record)], "finance": list(enumerate(rows, 2))}
    text = "This Agreement is made as of May 3, 2019 between Acme Foods Inc and BR Trading."
    quiet(metadata.inspect_ledger, documents(text), tables, {5: "doc_1.txt"}, [])
    return {row["check"]: row for row in metadata.checks}


# 2. Date roles
def test_roles_need_trigger_words():
    assert roles_in("This Agreement is made as of January 20, 2020 between A and B.") == [("agreement_date", "strong")]
    assert roles_in("This Agreement shall be effective as of 25/12/2019.") == [("effective_date", "strong")]
    assert roles_in("The term of this Agreement shall terminate on May 31, 2021.") == [("expiry_date", "strong")]
    assert roles_in("By: /s/ X Title: President Date: 1/28/03") == [("execution_date", "strong")]
    assert roles_in("Lessor signed a Lease Agreement dated May 1, 2001.") == [("other_reference", "strong")]
    assert roles_in("Pipeline 7 13,370 units 07/31/2003") == [("unassigned", "none")]


def test_second_role_is_kept():
    row = metadata.find_date_roles(documents('This Agreement is made this 1st day of May, 2013 (the "Effective Date").'))[0]
    assert (row["role"], row["second_role"]) == ("agreement_date", "effective_date")


def test_filing_footer_is_not_contractual():
    assert roles_in("Source: SAMPLE CO, 10-K, 1/1/2020") == [("filing_or_source", "strong")]
    assert issues_in("Source: SAMPLE CO, 10-K, 1/1/2020")["no agreement, effective or signature date"] == ["doc_1.txt"]


def test_spellings_and_line_breaks():
    for raw in ("20t h day of January, 2020", "January\n20, 2020", "January 20,2020", "Jan. 20, 2020", "20 JANAURY, 2020",
                "January 20t h, 2020"):
        assert metadata.DATE_IN_TEXT.fullmatch(raw), raw
        assert metadata.read_mention(raw)[1] == [date(2020, 1, 20)], raw
    assert metadata.read_mention("first day of July, 2017")[1] == [date(2017, 7, 1)]


def test_ambiguous_and_invalid_dates():
    rows = metadata.find_date_roles(documents("effective date: 3/4/2020 and effective date: 31/02/2020"))
    assert [row["readings"] for row in rows] == [2, 0]
    assert rows[0]["date"] == "2020-03-04 or 2020-04-03" and rows[1]["date"] == "invalid"


def test_evidence_has_no_names():
    row = metadata.find_date_roles(documents("Agreement between Secretname LLC and iHidden dated May 1, 2001 by Otherperson"))[0]
    for name in ("Secretname", "iHidden", "Otherperson"):
        assert name.casefold() not in row["role_evidence"].casefold()


# 3. Chronology
def test_chronology():
    text = ("This Agreement is made as of May 3, 2019 between A and B. "
            "The term of this Agreement shall terminate on May 1, 2018.")
    assert issues_in(text)["expiry before the start"] == ["doc_1.txt:1"]
    relative = "This Agreement will be in effect for one year from the Effective Date."
    assert issues_in(relative)["relative term only, no fixed expiry"] == ["doc_1.txt"]
    survival = "Term hereof and for a period of six (6) months following the termination of this Agreement"
    assert issues_in(survival)["no expiry extracted"] == ["doc_1.txt"]
    assert issues_in("in effect for a period of [***] years")["term length redacted or missing in the text"]
    assert issues_in("shall continue indefinitely until terminated")["open-ended until terminated"]
    for signed, expected in (("25/12/2019", 1), ("May 20, 2019", 0)):
        late = f"This Agreement is made as of May 3, 2019. By: X Date: {signed}"
        assert len(issues_in(late)[f"signed more than {metadata.LATE_SIGNING_DAYS} days after the effective date"]) == expected, signed


def test_register_date_difference():
    contract = {date(2020, 3, 12)}
    difference = metadata.date_difference
    assert difference([date(2020, 12, 3)], contract) == "day and month swapped"
    assert difference([date(2019, 3, 12)], contract) == "same day and month, other year"
    assert difference([date(2020, 7, 30)], contract) == "same year, different day"
    assert difference([date(2011, 7, 30)], contract) == "unrelated year"
    assert difference([date(2011, 7, 30)], set()) == "no contract date to compare"


# 4. Metadata
def test_type_and_unit():
    assert metadata.compare_type("Reseller", "SAMPLE RESELLER ") == "consistent, same word"
    assert metadata.compare_type("Distribution", "EXCLUSIVE DISTRIBUTOR ") == "consistent, wording varies"
    assert metadata.compare_type("PROMO", "PROMOTION ") == "consistent, wording varies"
    assert metadata.compare_type("Supply", "HOSTING ") == "different"
    assert metadata.compare_type("Misc", "HOSTING ") == "not comparable" and metadata.compare_type(" ", "X") == "missing"
    assert metadata.value_unit("Rs 12 L")[0] == "lakh written in the cell"
    assert metadata.value_unit("12,00,000")[0] == "plain number, plausible only as rupees"
    assert metadata.value_unit("12.5")[0] == "plain number, plausible as lakh"
    assert metadata.value_unit("-")[0] == "missing or text"


# 5. Ledger
def test_money():
    assert metadata.money("Rs 1.5 lakh") == (150000.0, True, False)
    assert metadata.money("(1,200.00)") == (-1200.0, False, True)
    assert metadata.money("tbd")[0] is None


def test_repeated_classes():
    kind = lambda **values: metadata.repeated_class([payment(TXN_ID="1"), payment(TXN_ID="2", **values)])
    assert kind() == "everything repeated except the transaction number"
    assert kind(DR_CR="CR") == kind(AMOUNT="(100.00)") == "reversal pair"
    assert kind(AGR_REF="AGR-2") == "different agreement"
    assert kind(AMOUNT="50.00") == "split over several amounts on one date"
    assert kind(AMOUNT="50.00", POSTING_DATE="2025-07-20") == "different amount"
    assert kind(PAYMENT_REF="R2") == "only the payment reference differs"


def test_party_relation():
    relation = lambda party: metadata.party_relation(party, ["Acme Foods Inc", "Blue River Ltd"], ["Zeta Mills"], ["br", "trading"])
    assert relation("ACME FOODS") == "full name" and relation("Acme") == "short or longer form of the name"
    assert relation("BR Trading") == "named in the agreement opening, not in the register row"
    assert relation("Zeta Mills Co") == "names a party of another agreement"
    assert relation(" ") == "blank" and relation("Quark") == "no relation"


def test_ledger_classes_add_up():
    found = ledger_checks([payment(), payment(AGR_REF=" agr 1"), payment(AGR_REF=" ", PARTY="Blue River"), payment(AGR_REF="AGR-9", PARTY="")])
    counts = [found[f"AGR_REF {label}"]["rows_affected"] for label in ("exact", "formatting only", "blank", "unknown agreement")]
    assert counts == [1, 1, 1, 1]
    assert found["blank or unknown AGR_REF, party fits one agreement"]["line_numbers"] == "4"


def test_shared_ids_trailing_spaces_and_the_ledger_year():
    record = {column: "filled" for column in CSV_HEADERS["register"]}
    tables = {"register": [(5, {**record, "AGR_ID": "AGR-1"}), (6, {**record, "AGR_ID": "AGR-1"})], "finance": list(enumerate([
        payment(), payment(AGR_REF="AGR-1 ", POSTING_DATE="05/01/2026"), payment(POSTING_DATE="2027-01-20")], 2))}
    quiet(metadata.inspect_ledger, documents("Agreement of A and B."), tables, {5: "doc_1.txt", 6: "doc_1.txt"}, [])
    found = {row["check_id"]: row["line_numbers"] for row in metadata.checks}
    assert (found["L2.26.1"], found["L2.26.2"], found["L2.30.1"]) == ("2 4", "3", "2 3 4")
    assert (found["L2.30.4"], found["L2.30.5"]) == ("3", "4")


def test_empty_ledger():
    assert all(row["percent"] == 0 for row in ledger_checks([]).values())


def test_remark_classes():
    kind = metadata.classify_remark
    assert kind("  ") == kind(None) == "blank"
    assert kind("AMENDMENT kept elsewhere") == "mentions an amendment"
    assert kind("signed copy with legal") == "mentions a signed copy"
    assert kind("anything else") == "other text"


def test_term_label_and_conditional_start():
    assert metadata.RELATIVE_TERM.search("Agreement Term: 1 Year")
    assert metadata.CONDITIONAL_START.search("EFFECTIVE DATE: the earlier of first payment, or April 15, 2000.")
    assert not metadata.CONDITIONAL_START.search("Effective Date: April 15, 2000")


# A matching date beside a signature does not establish when the agreement took effect.
def test_register_date_needs_the_right_role():
    """The effective date has two readings, one signature date equals the register date (the doc_8527 case)."""
    text = ("This Agreement is effective 7/1/98 between A and B. " + "clause " * 500
            + "By: /s/ X Title: President Date: 7/7/98")
    pack = metadata.find_date_roles(documents(text))
    verdict = metadata.register_date_verdict("1998-07-07", text, pack)
    assert (verdict["date_status"], verdict["date_role"], verdict["date_first_screen"]) == ("OTHER_ROLE", "execution_date", "AMBIGUOUS")
    assert "also states a start" in verdict["date_reason"]
    assert metadata.register_date_verdict("1998-07-01", text, pack)["date_status"] == "AMBIGUOUS"  # one of two readings
    signed_only = "Agreement of A and B. By: /s/ X Title: President Date: 7/7/98"
    assert "no other start date" in metadata.register_date_verdict(
        "1998-07-07", signed_only, metadata.find_date_roles(documents(signed_only)))["date_reason"]
    on_signing = "This Agreement shall become effective on the date of its execution. By: /s/ X Title: President Date: 7/7/98"
    assert metadata.register_date_verdict("1998-07-07", on_signing, metadata.find_date_roles(documents(on_signing)))[
        "date_reason"].endswith("starts when it is signed")
    clear = "This Agreement is made as of May 3, 2019 between A and B."
    pack = metadata.find_date_roles(documents(clear))
    assert metadata.register_date_verdict("2019-05-03", clear, pack)["date_status"] == "MATCH"
    swapped = metadata.register_date_verdict("2019-03-05", clear, pack)
    assert (swapped["date_status"], swapped["date_reason"]) == ("MISMATCH", "day and month swapped")
    assert metadata.register_date_verdict("", clear, pack)["date_status"] == "MISSING"
    assert metadata.register_date_verdict("2019-05-03", "", [])["date_status"] == "UNKNOWN"


def test_footer_alone_cannot_confirm_a_register_date():
    text = "Rev. 1/15/2020"
    verdict = metadata.register_date_verdict("2020-01-15", text, metadata.find_date_roles(documents(text)))
    assert verdict["date_first_screen"] == "MATCH"
    assert verdict["date_status"] == "UNKNOWN"


def test_earlier_of_is_not_a_fixed_end():
    text = ("This Agreement is made as of November 25, 2019. The term of this Agreement shall commence on the date hereof and "
            "continue until the earlier of (i) December 31, 2022 or (ii) the end of the lease.")
    assert issues_in(text)["fixed date, but the term may end earlier on a condition"] == ["doc_1.txt"]
    assert not issues_in(text)["fixed expiry date"]


def test_renewal_words_must_be_about_the_term():
    assert metadata.RENEWS.search("the term may be extended by written consent")
    assert metadata.RENEWS.search("shall automatically renew for one year") and metadata.RENEWS.search("unless renewed by agreement")
    assert not metadata.RENEWS.search("headings in no way define, limit, or extend the scope of this Agreement")
    late = [(2, [5]), (3, [6]), (4, [7])]
    notes = [{"register_line": 5, "file_reference_note": "both parties open doc_2.txt"}, {"register_line": 6, "file_reference_note": ""}]
    groups = metadata.explain_late_postings(late, notes, {5: "", 6: "The term may be extended.", 7: "No more."})
    assert list(groups.values()) == [[2], [3], [4]]


def test_account_lead_never_fills_the_reference():
    rows = [payment(BENEFICIARY_ACCOUNT="111"), payment(BENEFICIARY_ACCOUNT="111", AGR_REF="", PAYMENT_REF="R2", AMOUNT="7"),
            payment(BENEFICIARY_ACCOUNT="999", AGR_REF="AGR-9", PAYMENT_REF="R3", AMOUNT="8")]
    found = ledger_checks(rows)
    assert found["blank or unknown AGR_REF, but the account is used with exactly one agreement"]["line_numbers"] == "3"
    assert found["AGR_REF blank"]["line_numbers"] == "3" and rows[1]["AGR_REF"] == ""


def test_only_the_less_used_currency_is_listed():
    rows = [payment(PAYMENT_REF=f"R{n}", AMOUNT=str(100 + n)) for n in range(3)] + [payment(CURRENCY="USD", PAYMENT_REF="R9", AMOUNT="5")]
    found = ledger_checks(rows)
    assert found["rows of agreement IDs with more than one currency"]["rows_affected"] == 4
    assert found["rows in the less used currency of those agreement IDs"]["line_numbers"] == "5"


def test_ambiguous_start_date_does_not_lend_its_role():
    text = "This Agreement is effective 7/1/98 between A and B. By: /s/ X Title: President Date: January 7, 1998"
    verdict = metadata.register_date_verdict("1998-01-07", text, metadata.find_date_roles(documents(text)))
    assert (verdict["date_status"], verdict["date_role"]) == ("OTHER_ROLE", "execution_date")
    assert "may be the same day" in verdict["date_reason"]


def test_amendment_dates_count_and_footer_dates_do_not():
    text = "This Agreement is made as of July 1, 2017.\nThis Second Amendment is effective as of October 1, 2018.\nSource: SAMPLE CO, 10-K, 1/20/2020"
    pack = metadata.find_date_roles(documents(text))
    assert metadata.register_date_verdict("2018-10-01", text, pack)["date_status"] == "OTHER_ROLE"
    assert metadata.register_date_verdict("2020-01-20", text, pack)["date_role"] == ""


def test_dates_of_a_later_paper_are_not_main_dates():
    text = ("This Agreement is made as of July 1, 2017.\n" + "clause words stand here.\n" * 60 + "By: /s/ A Person\n\nAMENDMENT NO. 2\n\n"
            "This Second Amendment is effective as of October 1, 2018.\nBy: /s/ A Person\n")
    assert [row["instrument"] for row in metadata.find_date_roles(documents(text))] == ["main", "amendment"]


def test_exchanged_file_note_comes_first():
    """Two rows whose files were exchanged. The reason must be the exchange, not a wrong party."""
    texts = {"doc_1.txt": "This Agreement is made as of May 3, 2019 between Acme Foods Inc and Blue River Ltd.",
             "doc_2.txt": "This Agreement is made as of June 4, 2020 between Green Hill Inc and Red Stone Ltd."}
    pack = {name: {"row": {}, "text": text} for name, text in texts.items()}
    record = {column: "filled" for column in CSV_HEADERS["register"]}
    tables = {"register": [
        (5, {**record, "AGR_ID": "AGR-1", "PARTY_A": "Green Hill Inc", "PARTY_B": "Red Stone Ltd", "AGR_DATE": "2020-06-04", "FILE_REF": "doc_1.txt"}),
        (6, {**record, "AGR_ID": "AGR-2", "PARTY_A": "Acme Foods Inc", "PARTY_B": "Blue River Ltd", "AGR_DATE": "2019-05-03", "FILE_REF": "doc_2.txt"})]}
    files = {5: "doc_1.txt", 6: "doc_2.txt"}
    matches = [{"register_line": line, "file": name} for line, name in files.items()]
    rows = quiet(metadata.inspect_register_dates, pack, tables, matches, files, metadata.find_date_roles(pack))
    assert [row["possible_explanation"] for row in rows] == ["the file reference may belong to another register line"] * 2


def test_law_lines_point_to_the_clause():
    text = "The company is in Ohio.\n\nThis Agreement is governed by the laws of the State of Texas."
    assert metadata.law_lines(text) == "3" and metadata.law_lines("No clause here.") == ""


def test_only_payments_after_the_end_are_late():
    text = "This Agreement is made as of May 3, 2019. The term of this Agreement shall terminate on June 30, 2025."
    record = {column: "filled" for column in CSV_HEADERS["register"]}
    record.update({"AGR_ID": "AGR-1", "PARTY_A": "Acme Foods Inc", "PARTY_B": "Blue River Ltd"})
    rows = [payment(POSTING_DATE="2025-06-29"), payment(POSTING_DATE="2025-06-30", PAYMENT_REF="R2"),
            payment(POSTING_DATE="2025-07-01", PAYMENT_REF="R3")]
    tables = {"register": [(5, record)], "finance": list(enumerate(rows, 2))}

    def late(strength):
        pack = documents(text)
        roles = [{**row, "evidence_strength": strength} for row in metadata.find_date_roles(pack)]
        quiet(metadata.inspect_ledger, pack, tables, {5: "doc_1.txt"}, roles)
        return {row["check_id"]: (row["rows_examined"], row["line_numbers"]) for row in metadata.checks}
    assert late("strong")["L2.30.2"] == (3, "4") and late("strong")["L2.30.9"] == (0, "")
    assert late("weak")["L2.30.2"] == (0, "") and late("weak")["L2.30.9"] == (3, "4")
    # Two written ends: only the later one counts. A posting date with two readings is late only if both are.
    text = text.replace("June 30, 2025.", "June 30, 2025.\nThe term of this Agreement shall terminate on August 31, 2025.")
    rows[:] = [payment(POSTING_DATE="2025-07-01"), payment(POSTING_DATE="07/09/2025", PAYMENT_REF="R2"), payment(POSTING_DATE="2025-09-01", PAYMENT_REF="R3")]
    tables["finance"] = list(enumerate(rows, 2))
    assert late("strong")["L2.30.2"] == (3, "4") and late("strong")["L2.30.3"] == (3, "3")


def test_a_wrong_file_is_named_before_a_renewal():
    notes = [{"register_line": 5, "file_reference_note": "both parties open doc_2.txt"}]
    assert list(metadata.explain_late_postings([(2, [5])], notes, {5: "The term may be extended."}).values())[0] == [2]


def test_account_used_with_two_agreements_is_no_lead():
    record = {column: "filled" for column in CSV_HEADERS["register"]}
    tables = {"register": [(5, {**record, "AGR_ID": "AGR-1"}), (6, {**record, "AGR_ID": "AGR-2"})], "finance": list(enumerate([
        payment(BENEFICIARY_ACCOUNT="111"), payment(BENEFICIARY_ACCOUNT="111", AGR_REF="AGR-2"), payment(BENEFICIARY_ACCOUNT="111", AGR_REF="")], 2))}
    quiet(metadata.inspect_ledger, documents("Agreement of A and B."), tables, {5: "doc_1.txt", 6: "doc_1.txt"}, [])
    assert next(row for row in metadata.checks if row["check_id"] == "L2.26.8")["line_numbers"] == ""


def test_record_counts_files_and_agreements():
    groups = {"doc_1.txt": "doc_1.txt", "doc_2.txt": "doc_1.txt", "doc_3.txt": "doc_3.txt"}
    quiet(metadata.record, "X", "contracts", "check", 3, ["doc_1.txt:4", "doc_1.txt:9", "doc_2.txt:4"], "", "", "", "", groups)
    assert (metadata.checks[0]["rows_affected"], metadata.checks[0]["agreement_groups_affected"]) == (2, 1)


def test_other_renewal_and_end_wording():
    for text in ("this Agreement shall renew automatically", "will renew for successive periods", "with automatic annual renewals"):
        assert metadata.RENEWS.search(text), text
    assert not metadata.RENEWS.search("the time for performance shall be extended")
    assert metadata.CONDITIONAL_END.search("The term ends on May 1, 2020 or on sale of the plant, whichever is earlier")


if __name__ == "__main__":
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            try:
                test()
                print("PASS", name)
            except Exception as error:
                failed += 1
                print("FAIL", name, type(error).__name__, error)
    raise SystemExit(f"{failed} failed" if failed else 0)
