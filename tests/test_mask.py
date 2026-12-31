"""Synthetic tests for local privacy masking."""

import sys
import unittest
from pathlib import Path
from unittest import result
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mask import mask_text, mask_fields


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


if __name__ == "__main__":
    unittest.main()