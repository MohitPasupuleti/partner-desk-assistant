
"""Acceptance tests for privacy masking.
Group A: Disguised names.
All test values are fictional.
"""

import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mask import mask_text


class TestGroupANameMasking(unittest.TestCase):

    def setUp(self):
        # These tests exercise a supplied alias list, not recognition of unseen names.
        names = ("Meera Testwala", "Meera", "Testwala, Meera", "M. Testwala",
                 "Meera R. Testwala", "Meera_Testwala_exit_notes_v2",
                 "meera testwalla", "मीरा टेस्टवाला")
        aliases = patch("mask.KNOWN_PRIVATE_ALIASES", dict.fromkeys(names, "PERSON"))
        aliases.start()
        self.addCleanup(aliases.stop)

    def test_01_full_name(self):
        self.assertNotIn("Meera Testwala", mask_text("Meera Testwala"))

    def test_02_first_name(self):
        self.assertNotIn("Meera", mask_text("Meera"))

    def test_03_reversed_name(self):
        self.assertNotIn("Testwala, Meera", mask_text("Testwala, Meera"))

    def test_04_initial_and_surname(self):
        self.assertNotIn("M. Testwala", mask_text("M. Testwala"))

    def test_05_middle_initial(self):
        self.assertNotIn(
            "Meera R. Testwala",
            mask_text("Meera R. Testwala")
        )

    def test_06_filename_variant(self):
        self.assertNotIn(
            "Meera_Testwala_exit_notes_v2",
            mask_text("Meera_Testwala_exit_notes_v2")
        )

    def test_07_typo_variant(self):
        self.assertNotIn("meera testwalla", mask_text("meera testwalla"))

    def test_08_devanagari_name(self):
        self.assertNotIn("मीरा टेस्टवाला", mask_text("मीरा टेस्टवाला"))



class TestGroupBContactAndBankDetails(unittest.TestCase):

    def test_09_known_email(self):
        result = mask_text("Contact meera.testwala@desk.example")
        self.assertNotIn("meera.testwala@desk.example", result)

    def test_10_unknown_email(self):
        result = mask_text("Contact someone.unknown@example.com")
        self.assertNotIn("someone.unknown@example.com", result)

    def test_11_phone_split_by_slash(self):
        result = mask_text("Phone: 98765 / 01234")
        self.assertNotIn("98765 / 01234", result)

    def test_12_phone_written_as_words(self):
        result = mask_text("Phone: nine eight seven six five zero one two three four")
        self.assertNotIn("nine eight seven six five zero one two three four", result)

    def test_13_devanagari_phone_digits(self):
        result = mask_text("Phone: ९८७६५०१२३४")
        self.assertNotIn("९८७६५०१२३४", result)

    def test_14_dotted_account_number(self):
        result = mask_text("Beneficiary account: 5010.0234.5678.90")
        self.assertNotIn("5010.0234.5678.90", result)

    def test_15_partial_account_number(self):
        result = mask_text("Account ending: 567890")
        self.assertNotIn("567890", result)

    def test_16_split_payment_reference(self):
        result = mask_text("UTR: 612345 / 678901")
        self.assertNotIn("612345 / 678901", result)

    def test_17_account_number_in_halves(self):
        result = mask_text("Account number: 50100234 567890")
        self.assertNotIn("50100234 567890", result)



if __name__ == "__main__":
    unittest.main()
