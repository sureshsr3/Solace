import io
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import main
from background import Tasks
from permissions import BACKGROUND, authorize_command
from session_cache import SessionCache, using_cache


class SuggestionTests(unittest.TestCase):
    def setUp(self):
        self.tasks = Tasks(Mock())
        self.addCleanup(self.tasks.close)

    def suggest(self, arg):
        return self.tasks.command("/suggest", arg)

    def job(self, key, state):
        task = Mock()
        task.status.return_value = state
        self.tasks.jobs[key] = task
        return task

    def test_privacy_and_opt_in(self):
        with patch("background.execute", side_effect=ValueError("private error")):
            self.tasks.command("/async", "/local private prompt")
            with self.assertRaises(ValueError):
                self.tasks.jobs["1"].future.result(timeout=4)
        self.assertFalse(self.tasks.notices())
        result = self.suggest("list")
        self.assertIn("/result 1", result)
        self.assertNotIn("private", result)
        self.assertFalse(self.tasks.notices())
        self.suggest("on")
        self.assertIn("[failure]", self.tasks.notices())
        self.assertFalse(self.tasks.notices())
        self.tasks.command("/forget-task", "1")
        self.assertIn("No current", self.suggest("list"))

    def test_rank_and_deduplicate(self):
        self.tasks.monitor = Mock()
        self.tasks.monitor.worker_limit.return_value = 0
        self.job("1", "queued")
        self.job("2", "failed")
        self.suggest("on")
        self.assertIn("[pressure]", self.tasks.notices())
        self.assertIn("[failure]", self.tasks.notices())
        self.assertFalse(self.tasks.notices())
        self.tasks.monitor.worker_limit.return_value = 2
        self.assertFalse(self.tasks.notices())
        self.tasks.monitor.worker_limit.return_value = 0
        self.assertIn("[pressure]", self.tasks.notices())
        self.tasks.jobs.clear()

    def test_schedules_and_dismissal(self):
        self.job("p1", "scheduled")
        self.suggest("on")
        self.suggest("dismiss schedules")
        self.assertFalse(self.tasks.notices())
        self.suggest("restore")
        self.assertIn("/events failures", self.tasks.notices())
        self.assertEqual(self.tasks.events.mode, "off")
        self.tasks.command("/events", "on")
        self.assertNotIn("[schedules]", self.suggest("list"))
        self.tasks.jobs.clear()

    def test_capacity_and_cleanup(self):
        for _ in range(18):
            self.tasks.command("/remind", "in 1h private reminder")
        self.suggest("on")
        text = self.tasks.notices()
        self.assertIn("[session]", text)
        self.assertNotIn("private", text)
        self.suggest("dismiss session")
        self.tasks.close()
        self.assertFalse(self.tasks.suggestions.enabled)
        self.assertFalse(self.tasks.suggestions.dismissed)

    def test_terminal_reset_and_command_scope(self):
        self.assertIsNone(authorize_command("/suggest", "list"))
        self.assertNotIn("/suggest", BACKGROUND)
        with (patch("main.terminal_input", side_effect=["/suggest on", "reset", "exit"]),
              patch("sys.stdout", new_callable=io.StringIO) as output, using_cache(SessionCache())):
            main.command_loop(Mock(), Mock(), self.tasks)
        self.assertIn("Automatic suggestions on", output.getvalue())
        self.assertFalse(self.tasks.suggestions.enabled)

    def test_feedback_changes_priority_without_enabling(self):
        self.job("1", "failed")
        self.job("p1", "scheduled")
        self.addCleanup(self.tasks.jobs.clear)
        self.suggest("more schedules")
        listing = self.suggest("list")
        self.assertLess(listing.index("[schedules]"), listing.index("[failure]"))
        self.assertFalse(self.tasks.notices())
        self.suggest("on")
        self.assertIn("[schedules]", self.tasks.notices())
        self.assertIn("[failure]", self.tasks.notices())
        self.suggest("more failure")
        self.assertFalse(self.tasks.notices())
        self.suggest("restore")
        self.assertIn("[failure]", self.tasks.notices())

    def test_manual_only_and_feedback_bounds(self):
        self.job("p1", "scheduled")
        self.addCleanup(self.tasks.jobs.clear)
        for _ in range(4):
            self.suggest("less schedules")
        self.assertIn("schedules | -2 | +0 | manual only", self.suggest("profile"))
        self.suggest("on")
        self.assertFalse(self.tasks.notices())
        self.assertIn("[schedules]", self.suggest("list"))
        self.suggest("more schedules")
        self.assertIn("[schedules]", self.tasks.notices())
        self.suggest("off")
        self.assertFalse(self.tasks.suggestions.scores)
        for _ in range(4):
            self.suggest("more pressure")
        self.suggest("more unknown")
        self.assertEqual(self.tasks.suggestions.scores, {"pressure": 2})

    def test_encrypted_save_forget_and_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tasks.db"
            def restart():
                self.tasks.close()
                self.tasks = Tasks(Mock())
                self.tasks.resume(path)
            try:
                restart()
                self.suggest("more schedules")
                self.assertFalse(path.exists())
                self.suggest("on")
                self.suggest("save")
                self.assertNotIn(b"schedules", path.read_bytes())
                self.suggest("less pressure")
                restart()
                self.assertFalse(self.tasks.suggestions.enabled)
                self.assertEqual(self.tasks.suggestions.scores, {"schedules": 1})
                self.tasks.command("/remind", "save in 1h Review")
                self.suggest("forget")
                restart()
                self.assertFalse(self.tasks.suggestions.scores)
                self.assertIn("Review", self.tasks.command("/remind", "list"))
            finally:
                self.tasks.close()

    def test_storage_failure_preserves_current_and_saved(self):
        self.suggest("more failure")
        self.assertIn("unavailable", self.suggest("save"))
        with patch.object(self.tasks, "store") as store:
            store.save_scores.side_effect = OSError()
            self.assertIn("failed", self.suggest("forget"))
            self.assertIn("failed", self.suggest("save"))
        self.assertIn("failure | +1 | +0", self.suggest("profile"))
