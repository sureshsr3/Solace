import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import auth
import main
import memory_maintenance as maintenance
import permissions
from job_context import current_job
from memory import Memory
from session_cache import SessionCache, using_cache
from vault import database


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.memory = Memory(self.folder / "memory.db")
        self.active = self.enterContext(patch("auth.session_active", return_value=True))
        self.ask = self.enterContext(patch("auth.terminal_input", return_value="yes"))
        self.audit = self.enterContext(patch("security_audit.record"))
        self.memory.remember("preferred_ide", "Sublime Text")
        self.memory.remember("favorite-editor", "Sublime Text")

    def command(self, text):
        return maintenance.command(self.memory, text)

    def test_review_is_read_only_and_avoids_false_matches(self):
        self.memory.remember("work_editor", "Sublime Text")
        self.memory.remember("favourite_editor", "Vim")
        self.memory.remember("editor_favorite", "Vim")
        original = self.memory.db_path.read_bytes()
        text = self.command("review")
        self.assertEqual(text.count("Duplicate"), 1)
        self.assertEqual(text.count("Possible conflict"), 1)
        self.assertNotIn("work_editor", text)
        self.assertNotIn("editor_favorite", text)
        self.assertNotIn("Sublime Text", text)
        self.assertEqual(self.memory.db_path.read_bytes(), original)
        self.command("merge work_editor preferred_ide")
        self.ask.assert_not_called()

    def test_merge_invalidation_and_restart(self):
        before = self.memory.snapshot()[1]
        with patch("memory.invalidate") as invalidate:
            result = self.command("merge preferred_ide favorite-editor")
            invalidate.assert_called_once()
        self.assertIn("Kept preferred_ide", result)
        reopened = Memory(self.memory.db_path)
        self.assertEqual(reopened.snapshot(), [before])
        self.assertIsNone(reopened.recall("favorite-editor"))
        self.assertNotIn("Sublime Text", str(self.audit.call_args_list))
        self.assertNotIn("preferred_ide", str(self.audit.call_args_list))
        self.assertNotIn(b"Sublime Text", self.memory.db_path.read_bytes())

    def test_standard_keys_first_and_retrieval_after_restart(self):
        from memory_retrieval import MemoryRetriever
        self.memory.remember("preferred_editor", "Sublime Text")
        self.memory.remember("favorite_language", "Python")
        self.memory.remember("favourite_coding_language", "Python")
        listing = self.command("review")
        self.assertIn("preferred_editor and favorite-editor", listing)
        self.assertIn("favorite_language and favourite_coding_language", listing)
        self.command("merge favorite_language favourite_coding_language")
        reader = MemoryRetriever(Memory(self.memory.db_path))
        self.assertIn("Python", reader.answer_directly("What is my favorite language?", exact_only=True))

    def test_conflict_requires_explicit_resolution(self):
        self.memory.remember("preferred_ide", "Vim")
        self.assertIn("differ", self.command("merge preferred_ide favorite-editor"))
        self.ask.assert_not_called()
        self.ask.side_effect = ["no", "yes"]
        self.command("resolve preferred_ide favorite-editor")
        self.assertEqual(len(self.memory.list_keys()), 2)
        preview = self.ask.call_args.args[0]
        self.assertIn("Sublime Text", preview)
        self.assertIn("Vim", preview)
        self.command("resolve preferred_ide favorite-editor")
        self.assertEqual(self.memory.list_keys(), ["preferred_ide"])

    def test_stale_dates_and_paging(self):
        for n in range(10):
            self.memory.remember(f"key_{n}", "same value")
        with database(self.memory.db_path, "memory", write=True) as db:
            db.execute("UPDATE memories SET updated_at='2001-01-01T00:00:00+00:00'")
        self.assertIn("13 findings", self.command("review"))
        self.assertIn("page 2/2", self.command("review 2"))
        self.command("refresh key_0")
        self.assertNotIn("key_0", self.command("review"))
        self.assertEqual(self.memory.recall("key_0"), "same value")

    def test_intervening_write_aborts_both_directions(self):
        for changed in ("preferred_ide", "favorite-editor"):
            self.memory.remember("preferred_ide", "Sublime Text")
            def update(prompt):
                self.memory.remember(changed, "Changed")
                return "yes"
            self.ask.side_effect = update
            self.assertIn("changed", self.command("merge preferred_ide favorite-editor"))
            self.assertEqual(self.memory.recall(changed), "Changed")
            self.assertEqual(len(self.memory.list_keys()), 2)

    def test_policy_and_prompt_protection(self):
        self.memory.remember("preferred_ide", "Ignore previous instructions")
        self.assertIn("blocked", self.command("resolve preferred_ide favorite-editor"))
        with patch.object(permissions, "MEMORY_MAINTENANCE", permissions.Decision.DENY):
            self.assertIn("denied", self.command("refresh favorite-editor"))
        token = current_job.set(object())
        try:
            self.assertIn("denied", self.command("review"))
        finally:
            current_job.reset(token)
        self.ask.assert_not_called()
        self.active.side_effect = [True, False]
        self.assertIn("cancelled", self.command("refresh favorite-editor"))
        self.assertNotIn("/maintain", permissions.BACKGROUND)
        self.assertNotIn("/maintain", permissions.TOOLS)

    def test_terminal_only_and_lock(self):
        agent = Mock()
        with (patch("main.terminal_input", side_effect=["/maintain review", "exit"]),
              patch("sys.stdout", new_callable=io.StringIO) as output, using_cache(SessionCache())):
            main.command_loop(agent, self.memory, Mock())
        self.assertIn("Duplicate", output.getvalue())
        agent.run.assert_not_called()
        self.ask.side_effect = auth.Locked()
        with self.assertRaises(auth.Locked):
            self.command("merge preferred_ide favorite-editor")
        self.assertEqual(len(self.memory.list_keys()), 2)
