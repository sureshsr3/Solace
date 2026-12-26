import io
import unittest
from threading import Event
from unittest.mock import Mock, patch

import main
from background import Tasks
from session_events import EventInbox, TaskEvent


class SessionEventTests(unittest.TestCase):
    def setUp(self):
        self.tasks = Tasks(Mock())
        self.addCleanup(self.tasks.close)

    def events(self, mode):
        return self.tasks.command("/events", mode)

    def test_history_and_prompt_limits(self):
        inbox = EventInbox()
        inbox.publish(TaskEvent("1", "completed"))
        self.assertFalse(inbox.drain())
        inbox.command("on")
        for n in range(25):
            inbox.publish(TaskEvent(str(n), "completed"))
        notices = inbox.drain()
        self.assertEqual(notices.count("completed"), 3)
        self.assertIn("22 earlier", notices)
        self.assertFalse(inbox.drain())
        self.assertEqual(inbox.command("list").count("completed"), 20)
        inbox.command("off")
        self.assertFalse(inbox.history)

    def test_failures_only_and_forgetting(self):
        self.events("failures")
        with patch("background.execute", side_effect=["private answer", ValueError("private error")]):
            self.tasks.command("/async", "/local private prompt")
            self.tasks.jobs["1"].future.result(timeout=4)
            self.tasks.command("/async", "/local private prompt")
            with self.assertRaises(ValueError):
                self.tasks.jobs["2"].future.result(timeout=4)
        self.assertEqual(self.tasks.notices(), "Task 2 failed. Use /result 2.")
        self.assertNotIn("private", self.events("list"))
        self.tasks.command("/forget-task", "2")
        self.assertIn("No recent events", self.events("list"))

    def test_cancelled_job_never_announces_late_answer(self):
        self.events("on")
        release = Event()
        started = Event()
        def slow(*args):
            started.set()
            release.wait(5)
            return "private"
        with patch("background.execute", side_effect=slow):
            self.tasks.command("/async", "/local question")
            self.assertTrue(started.wait(3))
            self.tasks.command("/cancel", "1")
            release.set()
            from concurrent.futures import CancelledError
            with self.assertRaises(CancelledError):
                self.tasks.jobs["1"].future.result(timeout=4)
        self.assertFalse(self.tasks.notices())

    def test_terminal_delivers_once_and_reset_clears(self):
        def lines():
            yield "/events on"
            yield "/async /local private question"
            self.tasks.jobs["1"].future.result(timeout=4)
            yield "time"
            yield "reset"
            yield "exit"
        from session_cache import SessionCache, using_cache
        with (patch("background.execute", return_value="private answer"),
              patch("main.terminal_input", side_effect=lines()),
              patch("sys.stdout", new_callable=io.StringIO) as output,
              using_cache(SessionCache())):
            main.command_loop(Mock(), Mock(), self.tasks)
        self.assertEqual(output.getvalue().count("Task 1 completed."), 1)
        self.assertNotIn("private answer", output.getvalue())
        self.assertIn("No recent events", self.events("list"))

    def test_close_disables_and_clears(self):
        self.events("on")
        self.tasks.events.publish(TaskEvent("p2", "completed"))
        self.tasks.close()
        self.assertFalse(self.tasks.notices())
        self.assertFalse(self.tasks.events.history)
        self.assertEqual(self.tasks.events.mode, "off")
        self.assertIn("closed", self.events("on"))
