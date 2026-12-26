"""Repeatable wrong-answer simulations without any model calls or owner data."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from personal_api import ConversationalProvider, local_provider
from answer_checks import calculate, verify_reply
from evidence import evidence_prompt, memory_prompt


class AnswerChecks(unittest.TestCase):
    def test_arithmetic(self):
        for query, expected in [
            ("0.1 plus 0.2", "0.3"), ("17.5% of 240", "42"), ("-4 × 0.5", "-2"),
            ("18 minus 3", "15"), ("5 / 3", "5/3"), ("7 divided by 0", "Division by zero is undefined."),
            ("What is 128 * 47?", "6016"), ("Compute .25 times 4", "1"),
            ("999999999999999999 + 1", "1000000000000000000")
        ]:
            with self.subTest(query=query):
                self.assertEqual(calculate(query), expected)

    def test_prose_is_not_a_calculation(self):
        for text in ("Explain 3+5", "Read chapter 2", "2+3*4", "3/4 cup", "2**20", "4/5/2026"):
            self.assertIsNone(calculate(text))

    def test_no_guess_for_explicit_product(self):
        with patch.object(local_provider.LocalProvider, "generate", return_value="6000") as model:
            self.assertEqual(ConversationalProvider().generate("128 * 47"), "6016")
            model.assert_not_called()

    def test_citations_and_facts(self):
        evidence = {"1": "Class starts Friday at 3 pm.", "2": "Tickets cost $45."}
        for answer in ("Classes start Monday [1].", "Free [3].", "There are 45 seats [1].",
                       "It starts Friday.", "It costs $55 [2].", "Friday [1, 7].", "Free [1-8]."):
            with self.subTest(answer=answer):
                self.assertIn("couldn't verify", verify_reply(answer, evidence))
        for answer in ("Friday at 3pm [1].", "Friday [1] for $45 [2].", "Friday [1, 2]."):
            self.assertEqual(verify_reply(answer, evidence), answer)

    def test_stream_does_not_expose_bad_fact(self):
        provider = ConversationalProvider()
        sent = []
        provider.on_chunk = sent.append
        question = evidence_prompt("Price?", {"1": "Classes meet Friday."},
                                   "Answer only from the numbered passages.")
        def wrong(*args, **kwargs):
            if provider.on_chunk:
                provider.on_chunk("$45")
            return "Tickets cost $45 [1]."
        with patch.object(local_provider.LocalProvider, "generate", side_effect=wrong):
            self.assertIn("couldn't verify", provider.generate(question))
        self.assertEqual(sent, [])
        provider.on_chunk("ok")
        self.assertEqual(sent, ["ok"])

    def test_saved_fact(self):
        prompt = memory_prompt("Which day?", [{"key": "class", "text": "Friday"}])
        with patch.object(local_provider.LocalProvider, "generate", return_value="Monday"):
            self.assertIn("couldn't verify", ConversationalProvider().generate(prompt))

    def test_bare_reference(self):
        self.assertEqual(verify_reply("[1]", {"1": "Harvest starts in April."}),
                         'Passage [1] says: "Harvest starts in April."')
        self.assertIn("couldn't verify", verify_reply("[1]", {"1": "x" * 241}))

    def test_unrelated_chat_unchanged(self):
        with patch.object(local_provider.LocalProvider, "generate", return_value="Try Monday."):
            self.assertEqual(ConversationalProvider().generate("Suggest a day"), "Try Monday.")


if __name__ == "__main__":
    unittest.main()
