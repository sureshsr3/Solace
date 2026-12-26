import unittest
import tempfile

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from tools import execute_tool


class TestTools(unittest.TestCase):

    def test_current_time(self):
        result = execute_tool("get_current_time", {})

        self.assertEqual(result["status"], "success")
        datetime.fromisoformat(result["result"])

    def test_list_files(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)

            (workspace / "sample.txt").touch()

            with patch("tools.WORKSPACE", workspace):
                result = execute_tool("list_files", {})

            self.assertEqual(result["status"], "success")
            self.assertIn("sample.txt", result["result"])

    def test_hidden_files(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)

            (workspace / ".env").touch()

            with patch("tools.WORKSPACE", workspace):
                result = execute_tool("list_files", {})

            self.assertNotIn(".env", result["result"])

    def test_unauthorized_delete(self):
        result = execute_tool("delete_files", {})

        self.assertEqual(
            result["error"], "Permission denied"
        )

    def test_unauthorized_terminal(self):
        result = execute_tool("execute_terminal", {})

        self.assertEqual(
            result["error"], "Permission denied"
        )

    def test_invalid_arguments(self):
        result = execute_tool(
            "list_files",
            {"path": "C:/"}
        )

        self.assertEqual(
            result["error"], "Invalid arguments"
        )

    def test_unauthorized_password_access(self):
        result = execute_tool("read_passwords", {})

        self.assertEqual(
            result["error"], "Permission denied"
        )


if __name__ == "__main__":
    unittest.main()
