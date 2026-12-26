import io
import unittest
from concurrent.futures import CancelledError
from threading import Event
from unittest.mock import Mock, patch

import main
import auth
from background import Tasks
from job_context import notice


class TestBackground(unittest.TestCase):
    def setUp(self):
        self.tasks = Tasks(Mock())
        self.release = Event()
        self.addCleanup(self.tasks.close)
        self.addCleanup(self.release.set)

    def test_concurrent_and_queued_cancellation(self):
        started = [Event(), Event()]
        def slow(question):
            started[int(question)].set()
            self.release.wait(5)
            return "answer " + question
        with patch("background.LocalProvider.generate", side_effect=slow) as generate:
            for i in range(3):
                self.tasks.command("/async", f"/local {i}")
            self.assertTrue(all(event.wait(2) for event in started))
            listing = self.tasks.command("/tasks", "")
            self.assertEqual(listing.count("running"), 2)
            self.assertIn("3 | /local | queued", listing)
            self.assertIn("cancelled", self.tasks.command("/cancel", "3"))
            self.assertIn("running", self.tasks.command("/result", "1"))
            self.release.set()
            for key in ("1", "2"):
                self.tasks.jobs[key].future.result(timeout=2)
            self.assertEqual(self.tasks.command("/result", "1"), "answer 0")
            self.assertEqual(generate.call_count, 2)

    def test_running_cancel_discards_late_result(self):
        started = Event()
        def slow(question):
            started.set()
            self.release.wait(5)
            return "private answer"
        with patch("background.LocalProvider.generate", side_effect=slow):
            self.tasks.command("/async", "/local private prompt")
            self.assertTrue(started.wait(2))
            self.tasks.command("/cancel", "1")
            self.release.set()
            with self.assertRaises(CancelledError):
                self.tasks.jobs["1"].future.result(timeout=2)
            self.assertIn("cancelled", self.tasks.command("/result", "1"))
            self.assertNotIn("private", self.tasks.command("/tasks", ""))

    def test_denied_commands(self):
        for request in ["/remember x=y", "/index notes.txt", "/forget x", "web_search X",
                        "/async /local hi", "/local", "/lock", "/audit"]:
            self.assertIn("Usage", self.tasks.command("/async", request))
        with patch("background.route_allowed", return_value=False):
            self.assertIn("denied", self.tasks.command("/async", "/ask-memory X"))
        self.assertFalse(self.tasks.jobs)

    def test_error_redaction(self):
        with patch("background.LocalProvider.generate", side_effect=RuntimeError("private text")):
            self.tasks.command("/async", "/local secret")
            self.tasks.jobs["1"].future.exception(timeout=2)
        result = self.tasks.command("/result", "1")
        self.assertIn("failed", result)
        self.assertNotIn("private", result)

    def test_queue_bound_and_close(self):
        self.tasks.MAX_ACTIVE = 1
        with patch("background.LocalProvider.generate", side_effect=lambda q: self.release.wait(5)):
            self.tasks.command("/async", "/local slow")
            self.assertIn("full", self.tasks.command("/async", "/local next"))
            self.tasks.close()
            self.assertFalse(self.tasks.jobs)
            self.assertIn("closed", self.tasks.command("/result", "1"))

    def test_notices_private_to_result(self):
        def ask(*args):
            notice("offline fallback")
            return "answer"
        with patch("background.SemanticMemory.ask_local", side_effect=ask), \
             patch("sys.stdout", new_callable=io.StringIO) as output:
            self.tasks.command("/async", "/ask-memory test")
            self.tasks.jobs["1"].future.result(timeout=2)
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(self.tasks.command("/result", "1"), "offline fallback\nanswer")

    def test_document_dispatch_and_history(self):
        self.tasks.MAX_HISTORY = 2
        with patch("background.DocumentIndex") as docs:
            docs.return_value.command.return_value = "excerpt"
            for i in range(1, 4):
                self.tasks.command("/async", "/search-docs example")
                self.tasks.jobs[str(i)].future.result(timeout=2)
            self.assertEqual(list(self.tasks.jobs), ["2", "3"])
            self.assertEqual(self.tasks.command("/result", "3"), "excerpt")

    def test_terminal_remains_responsive_and_lock_clears_jobs(self):
        started = Event()
        def slow(question):
            started.set()
            self.release.wait(5)
            return "hidden answer"
        def lines():
            yield "/async /local slow"
            self.assertTrue(started.wait(2))
            yield "time"
            yield "/tasks"
            raise main.Locked()
        iterator = lines()
        with (
            patch("main.Agent") as agent, patch("main.Memory"),
            patch("main.terminal_input", side_effect=lambda _: next(iterator)),
            patch("background.LocalProvider.generate", side_effect=slow),
            patch("sys.stdout", new_callable=io.StringIO) as output,
            patch("main.Tasks", return_value=self.tasks),
            self.assertRaises(main.Locked),
        ):
            main.run_assistant()
        self.assertIn("[Route: Python]", output.getvalue())
        self.assertIn("running", output.getvalue())
        self.assertTrue(self.tasks.closed)
        self.assertFalse(self.tasks.jobs)
        agent.return_value.run.assert_not_called()

    def test_idle_lock_closes_tasks_before_next_line(self):
        cleaned = Event()
        def cleanup():
            self.tasks.close()
            cleaned.set()
        def read(prompt):
            self.assertTrue(cleaned.wait(2))
            self.assertTrue(self.tasks.closed)
            self.assertFalse(self.tasks.jobs)
            return "/result 1"
        with (
            patch("background.LocalProvider.generate", return_value="private answer"),
            auth.session((Mock(), "test")), auth.on_idle(cleanup),
            patch("auth.IDLE_SECONDS", 0.01), patch("builtins.input", read),
            self.assertRaises(auth.Locked),
        ):
            self.tasks.command("/async", "/local hello")
            self.tasks.jobs["1"].future.result(timeout=2)
            auth.terminal_input("test")
