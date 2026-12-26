import unittest
import tempfile

from pathlib import Path
from unittest.mock import Mock

from memory import Memory
from memory_retrieval import MemoryRetriever


class TestMemoryRetrieval(unittest.TestCase):

    def setUp(self):

        self.directory = tempfile.TemporaryDirectory()

        self.memory = Memory(
            Path(self.directory.name) / "test.db"
        )

        self.memory.remember(
            "favorite_language", "Python"
        )

        self.memory.remember(
            "current_project", "Personal AI Assistant"
        )

        self.retriever = MemoryRetriever(self.memory)

    def tearDown(self):
        self.directory.cleanup()

    def test_keyword_retrieval(self):

        results = self.retriever.retrieve(
            "favorite programming language"
        )

        self.assertEqual(
            results[0]["value"], "Python"
        )

    def test_natural_language_recall(self):

        answer = self.retriever.answer_directly(
            "What is my favorite programming language?"
        )

        self.assertIn("Python", answer)

    def test_project_recall(self):

        answer = self.retriever.answer_directly(
            "What is my current project?"
        )

        self.assertIn("Personal AI Assistant", answer)

    def test_unknown_memory(self):

        answer = self.retriever.answer_directly(
            "What is my favorite movie?"
        )

        self.assertIn(
            "matching saved memory", answer
        )

    def test_normal_question(self):

        answer = self.retriever.answer_directly(
            "Explain neural networks"
        )

        self.assertIsNone(answer)

    def test_local_rag(self):

        local = Mock()
        local.generate.return_value = "Use Python."

        answer = self.retriever.ask_local(
            "What should I learn for my current project?",
            local
        )

        self.assertEqual(answer, "Use Python.")

        prompt = local.generate.call_args.args[0]

        self.assertIn("Personal AI Assistant", prompt)
        self.assertNotIn("favorite_language", prompt)

    def test_no_relevant_memory(self):

        local = Mock()

        self.retriever.ask_local(
            "astronomy", local
        )

        local.generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()