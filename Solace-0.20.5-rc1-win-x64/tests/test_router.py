import unittest
from unittest.mock import Mock, patch

from router import RequestRouter
from semantic_memory import SemanticMemory


class TestAutomaticMemory(unittest.TestCase):
    def setUp(self):
        records = {"favorite_language": "Python", "preferred_editor": "VS Code",
                   "current_project": "Personal AI Assistant"}
        memory = Mock()
        memory.list_keys.return_value = list(records)
        memory.recall.side_effect = records.get
        self.semantic = SemanticMemory(memory, Mock())
        self.semantic.embedder.embed.side_effect = RuntimeError("offline")
        self.router = RequestRouter(Mock(), self.semantic)
        self.router.local = Mock()

    def test_personal_questions_use_filtered_context(self):
        for question, expected in [
            ("Which programming language do I prefer?", "Python"),
            ("Which IDE do I normally use?", "VS Code"),
            ("What project am I working on?", "Personal AI Assistant"),
            ("What is my IDE?", "VS Code"),
            ("What should I learn for my current project?", "Personal AI Assistant"),
        ]:
            with self.subTest(question=question):
                self.router.local.generate.reset_mock()
                self.router.run(question)
                self.router.local.generate.assert_called_once()
                prompt = self.router.local.generate.call_args.args[0]
                self.assertIn(expected, prompt)
                self.assertIn(question, prompt)
        self.router.agent.run.assert_not_called()
        self.assertEqual(self.router.get_stats()["memory"], 5)

    def test_exact_key_needs_no_model(self):
        self.assertIn("Python", self.router.run("What is my favorite language?"))
        self.semantic.embedder.embed.assert_not_called()
        self.router.local.generate.assert_not_called()
        self.router.agent.run.assert_not_called()

    def test_unknown_preference_stays_local(self):
        self.assertIn("No relevant", self.router.run("What is my favorite food?"))
        self.router.local.generate.assert_not_called()
        self.router.agent.run.assert_not_called()

    def test_generation_failure_stays_local(self):
        self.router.local.generate.side_effect = RuntimeError()
        self.assertIn("unavailable", self.router.run("Which IDE do I use?"))
        self.router.agent.run.assert_not_called()

    def test_explicit_routes_take_priority(self):
        self.router.run("/local What is my favorite language?")
        self.router.local.generate.assert_called_once_with("What is my favorite language?")
        self.assertEqual(self.router.classify("List my files"), "files")
        self.assertEqual(self.router.classify("What time is it?"), "time")
        self.router.run("/ask-memory Python")
        self.assertIn("favorite language: Python", self.router.local.generate.call_args.args[0])
        self.router.agent.run.assert_not_called()

    def test_general_questions_skip_memory(self):
        for question in ["How do I use Python?", "Explain neural networks", "Find AI news"]:
            self.router.run(question)
            self.router.agent.run.assert_called_with(question)
        self.semantic.memory.list_keys.assert_not_called()


class TestRouter(unittest.TestCase):

    def setUp(self):
        self.agent = Mock()
        self.router = RequestRouter(self.agent)

    def test_time_routing(self):
        self.assertEqual(
            self.router.classify("What time is it?"),
            "time"
        )

    def test_file_routing(self):
        self.assertEqual(
            self.router.classify("List files"),
            "files"
        )

    def test_local_routing(self):
        self.assertEqual(
            self.router.classify(
                "/local Explain Python"
            ),
            "local"
        )

    def test_cloud_routing(self):
        self.assertEqual(
            self.router.classify(
                "Find the latest AI news"
            ),
            "cloud"
        )

    def test_local_failure_no_cloud_fallback(self):

        with patch.object(
            self.router.local,
            "generate",
            side_effect=RuntimeError()
        ):
            self.router.run("/local private question")

        self.agent.run.assert_not_called()

    def test_python_without_cloud(self):

        self.router.run("What time is it?")

        self.agent.run.assert_not_called()

        self.assertEqual(
            self.router.stats["python"], 1
        )


if __name__ == "__main__":
    unittest.main()
