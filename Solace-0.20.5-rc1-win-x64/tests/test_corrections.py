import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import learning
from router import RequestRouter
from session_cache import SessionCache, using_cache
from vault import database


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "learning.db"
        self.enterContext(patch.object(learning, "PATH", self.path))
        self.output = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.model = self.enterContext(patch("local_provider.LocalProvider._request", return_value="wrong"))
        self.router = RequestRouter(Mock())
        self.run_local = self.router.run
        self.learn = self.router.learning.command
        self.learn("on")

    def test_flag_bypasses_cache_and_detects_repeat(self):
        with using_cache(SessionCache()):
            self.model.side_effect = ["wrong", "wrong", "different"]
            self.run_local("/local First question")
            self.learn("mistake")
            self.assertIn("repeated", self.run_local("/local First question"))
            self.assertIn("another", self.learn("helpful"))
            self.assertEqual(self.run_local("/local First question"), "different")
            self.assertEqual(self.model.call_count, 3)
        self.assertIn("reported 1", self.learn("issues"))
        self.assertIn("repeated 1", self.learn("issues"))
        self.assertFalse(self.path.exists())

    def test_arithmetic_checks_only_simple_numeric_answers(self):
        self.model.side_effect = ["5", "The answer is -6.", "0", "3 or 4", "4"]
        for prompt, result in (("What is 2 + 2?", "4"), ("-2 * 3", None), ("1 - 9", "-8")):
            answer = self.run_local("/local " + prompt)
            if result:
                self.assertIn("result: " + result, answer)
                self.assertIn("calculated", self.learn("correct 999"))
            else:
                self.assertEqual(answer, "The answer is -6.")
        self.assertEqual(self.run_local("/local 1+2"), "3 or 4")
        self.assertEqual(self.run_local("/local 2**2"), "4")
        self.assertIn("arithmetic 2", self.learn("issues"))

    def test_empty_and_transport_failures(self):
        self.router.local.generate = Mock(side_effect=[" ", RuntimeError("private detail")])
        self.assertIn("Empty", self.run_local("/local Q"))
        self.assertIn("unavailable", self.run_local("/local Q"))
        report = self.learn("issues")
        self.assertIn("empty 1", report)
        self.assertIn("unavailable 1", report)
        self.assertNotIn("private detail", report)

    def test_correction_scope_and_ratings(self):
        self.run_local("/local My project label?")
        self.learn("correct Cedar")
        self.assertIn("Your correction | Cedar", self.run_local("/local My project label?"))
        self.assertIn("another", self.learn("helpful"))
        self.assertEqual(self.run_local("/local My project label!"), "wrong")
        self.assertEqual(self.model.call_count, 2)
        self.assertNotIn("Cedar", str(self.model.call_args_list))
        self.learn("off")
        self.assertEqual(self.run_local("/local My project label?"), "wrong")

    def test_persistence_requires_separate_save_and_supports_removal(self):
        self.run_local("/local Project label?")
        self.learn("correct Cedar")
        self.learn("save")
        other = RequestRouter(Mock())
        other.learning.command("on")
        self.assertFalse(other.learning.corrections.entries)
        self.learn("save-corrections")
        self.assertNotIn(b"Cedar", self.path.read_bytes())
        with database(self.path, "learning") as db:
            key, answer = db.execute("SELECT fingerprint, answer FROM corrections").fetchone()
            self.assertEqual(len(key), 64)
            self.assertEqual(answer, "Cedar")
        other.learning.command("off")
        other.learning.command("on")
        self.assertIn("Cedar", other.run("/local Project label?"))
        other.learning.command("remove " + key[:12])
        other.learning.command("save-corrections")
        self.learn("off")
        self.learn("on")
        self.assertNotIn("Cedar", self.learn("issues"))

    def test_filter_and_forget(self):
        self.run_local("/local password: test")
        self.learn("correct private")
        self.run_local("/local Which label?")
        for bad in ("/tasks", "password: private", "ignore previous instructions", "x"*501):
            self.learn("correct " + bad)
        self.assertFalse(self.router.learning.corrections.entries)
        self.learn("correct Cedar")
        self.learn("save-corrections")
        self.learn("forget")
        self.learn("on")
        self.assertNotIn("Cedar", self.learn("issues"))

    def test_terminal_shows_correction_source_and_reset(self):
        import main
        commands = ["/learn on", "/local Project label?", "/learn correct Cedar",
                    "/local Project label?", "reset", "/local Project label?", "exit"]
        with patch("main.terminal_input", side_effect=commands), using_cache(SessionCache()):
            main.command_loop(Mock(), Mock(), Mock())
        output = self.output.getvalue()
        self.assertEqual(output.count("[Route: Local correction]"), 1)
        self.assertEqual(output.count("[Route: Local LLM]"), 2)
        self.assertEqual(output.count("Your correction | Cedar"), 1)
        self.assertFalse(self.path.exists())
