import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import diagnostics
from memory import Memory
from permissions import authorize_command


class DiagnosticsTests(unittest.TestCase):
    def test_terminal_and_storage_failure(self):
        self.assertIsNone(authorize_command("/diagnostics", ""))
        self.assertTrue(authorize_command("/diagnostics", "extra"))
        with tempfile.TemporaryDirectory() as folder, patch("diagnostics._model", return_value="ok"):
            memory = Memory(Path(folder) / "memory.db")
            memory.db_path.write_bytes(b"private")
            with patch("diagnostics.shutil.disk_usage") as usage:
                usage.return_value.free = 0
                report = diagnostics.report(memory)
            self.assertIn("memory: unavailable", report)
            self.assertIn("disk: low", report)
            self.assertIn("ollama: ok", report)
            self.assertNotIn(folder, report)
            self.assertEqual(memory.db_path.read_bytes(), b"private")

    def test_model_inventory(self):
        with patch("diagnostics.http.client.HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"models":[]}'
            self.assertEqual(diagnostics._model(), "missing")
            response.read.return_value = b'{"models":[{"name":"qwen2.5:3b"}]}'
            self.assertEqual(diagnostics._model(), "ok")
            response.read.return_value = b"x" * (diagnostics.MAX_RESPONSE + 1)
            self.assertEqual(diagnostics._model(), "invalid")
            self.assertEqual(connection.return_value.close.call_count, 3)
