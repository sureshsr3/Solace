import subprocess
import io
import sys
import tempfile
import unittest
from concurrent.futures import CancelledError
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from background import Tasks
import auth
import main
from privacy import PrivacyError
from task_store import TaskStore
from vault import unseal


class TestPersistentTasks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tasks.db"

    def start(self):
        tasks = Tasks(Mock())
        self.addCleanup(tasks.close)
        tasks.resume(self.path)
        return tasks

    def test_restart_keeps_only_opt_in_answers(self):
        tasks = self.start()
        with patch("background.LocalProvider.generate", return_value="stored answer") as generate:
            tasks.command("/async", "/local ordinary")
            tasks.command("/persist", "/local private question")
            for job in tasks.jobs.values():
                job.future.result(5)
            tasks.close()
            again = self.start()
            self.assertEqual(list(again.jobs), ["p1"])
            self.assertEqual(again.command("/result", "p1"), "stored answer")
            self.assertEqual(generate.call_count, 2)
        blob = self.path.read_bytes()
        self.assertNotIn(b"stored answer", blob)
        self.assertNotIn(b"private question", blob)
        self.assertIn("removed", again.command("/forget-task", "p1"))
        again.close()
        self.assertFalse(self.start().jobs)

    def test_terminal_resumes_only_after_successful_login(self):
        owner = auth.Owner(self.path.parent / "owner.auth")
        store = TaskStore(self.path)
        store.open()
        store.enqueue("/local", "pending query")
        store.close()
        done = Event()
        def answer(question):
            done.set()
            return "verified response"

        with (
            patch("auth.Owner", return_value=owner),
            patch("main.Agent") as agent, patch("main.Memory"),
            patch("background.LocalProvider.generate", side_effect=answer) as generate,
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            with patch("auth.secret", return_value="temporary test account"):
                main.main("--setup")
            with patch("auth.secret", side_effect=["wrong", EOFError()]), self.assertRaises(SystemExit):
                main.main()
            generate.assert_not_called()
            agent.assert_not_called()
            def prompts():
                self.assertTrue(done.wait(5))
                yield "/tasks"
                yield "exit"
            with patch("auth.secret", return_value="temporary test account"), patch("builtins.input", side_effect=prompts()):
                main.main()
            generate.assert_called_once_with("pending query")
            self.assertIn("p1 | /local", output.getvalue())
            agent.return_value.run.assert_not_called()

    def test_abrupt_process_exit_recovers_pending_once(self):
        script = """
import os, sys
from pathlib import Path
from threading import Event
from unittest.mock import Mock
from background import Tasks, LocalProvider
started = Event()
def block(self, question):
    started.set()
    Event().wait(10)
LocalProvider.generate = block
tasks = Tasks(Mock())
tasks.resume(Path(sys.argv[1]))
tasks.command('/persist', '/local interrupted job')
os._exit(0 if started.wait(4) else 1)
"""
        subprocess.run([sys.executable, "-c", script, str(self.path)],
                       cwd=Path(__file__).resolve().parents[1], check=True, timeout=20)
        self.assertNotIn(b"interrupted job", self.path.read_bytes())
        with patch("background.LocalProvider.generate", return_value="recovered") as generate:
            tasks = self.start()
            self.assertEqual(tasks.jobs["p1"].future.result(5), "recovered")
            tasks.close()
            self.assertEqual(self.start().command("/result", "p1"), "recovered")
            generate.assert_called_once_with("interrupted job")

    def test_lock_pauses_and_late_result_cannot_overwrite(self):
        running, release = Event(), Event()
        def slow(question):
            running.set()
            release.wait(5)
            return "old"
        self.addCleanup(release.set)
        tasks = self.start()
        with patch("background.LocalProvider.generate", side_effect=slow):
            tasks.command("/persist", "/local example")
            old = tasks.jobs["p1"].future
            self.assertTrue(running.wait(3))
            tasks.close()
        with patch("background.LocalProvider.generate", return_value="new"):
            again = self.start()
            self.assertEqual(again.jobs["p1"].future.result(5), "new")
        release.set()
        with self.assertRaises(CancelledError):
            old.result(5)
        again.close()
        self.assertEqual(self.start().command("/result", "p1"), "new")

    def test_cancel_running_and_queued(self):
        tasks = self.start()
        release = Event()
        self.addCleanup(release.set)
        with patch("background.LocalProvider.generate", side_effect=lambda q: release.wait(5)):
            for _ in range(3):
                tasks.command("/persist", "/local example")
            self.assertEqual(tasks.jobs["p3"].status(), "queued")
            for key in tasks.jobs:
                self.assertIn("cancelled", tasks.command("/cancel", key))
            tasks.close()
            release.set()
        with patch("background.LocalProvider.generate") as generate:
            again = self.start()
            self.assertEqual([t.status() for t in again.jobs.values()], ["cancelled"] * 3)
            generate.assert_not_called()

    def test_recheck_policy_and_no_unapproved_work(self):
        store = TaskStore(self.path)
        store.open()
        store.enqueue("/local", "question")
        store.enqueue("/index", "file.md")
        store.close()
        with patch("background.route_allowed", return_value=False), patch("background.execute") as run:
            tasks = self.start()
            for job in tasks.jobs.values():
                self.assertIsInstance(job.future.exception(5), PermissionError)
            run.assert_not_called()

    def test_privacy_before_storage_and_on_completion(self):
        tasks = self.start()
        with self.assertRaises(PrivacyError):
            tasks.command("/persist", "/local test@example.invalid")
        self.assertFalse(self.path.exists())
        with patch("background.LocalProvider.generate", return_value="test@example.invalid"):
            tasks.command("/persist", "/local normal")
            self.assertIsInstance(tasks.jobs["p1"].future.exception(5), PrivacyError)
        self.assertNotIn(b"test@example.invalid", unseal(self.path.read_bytes(), "tasks"))
        tasks.close()
        self.assertEqual(self.start().jobs["p1"].status(), "failed")

    def test_competing_session_cannot_claim_queue(self):
        first = self.start()
        second = self.start()
        self.assertIn("unavailable", second.command("/persist", "/local example"))
        first.close()
        self.assertIsNotNone(self.start().store)

    def test_corrupt_queue_is_preserved(self):
        self.path.write_bytes(b"broken")
        tasks = self.start()
        self.assertIn("unavailable", tasks.command("/persist", "/local hello"))
        self.assertEqual(self.path.read_bytes(), b"broken")
        with patch("background.LocalProvider.generate", return_value="ok"):
            tasks.command("/async", "/local hello")
            self.assertEqual(tasks.jobs["1"].future.result(5), "ok")

    def test_capacity_never_evicts_saved_results(self):
        tasks = self.start()
        with patch.object(TaskStore, "LIMIT", 1), patch("background.LocalProvider.generate", return_value="ok"):
            tasks.command("/persist", "/local hello")
            tasks.jobs["p1"].future.result(5)
            with self.assertRaisesRegex(ValueError, "full"):
                tasks.command("/persist", "/local attempt")
            self.assertEqual(tasks.command("/result", "p1"), "ok")
