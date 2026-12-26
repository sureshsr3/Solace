import io
import tempfile
import unittest
from concurrent.futures import CancelledError
from pathlib import Path
from unittest.mock import patch

import error_tracking as errors
import security_audit as audit
from permissions import authorize_command
from vault import unseal


class TestErrors(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / "audit.db"
        self.enterContext(patch.object(audit, "_path", None))
        self.enterContext(patch.object(audit, "_run", None))
        audit.start(self.path)

    def test_encrypted_categories_and_references(self):
        private = type("SensitiveClass", (Exception,), {})
        text = errors.message("terminal", private("private path"))
        self.assertIn("#1", text)
        self.assertNotIn("private", text)
        audit.record("login", "success")
        errors.capture("worker", TimeoutError("private prompt"))
        audit.start(self.path)
        result = errors.report()
        self.assertIn("timeout 1", result)
        self.assertIn("terminal | unexpected", result)
        self.assertNotIn("login", result)
        self.assertLess(result.index("#3"), result.index("#1"))
        raw = unseal(self.path.read_bytes(), "audit")
        self.assertNotIn(b"private", raw)
        self.assertNotIn(b"SensitiveClass", raw)

    def test_failed_write(self):
        self.path.write_bytes(b"invalid")
        with patch("sys.stderr", new_callable=io.StringIO) as warning:
            result = errors.message("memory", PermissionError("private"))
        self.assertNotIn("private", result + warning.getvalue())
        self.assertNotIn("#", result)
        self.assertIn("unavailable", errors.report())
        self.assertEqual(self.path.read_bytes(), b"invalid")

    def test_cancel_and_retention(self):
        self.assertIsNone(authorize_command("/errors", ""))
        self.assertTrue(authorize_command("/errors", "extra"))
        audit.record("session", "opened")
        errors.capture("worker", CancelledError())
        self.assertIn("No tracked errors", errors.report())
        for _ in range(22):
            errors.capture("stream", ConnectionError())
        self.assertIn("connection 20", errors.report())
