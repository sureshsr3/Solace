import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from background import Tasks
from privacy import PrivacyError
from scheduling import schedule_request
from vault import database


class TestScheduling(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tasks.db"
        self.now = 1800000000
        provider = patch("background.LocalProvider.generate", return_value="sample answer")
        self.generate = provider.start()
        self.addCleanup(provider.stop)

    def start(self):
        tasks = Tasks(Mock(), clock=lambda: self.now)
        self.addCleanup(tasks.close)
        tasks.resume(self.path)
        return tasks

    def advance(self, tasks, seconds):
        self.now += seconds
        tasks._wake()

    def test_deadline_and_reopen(self):
        tasks = self.start()
        tasks.command("/schedule", "in 10m low /local private subject")
        self.assertIn("scheduled", tasks.command("/tasks", ""))
        self.assertNotIn("private subject", tasks.command("/schedules", ""))
        self.assertNotIn(b"private subject", self.path.read_bytes())
        tasks.command("/priority", "p1 high")
        tasks.close()
        again = self.start()
        self.assertIn("high", again.command("/schedules", ""))
        self.advance(again, 599)
        self.generate.assert_not_called()
        self.advance(again, 1)
        self.assertEqual(again.jobs["p1"].future.result(3), "sample answer")
        self.assertIn("No active", again.command("/schedules", ""))
        again.close()
        restored = self.start()
        self.assertEqual(restored.command("/result", "p1"), "sample answer")
        self.assertIn("completed | high", restored.command("/tasks", ""))
        self.generate.assert_called_once()

    def test_real_timer_wakes_without_foreground_input(self):
        import time
        tasks = Tasks(Mock(), clock=time.time)
        self.addCleanup(tasks.close)
        tasks.resume(self.path)
        tasks.command("/schedule", "in 1s /local timer")
        self.assertEqual(tasks.jobs["p1"].future.result(5), "sample answer")

    def test_recurring_coalesces_missed_runs_and_keeps_latest(self):
        tasks = self.start()
        tasks.command("/schedule", "every 1m /local periodic")
        first = tasks.jobs["p1"].future
        self.advance(tasks, 250)
        first.result(3)
        self.assertEqual(tasks.jobs["p1"].due, self.now + 50)
        self.generate.assert_called_once()
        tasks.close()
        again = self.start()
        self.assertIn("sample answer", again.command("/result", "p1"))
        self.generate.return_value = "second answer"
        second = again.jobs["p1"].future
        self.advance(again, 50)
        second.result(3)
        self.assertIn("second answer", again.command("/result", "p1"))
        self.assertEqual(self.generate.call_count, 2)
        again.command("/cancel", "p1")
        again.close()
        resumed = self.start()
        self.advance(resumed, 600)
        self.assertEqual(self.generate.call_count, 2)
        self.assertEqual(resumed.jobs["p1"].status(), "cancelled")

    def test_no_overlap_while_slow(self):
        started, release = Event(), Event()
        self.addCleanup(release.set)
        def slow(question):
            started.set()
            release.wait(5)
            return "done"
        self.generate.side_effect = slow
        tasks = self.start()
        tasks.command("/schedule", "every 1m /local periodic")
        first = tasks.jobs["p1"].future
        self.advance(tasks, 60)
        self.assertTrue(started.wait(3))
        self.advance(tasks, 200)
        self.generate.assert_called_once()
        release.set()
        first.result(3)
        self.assertEqual(tasks.jobs["p1"].due, self.now + 40)

    def test_priority_and_fifo_without_preemption(self):
        tasks = self.start()
        gates = [Event(), Event()]
        for gate in gates:
            self.addCleanup(gate.set)
        order = []
        def work(question):
            if question.isdigit():
                gates[int(question)].wait(5)
            else:
                order.append(question)
            return "answer"
        self.generate.side_effect = work
        for question in ("0", "1"):
            tasks.command("/async", "/local " + question)
        tasks.command("/async", "low /local last")
        tasks.command("/async", "/local first")
        tasks.command("/persist", "high /local second")
        tasks.command("/priority", "4 high")
        self.assertEqual(order, [])
        gates[0].set()
        tasks.jobs["3"].future.result(3)
        self.assertEqual(order, ["first", "second", "last"])
        gates[1].set()
        tasks.jobs["2"].future.result(3)

    def test_invalid_schedule_and_privacy(self):
        tasks = self.start()
        for arg in ["every 1s /local hi", "in 0m /local hi", "at 2030-01-01T12:00 /local hi",
                    "at 2020-01-01T09:00Z /local hi", "every 1year /local hi"]:
            with self.assertRaises(ValueError):
                tasks.command("/schedule", arg)
        with self.assertRaises(PrivacyError):
            tasks.command("/schedule", "in 1h /local name@example.invalid")
        tasks.command("/schedule", "in 1h /forget key")
        self.assertFalse(tasks.jobs)

    def test_absolute_offset_equivalence(self):
        a = schedule_request("at 2030-01-01T09:00-05:00 /local hi", self.now)
        b = schedule_request("at 2030-01-01T14:00Z /local hi", self.now)
        self.assertEqual(a, b)

    def test_revocation_stops_recurring_job(self):
        tasks = self.start()
        tasks.command("/schedule", "every 1h /local hello")
        with patch("background.route_allowed", return_value=False):
            self.advance(tasks, 3600)
            self.assertIsInstance(tasks.jobs["p1"].future.exception(3), PermissionError)
        tasks.close()
        self.assertEqual(self.start().jobs["p1"].status(), "failed")
        self.generate.assert_not_called()

    def test_upgrade_existing_queue(self):
        with database(self.path, "tasks", write=True) as db:
            db.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, command TEXT NOT NULL, "
                       "question TEXT, state TEXT NOT NULL, answer TEXT)")
            db.execute("INSERT INTO jobs VALUES(1, '/local', NULL, 'completed', 'old answer')")
            db.execute("INSERT INTO jobs VALUES(2, '/local', 'old question', 'pending', NULL)")
        tasks = self.start()
        self.assertEqual(tasks.command("/result", "p1"), "old answer")
        self.assertEqual(tasks.jobs["p2"].future.result(3), "sample answer")
        self.generate.assert_called_once_with("old question")
