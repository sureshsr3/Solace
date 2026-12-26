import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main
from memory import Memory
from memory_extraction import propose


class TestExtraction(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.memory = Memory(Path(directory.name) / "test.db")

    def chat(self, *lines):
        output = io.StringIO()
        with (
            patch.object(main, "Memory", return_value=self.memory),
            patch.object(main, "Agent") as agent,
            patch("main.terminal_input", side_effect=[*lines, "exit"]),
            patch("sys.stdout", output),
        ):
            main.run_assistant()
            agent.return_value.run.assert_not_called()
        return output.getvalue()

    def test_confirm_and_recall_after_restart(self):
        output = self.chat("I recently started learning machine learning.", "Yes.")
        self.assertIn("Remember learning topic = 'machine learning'", output)
        self.assertIn("Learning topic: 'machine learning'", self.chat("What is my learning topic?"))

    def test_cancel_or_interrupt(self):
        for reply in ["no", "cancel", "/memories", "reset", "exit", ""]:
            with self.subTest(reply=reply):
                self.chat("I'm learning Rust", reply)
                self.assertEqual(self.memory.list_keys(), [])

    def test_update_duplicate_and_decline(self):
        self.memory.remember("favorite_language", "Python")
        output = self.chat("My favorite programming language is Rust.", "no")
        self.assertIn("Replace favorite language 'Python' with 'Rust'", output)
        self.assertEqual(self.memory.recall("favorite_language"), "Python")
        self.assertIn("already saved", self.chat("My favorite language is python"))
        self.chat("My favorite language is Rust", "yes")
        self.assertEqual(self.memory.recall("favorite_language"), "Rust")

    def test_stale_consent(self):
        proposal = propose("My preferred IDE is VS Code", self.memory)
        self.memory.remember("preferred_editor", "Vim")
        with self.assertRaises(ValueError):
            self.memory.remember(proposal.key, proposal.value, expected=proposal.previous)
        self.assertEqual(self.memory.recall("preferred_editor"), "Vim")

    def test_sensitive_and_manual(self):
        output = self.chat("My password is example", "/remember test=manual")
        self.assertNotIn("example", output)
        self.assertEqual(self.memory.list_keys(), ["test"])

    def test_skip_uncertain_and_questions(self):
        for text in ["I'm not learning Rust", "I'm learning Java. Can you help?",
                     "My favorite color is not red", "What am I learning?",
                     "/local I'm learning Python"]:
            self.assertIsNone(propose(text, self.memory))

    def test_one_pending_fact(self):
        self.chat("I’m learning C++", "My current project is Atlas", "yes")
        self.assertEqual(self.memory.list_keys(), ["current_project"])
        self.assertEqual(self.memory.recall("current_project"), "Atlas")
