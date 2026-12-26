import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import auth
import main
from permissions import authorize_tool


class TestAuth(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.auth"
        self.owner = auth.Owner(self.path)
        self.sample = "synthetic test phrase only"
        output = patch("sys.stdout", new_callable=io.StringIO)
        self.output = output.start()
        self.addCleanup(output.stop)

    def enroll(self):
        with patch("auth.secret", return_value=self.sample):
            self.owner.enroll()

    def test_enrollment_and_restart(self):
        self.enroll()
        with patch("auth.secret", return_value=self.sample):
            self.assertTrue(auth.Owner(self.path).login())
            with self.assertRaises(auth.LoginError):
                self.owner.enroll()
        self.assertNotIn(self.sample.encode(), self.path.read_bytes())
        self.assertNotIn(self.sample, self.output.getvalue())

    def test_no_data_access_before_login(self):
        with (patch("auth.Owner", return_value=self.owner), patch("main.Agent") as agent,
              patch("main.Memory") as memory, self.assertRaises(SystemExit)):
            main.main()
        agent.assert_not_called()
        memory.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_bad_enrollment(self):
        for replies in (["short"], [self.sample, "different"]):
            with patch("auth.secret", side_effect=replies), self.assertRaises(auth.LoginError):
                self.owner.enroll()
            self.assertFalse(self.path.exists())

    def test_cooldown_across_process_reopens(self):
        self.enroll()
        with patch("auth.time.time", return_value=1000), patch("auth.secret", return_value="wrong"):
            for _ in range(4):
                with self.assertRaises(auth.WrongPassword):
                    auth.Owner(self.path).login()
            with self.assertRaisesRegex(auth.LoginError, "60 seconds"):
                self.owner.login()
        with patch("auth.time.time", return_value=1059), patch("auth.secret") as prompt:
            with self.assertRaisesRegex(auth.LoginError, "1 seconds"):
                auth.Owner(self.path).login()
            prompt.assert_not_called()
        with patch("auth.time.time", return_value=1060), patch("auth.secret", return_value=self.sample):
            self.assertTrue(self.owner.login())
            self.assertEqual(self.owner._load()["until"], 0)

    def test_change_requires_current_secret_and_invalidates_session(self):
        self.enroll()
        new = "another synthetic phrase"
        with patch("auth.secret", return_value="incorrect"), self.assertRaises(auth.WrongPassword):
            self.owner.enroll(change=True)
        with patch("auth.secret", side_effect=[self.sample, self.sample, new, new]):
            version = self.owner.login()
            self.owner.enroll(change=True)
        with auth.session((self.owner, version)), patch("builtins.input", return_value="/memories"):
            with self.assertRaises(auth.Locked):
                auth.terminal_input("test")
        with patch("auth.secret", return_value=new):
            self.assertTrue(self.owner.login())

    def test_expired_search_approval_is_discarded(self):
        with (auth.session((self.owner, "old")), patch("builtins.input", return_value="yes"),
              patch("auth.time.monotonic", side_effect=[0, 300]), self.assertRaises(auth.Locked)):
            authorize_tool("web_search", {"query": "weather"})

    def test_timer_locks_while_waiting_for_input(self):
        import time
        def delayed_input(prompt):
            time.sleep(0.1)
            return "/memories"
        with (auth.session((self.owner, "old")), patch("builtins.input", delayed_input),
              patch("auth.IDLE_SECONDS", 0.01), self.assertRaises(auth.Locked)):
            auth.terminal_input("test")
        self.assertIn("Locked for inactivity", self.output.getvalue())

    def test_lock_discards_pending_memory_and_starts_fresh(self):
        self.enroll()
        with (patch("auth.Owner", return_value=self.owner), patch("auth.secret", return_value=self.sample) as prompt,
              patch("main.Agent") as agent, patch("main.Memory") as memory,
              patch("builtins.input", side_effect=["I'm learning Java", "/lock", "exit"])):
            memory.return_value.recall.return_value = None
            main.main()
            self.assertEqual(prompt.call_count, 2)
            self.assertEqual(agent.call_count, 2)
            memory.return_value.remember.assert_not_called()

    def test_tamper_blocks_access(self):
        self.enroll()
        self.path.write_bytes(self.path.read_bytes()[:-1])
        with (patch("auth.Owner", return_value=self.owner), patch("main.Memory") as memory,
              self.assertRaises(SystemExit)):
            main.main()
        memory.assert_not_called()

    def test_noninteractive_input_never_reads_password(self):
        with patch("auth.sys.stdin.isatty", return_value=False), patch("auth.getpass.getpass") as prompt:
            with self.assertRaises(auth.LoginError):
                auth.secret("passphrase")
            prompt.assert_not_called()
