import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from background import Tasks


class SavedReminderTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "tasks.db"
        self.now = 1800000000
        self.toast = self.enterContext(patch("reminder_alerts.show_toast"))
        self.start()

    def start(self):
        self.tasks = Tasks(Mock(), clock=lambda: self.now)
        self.addCleanup(self.tasks.close)
        self.tasks.resume(self.path)

    def restart(self):
        self.tasks.close()
        self.start()

    def remind(self, text):
        return self.tasks.command("/remind", text)

    def test_encrypted_restart_and_acknowledgement(self):
        self.assertIn("s1", self.remind("save in 5m Check project progress"))
        self.assertNotIn(b"Check project progress", self.path.read_bytes())
        self.remind("in 1m Temporary")
        self.remind("desktop on")
        self.now += 301
        self.restart()
        self.assertFalse(self.tasks.alerts.enabled)
        self.assertEqual(self.tasks.notices(), "Reminder s1 | Check project progress")
        self.restart()
        self.assertFalse(self.tasks.notices())
        self.assertIn("delivered", self.remind("list"))
        self.remind("snooze s1 1m")
        self.restart()
        self.now += 60
        self.assertIn("Check project progress", self.tasks.notices())
        self.remind("done s1")
        self.restart()
        self.assertNotIn("Check project progress", self.remind("list"))
        self.toast.assert_not_called()

    def test_recurring_and_independent_session_clear(self):
        self.remind("save every 1m Stretch")
        self.remind("clear")
        self.now += 190
        self.restart()
        self.assertEqual(self.tasks.notices().count("Stretch"), 1)
        self.restart()
        self.assertFalse(self.tasks.notices())
        self.now += 50
        self.assertIn("Stretch", self.tasks.notices())

    def test_desktop_grouping_and_terminal_copy(self):
        self.remind("desktop on")
        self.remind("in 10m One")
        self.remind("save every 10m Two")
        self.now += 600
        self.tasks._wake()
        self.tasks._wake()
        self.toast.assert_called_once_with()
        self.now += 600
        self.tasks._wake()
        self.assertEqual(self.toast.call_count, 2)
        self.assertEqual(self.tasks.notices().count("Reminder"), 2)
        self.remind("desktop off")
        self.now += 600
        self.tasks._wake()
        self.assertEqual(self.toast.call_count, 2)

    def test_notification_failure_retains_text(self):
        self.toast.side_effect = OSError()
        self.remind("desktop on")
        self.remind("in 1m Check timer")
        self.now += 60
        self.tasks._wake()
        lines = self.tasks.notices()
        self.assertIn("notification failed", lines)
        self.assertIn("Check timer", lines)

    def test_write_failure_keeps_old_state(self):
        self.remind("save in 1m First")
        with patch.object(self.tasks.store, "save_reminders", side_effect=OSError()):
            self.assertIn("not saved", self.remind("done s1"))
            self.assertIn("First", self.remind("list"))
            self.now += 60
            self.assertIn("unavailable", self.tasks.notices())
        self.assertIn("First", self.tasks.notices())

    def test_rejects_sensitive_or_transient_sources(self):
        self.remind("save in 1m password: test")
        self.remind("save after 1 Review")
        self.assertFalse(self.tasks.saved_reminders.items)
        self.assertFalse(self.path.exists())
