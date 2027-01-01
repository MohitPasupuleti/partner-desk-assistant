"""Synthetic tests for local privacy masking."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mask import mask_text, mask_fields, find_known_value_spans, replace_spans, resolve_spans


class MaskTests(unittest.TestCase):

    def test_person_email_and_phone_are_masked(self):
        text = "Contact John Smith at john@example.com or +1 415 555 0134."
        result = mask_text(text)

        self.assertIn("[REDACTED_PERSON]", result)
        self.assertIn("[REDACTED_EMAIL]", result)
        self.assertIn("[REDACTED_PHONE]", result)
        self.assertNotIn("john@example.com", result)

    def test_financial_identifiers_are_masked(self):
        text = (
            "Beneficiary account number: 123456789012; "
            "bank code: HDFC0001234; "
            "payment ref: PAY-ABC123456."
        )
        result = mask_text(text)

        self.assertIn("[REDACTED_BANK_ACCOUNT]", result)
        self.assertIn("[REDACTED_BANK_CODE]", result)
        self.assertIn("[REDACTED_PAYMENT_REF]", result)

    def test_agreement_reference_is_preserved(self):
        text = "Agreement AGR-2024-001."
        self.assertEqual(mask_text(text), text)

    def test_structured_fields_are_masked(self):
        row = {
            "OWNER": "John Smith",
            "OWNER_EMAIL": "john@example.com",
            "OWNER_PHONE": "9876543210",
            "BENEFICIARY_ACCOUNT": "123456789012",
            "BANK_CODE": "ABCD0123456",
            "PAYMENT_REF": "PAY123456",
            "ENTERED_BY": "John Smith",
            "PARTY_A": "Acme Foods Ltd",
        }

        with patch("mask.APPROVED_ORGANISATIONS", {"acme foods ltd"}):
            result = mask_fields(row)

        self.assertEqual(result["OWNER"], "[REDACTED_OWNER]")
        self.assertEqual(result["OWNER_EMAIL"], "[REDACTED_OWNER_EMAIL]")
        self.assertEqual(result["PARTY_A"], "Acme Foods Ltd")

    def test_original_text_is_unchanged(self):
        text = "John Smith: john@example.com."
        mask_text(text)
        self.assertEqual(text, "John Smith: john@example.com.")

    def test_original_dictionary_is_unchanged(self):
        row = {"OWNER": "John Smith", "OWNER_EMAIL": "john@example.com"}
        mask_fields(row)

        self.assertEqual(row["OWNER"], "John Smith")
        self.assertEqual(row["OWNER_EMAIL"], "john@example.com")

    # Empty text must be rejected.
    def test_empty_text_is_rejected(self):
        with self.assertRaises(ValueError):
            mask_text("")

    # Non-string input must be rejected.
    def test_non_string_input_is_rejected(self):
        with self.assertRaises(TypeError):
            mask_text(None)

    # OWNER is always masked, even if its value looks like an organisation.
    def test_owner_organisation_is_also_masked(self):
        row = {"OWNER": "Acme Foods Ltd"}
        result = mask_fields(row)

        self.assertEqual(result["OWNER"], "[REDACTED_OWNER]")

    # A person in a party field must be masked.
    def test_party_person_is_masked(self):
        row = {"PARTY_A": "John Smith"}
        result = mask_fields(row)

        self.assertEqual(result["PARTY_A"], "[REDACTED_PERSON]")

    # A company in a party field should remain visible.
    def test_party_organisation_is_preserved(self):
        row = {"PARTY_A": "Acme Foods Ltd"}

        with patch("mask.APPROVED_ORGANISATIONS", {"acme foods ltd"}):
            result = mask_fields(row)

        self.assertEqual(result["PARTY_A"], "Acme Foods Ltd")

    # Unknown party values must not be assumed safe.
    def test_unknown_party_value_is_rejected(self):
        row = {"PARTY_A": "Unknown Entity QZX"}
        with self.assertRaises(ValueError):
            mask_fields(row)

    # All party fields must mask detected personal names.
    def test_all_party_fields_mask_person_names(self):
        row = {
            "PARTY_A": "John Smith",
            "PARTY_B": "David Brown",
            "PARTY": "Michael Jones",
        }

        result = mask_fields(row)

        self.assertEqual(result["PARTY_A"], "[REDACTED_PERSON]")
        self.assertEqual(result["PARTY_B"], "[REDACTED_PERSON]")
        self.assertEqual(result["PARTY"], "[REDACTED_PERSON]")


class MaskRegressionTests(unittest.TestCase):

    def test_dates_and_agreement_terms_survive(self):
        for text in ("The agreement ends on 2026-03-31.", "Due 31/03/2026.",
                     "31/03/2026 - 01/04/2026", "AGR-1234, Section 5.2.1, 12.5%"):
            with self.subTest(text=text):
                self.assertEqual(mask_text(text), text)

    def test_contract_roles_are_not_people(self):
        for text, hidden in (("Supplier's", False), ("2.2 Supplier", False), ("9 12.1", False), ("98765", True),
                             ("Party A. 2.", False), ("Party Anna", True), ("FRANCHISORS", False),
                             ("John Supplier", True), ("Supplier John", True), ("Baker", True), ("Driver", True)):
            entity = SimpleNamespace(label_="PERSON", text=text, start_char=0, end_char=len(text))
            with self.subTest(text=text), patch("mask._NLP", return_value=SimpleNamespace(ents=[entity])):
                self.assertEqual("[REDACTED_PERSON]" in mask_text(text), hidden)

    def test_page_and_clause_numbers_are_not_phones(self):
        text = "Governing Law.\n\n9\n\n\n\n12.1 This lease is governed by the laws of Ontario."
        self.assertEqual(mask_text(text), text)
        self.assertIn("[REDACTED_PHONE]", mask_text("Call 555 12 34 now"))

    def test_phone_context_and_invalid_dates_still_mask(self):
        for text in ("Phone: 31/03/2026", "Account number: 2026-03-31", "31/02/2026"):
            self.assertIn("[REDACTED_PHONE]", mask_text(text))

    def test_payment_language_is_preserved(self):
        for text in ("Payment within 30 days.", "Payment deadline is 30 days.",
                     "Payment obligations survive.", "Reference documents",
                     "Payment upon termination.", "Payment subject to approval."):
            self.assertEqual(mask_text(text), text)

    def test_ledger_formats_without_field_labels(self):
        for value, kind in (("612345678901", "PAYMENT_REF"), ("50100234567890", "BANK_ACCOUNT"),
                            ("ABCD0123456", "BANK_CODE")):
            self.assertEqual(mask_text(value), f"[REDACTED_{kind}]")

    def test_free_text_fields_and_clerk(self):
        original = {"REMARKS": "Email user@example.com", "NARRATION": "Call 98765 01234",
                    "ENTERED_BY": "staff_17", "AMOUNT": "300.00"}
        result = mask_fields(original)
        self.assertEqual(result["REMARKS"], "Email [REDACTED_EMAIL]")
        self.assertEqual(result["NARRATION"], "Call [REDACTED_PHONE]")
        self.assertEqual(result["ENTERED_BY"], "[REDACTED_ENTERED_BY]")
        self.assertEqual(result["AMOUNT"], original["AMOUNT"])
        self.assertIn("@", original["REMARKS"])

    def test_unlisted_person_in_a_clause(self):
        text = "The supplier must notify Alice Johnson before delivery."
        self.assertEqual(mask_text(text), "The supplier must notify [REDACTED_PERSON] before delivery.")

    @patch("mask.KNOWN_PRIVATE_ALIASES", {"Rina Example": "PERSON"})
    def test_repeated_aliases_keep_original_offsets(self):
        text = "  Rina  Example, Ri\u200bna_Example and RINA EXAMPLE."
        self.assertEqual(replace_spans(text, find_known_value_spans(text)),
                         "  [REDACTED_PERSON], [REDACTED_PERSON] and [REDACTED_PERSON].")

    def test_invisible_separators_cannot_split_contact_details(self):
        self.assertEqual(mask_text("u\u200bser@example.com"), "[REDACTED_EMAIL]")
        self.assertEqual(mask_text("98765\u200d01234"), "[REDACTED_PHONE]")

    def test_partial_overlaps_leave_no_exposed_suffix(self):
        spans = [(0, 9, "PERSON"), (6, 11, "EMAIL")]
        self.assertEqual(replace_spans("abcdefghijk!", resolve_spans(spans)), "[REDACTED_EMAIL]!")


if __name__ == "__main__":
    unittest.main()