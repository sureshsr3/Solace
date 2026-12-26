import unittest
from unittest.mock import Mock, patch

from background import Tasks
from task_rules import USAGE


class TaskRuleTests(unittest.TestCase):
    def setUp(self):
        self.tasks = Tasks(Mock())
        self.addCleanup(self.tasks.close)
        self.rules = self.tasks.rules

    def test_streak_and_preview(self):
        self.rules.command("add failed /local 2 resources")
        self.rules.publish("/local", "failed")
        self.rules.publish("/mission", "completed")
        for _ in range(2):
            self.assertIn("would trigger", self.rules.command("test failed /local"))
        self.assertFalse(self.tasks.notices())
        self.rules.publish("/local", "completed")
        self.assertIn("0/2", self.rules.command("list"))
        self.rules.publish("/local", "failed")
        self.assertFalse(self.tasks.notices())

    def test_multiple_matches_render_one_report(self):
        monitor = self.tasks.monitor = Mock()
        monitor.report.return_value = "CPU sample"
        for source in ("any", "/local"):
            self.rules.command(f"add failed {source} 1 resources")
        for _ in range(3):
            self.rules.publish("/local", "failed")
        text = self.tasks.notices()
        self.assertEqual(text.count("triggered 3"), 2)
        self.assertEqual(text.count("CPU sample"), 1)
        monitor.report.assert_called_once()
        self.assertFalse(self.tasks.notices())

    def test_worker_outcomes_without_event_subscription(self):
        self.tasks.command("/rules", "add completed any 1 queue")
        self.tasks.command("/rules", "add failed /local 1 notify")
        with patch("background.execute", side_effect=["private answer", ValueError("private error")]):
            self.tasks.command("/async", "/local private question")
            self.tasks.jobs["1"].future.result(timeout=4)
            self.tasks.command("/async", "/local private question")
            with self.assertRaises(ValueError):
                self.tasks.jobs["2"].future.result(timeout=4)
        lines = self.tasks.notices()
        self.assertIn("Rule 1", lines)
        self.assertIn("Rule 2", lines)
        self.assertIn("completed 1, failed 1", lines)
        self.assertNotIn("private", lines)
        self.assertFalse(self.tasks.events.history)

    def test_rejects_invalid_or_recursive_actions(self):
        for arg in ("add failed any 1 /async", "add completed any 0 notify",
                    "add failed /screen 1 queue", "add failed any 1 notify extra"):
            self.assertEqual(self.rules.command(arg), USAGE)
        self.assertFalse(self.rules.rules)
        for n in range(1, 9):
            self.rules.command(f"add completed any {n} notify")
        self.assertIn("already", self.rules.command("add completed any 1 notify"))
        self.assertIn("limit", self.rules.command("add completed any 9 notify"))

    def test_remove_clear_and_close_drop_pending_actions(self):
        for command in ("remove 1", "clear", "close"):
            self.rules.command("add completed any 1 notify")
            self.rules.publish("/local", "completed")
            if command == "close":
                self.tasks.close()
            else:
                self.rules.command(command)
            self.assertFalse(self.tasks.notices())
            self.assertFalse(self.rules.rules)
