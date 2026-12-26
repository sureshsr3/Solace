import unittest
import tempfile

from pathlib import Path
from memory import Memory


class TestMemory(unittest.TestCase):

    def setUp(self):

        self.directory = tempfile.TemporaryDirectory()

        self.db_path = (
            Path(self.directory.name) / "test.db"
        )

        self.memory = Memory(self.db_path)


    def tearDown(self):
        self.directory.cleanup()


    def test_remember(self):

        self.memory.remember("language", "Python")

        self.assertEqual(
            self.memory.recall("language"),
            "Python"
        )


    def test_update(self):

        self.memory.remember("language", "Python")
        self.memory.remember("language", "Java")

        self.assertEqual(
            self.memory.recall("language"),
            "Java"
        )


    def test_persistence(self):

        self.memory.remember("project", "AI Assistant")

        new_memory = Memory(self.db_path)

        self.assertEqual(
            new_memory.recall("project"),
            "AI Assistant"
        )


    def test_forget(self):

        self.memory.remember("language", "Python")

        self.assertTrue(
            self.memory.forget("language")
        )

        self.assertIsNone(
            self.memory.recall("language")
        )


    def test_missing_memory(self):

        self.assertIsNone(
            self.memory.recall("unknown")
        )


    def test_sql_injection(self):

        malicious = "'; DROP TABLE memories; --"

        self.memory.remember("test", malicious)

        self.assertEqual(
            self.memory.recall("test"),
            malicious
        )


    def test_list_keys(self):

        self.memory.remember("language", "Python")

        self.assertIn(
            "language",
            self.memory.list_keys()
        )


if __name__ == "__main__":
    unittest.main()