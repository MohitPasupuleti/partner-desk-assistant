"""Synthetic wording only. No golden, frozen or partner text."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.topics import clauses, find_topic, strength


def topic(question):
    found = find_topic(question)
    return found and found.name


class Topics(unittest.TestCase):
    def test_question_finds_its_topic(self):
        for question, name in (
                ("When must we tell them to stop the renewal?", "renewal notice"),
                ("Does the contract roll over for another year?", "renewal"),
                ("Can we get out early without a reason?", "exit without cause"),
                ("Is there a cap on what they owe us?", "liability cap"),
                ("min order?", "minimum purchase"),
                ("What if the other side is bought?", "change of control"),
                ("May we look at their books?", "audit"),
                ("Which law applies?", "governing law"),
                ("What is the payment schedule?", None),
                ("How much notice before we terminate for breach?", "termination"),
                ("Can we terminate for convenience?", "exit without cause")):
            with self.subTest(question=question):
                self.assertEqual(topic(question), name)

    def test_rule_counts_and_a_mention_does_not(self):
        cases = {
            "Can we leave without a reason?": (
                "Either party may terminate this agreement on 30 days written notice.",
                "Either party may terminate this agreement by notice if the other is in breach."),
            "Is there a minimum purchase?": (
                "The buyer shall purchase at least 500 units each year.",
                "The report shall list, at a minimum, the quantity of units sold."),
            "Is it exclusive?": (
                "The supplier appoints the buyer as its exclusive distributor in the territory.",
                "These remedies are not exclusive of any other rights of the parties."),
            "Is liability capped?": (
                "In no event shall the liability of a party exceed the amounts paid.",
                "The supplier is liable for loss, including but not limited to lost goods."),
            "Which law applies?": (
                "This agreement is governed by the laws of Ontario.",
                "Disclosure on a governmental order is allowed if the law requires it."),
            "What if they are sold?": (
                "Consent is needed on a change of control of either party.",
                "This is the entire agreement and the merger of all prior understandings."),
        }
        for question, (rule, mention) in cases.items():
            with self.subTest(question=question):
                found = find_topic(question)
                self.assertGreater(strength(found, rule), 0)
                self.assertEqual(strength(found, mention), 0)
        for_breach = "A party may terminate this lease on 60 days notice if the other is in breach."
        self.assertGreater(strength(find_topic("termination notice"), for_breach), 0)
        free = "If there is no default, either party may terminate this lease at any time on 30 days notice."
        self.assertGreater(strength(find_topic("Can we leave early?"), free), 0)

    def test_two_separate_sentences_do_not_make_a_rule(self):
        found = find_topic("Is liability capped?")
        self.assertEqual(strength(found, "Each party is liable for loss. Orders may not exceed 50 units."), 0)


class Clauses(unittest.TestCase):
    def test_keeps_wrapped_lines_together_and_exact(self):
        text = "9. TERM\n\nThis agreement renews for one year\nunless a party gives  notice.\n\nShort one.\n"
        found = list(clauses(text))
        self.assertEqual(found, ["9. TERM\n\nThis agreement renews for one year\nunless a party gives  notice."])
        self.assertTrue(all(c in text for c in found))

    def test_joins_a_sentence_across_a_page_break(self):
        text = "The buyer shall order at least 500 units\n\nin each year of the term.\n\nThe seller ships them by sea from its own port."
        self.assertEqual(list(clauses(text))[0], text[:text.index("\n\nThe seller")])

    def test_splits_a_long_paragraph_between_sentences(self):
        sentence = "The supplier shall deliver the goods on time and in full. "
        found = list(clauses(sentence * 30))
        self.assertGreater(len(found), 1)
        for clause in found:
            self.assertLessEqual(len(clause.split()), 120)
            self.assertTrue(clause.endswith("full."))
        self.assertEqual(" ".join(found), (sentence * 30).strip())


if __name__ == "__main__":
    unittest.main(verbosity=2)
