import unittest

from unittest.mock import Mock

from embedding_provider import cosine_similarity
from semantic_memory import SemanticMemory


class TestSemanticMemory(unittest.TestCase):

    def setUp(self):

        self.records = {
            "language": "Python",
            "fitness": "Weight training"
        }

        self.memory = Mock()

        self.memory.list_keys.side_effect = (
            lambda: list(self.records)
        )

        self.memory.recall.side_effect = (
            lambda key: self.records.get(key)
        )

        self.embedder = Mock()
        self.embedder.embed.side_effect = (
            self.fake_embeddings
        )

        self.semantic = SemanticMemory(
            self.memory,
            self.embedder
        )

    def fake_embeddings(self, texts):

        vectors = []

        for text in texts:

            if "language" in text or "coding" in text:
                vectors.append([1.0, 0.0, 0.0])

            elif "fitness" in text:
                vectors.append([0.0, 1.0, 0.0])

            else:
                vectors.append([0.0, 0.0, 1.0])

        return vectors

    def test_identical_vectors(self):

        self.assertAlmostEqual(
            cosine_similarity([1, 2], [1, 2]),
            1.0
        )

    def test_orthogonal_vectors(self):

        self.assertEqual(
            cosine_similarity([1, 0], [0, 1]),
            0.0
        )

    def test_dimension_mismatch(self):

        with self.assertRaises(ValueError):
            cosine_similarity([1, 2], [1])

    def test_semantic_ranking(self):

        results = self.semantic.retrieve(
            "coding"
        )

        self.assertEqual(
            results[0]["key"],
            "language"
        )

    def test_embedding_cache(self):

        self.semantic.retrieve("coding")

        self.embedder.embed.reset_mock()

        self.semantic.retrieve("coding")

        # Only the query needs embedding again
        self.embedder.embed.assert_called_once_with(
            ["search_query: coding"]
        )

    def test_deleted_memory(self):

        self.semantic.retrieve("coding")

        del self.records["language"]

        self.semantic.retrieve("coding")

        self.assertNotIn(
            "language",
            self.semantic.cache
        )

    def test_updated_memory(self):

        self.semantic.retrieve("coding")

        self.records["language"] = "Java"

        self.semantic.retrieve("coding")

        self.assertEqual(
            self.semantic.cache["language"]["text"],
            "language: Java"
        )

    def test_irrelevant_query(self):

        results = self.semantic.retrieve(
            "astronomy"
        )

        self.assertEqual(results, [])

    def test_hybrid_corrects_close_semantic_ranking(self):
        self.records = {"preferred_editor": "VS Code", "favorite_language": "Python"}
        self.semantic._semantic_scores = Mock(return_value={
            "preferred_editor": 0.730, "favorite_language": 0.713
        })
        query = "Which coding language do I prefer?"
        self.assertEqual(self.semantic.retrieve(query)[0]["key"], "preferred_editor")
        result = self.semantic.retrieve(query, limit=1, hybrid=True)
        self.assertEqual([item["key"] for item in result], ["favorite_language"])
        self.assertAlmostEqual(result[0]["score"], 0.7 * 0.713 + 0.3 * 0.5)
        local = Mock()
        self.semantic.ask_local(query, local)
        prompt = local.generate.call_args.args[0]
        self.assertIn("Python", prompt)
        self.assertNotIn("VS Code", prompt)

    def test_weak_matches_skip_generation(self):
        self.records = {"favorite_language": "Python", "preferred_editor": "VS Code"}
        self.semantic._semantic_scores = Mock(return_value={
            "favorite_language": 0.70, "preferred_editor": 0.61
        })
        local = Mock()
        answer = self.semantic.ask_local("What is my favorite food?", local)
        self.assertEqual(answer, "No relevant saved memories found.")
        local.generate.assert_not_called()

    def test_semantic_only_boundary_and_raw_search(self):
        self.semantic._semantic_scores = Mock(return_value={
            "language": 0.759, "fitness": 0.76
        })
        self.assertEqual(len(self.semantic.retrieve("exercise")), 2)
        hits = self.semantic.retrieve("exercise", hybrid=True)
        self.assertEqual([hit["key"] for hit in hits], ["fitness"])

    def test_filter_before_limit(self):
        self.records = {"favorite_language": "Python", "preferred_editor": "VS Code"}
        self.semantic._semantic_scores = Mock(return_value={
            "favorite_language": 0.7, "preferred_editor": 0.1
        })
        hits = self.semantic.retrieve("favorite IDE", hybrid=True, limit=1)
        self.assertEqual([hit["key"] for hit in hits], ["preferred_editor"])

    def test_offline_generic_keyword_is_insufficient(self):
        self.records = {"favorite_language": "Python"}
        self.embedder.embed.side_effect = RuntimeError("offline")
        self.assertEqual(self.semantic.retrieve("favorite food", hybrid=True), [])

    def test_hybrid_keeps_semantic_and_value_only_hits(self):
        results = self.semantic.retrieve("coding training", hybrid=True)
        self.assertEqual([item["key"] for item in results], ["language", "fitness"])
        self.assertEqual(self.semantic.retrieve("astronomy", hybrid=True), [])

    def test_rerank_promotes_exact_field_before_limit_and_prompt(self):
        self.records = {
            "notes": "current project", "previous_project": "Old app",
            "project": "Other app", "current_project": "Assistant"
        }
        self.semantic._semantic_scores = Mock(return_value={
            "notes": 0.95, "previous_project": 0.91,
            "project": 0.90, "current_project": 0.52
        })
        query = "What is my current project?"
        results = self.semantic.retrieve(query, hybrid=True)
        self.assertEqual(results[0]["key"], "current_project")
        self.assertLess(results[0]["score"], results[1]["score"])
        self.assertGreater(results[0]["rank_score"], results[1]["rank_score"])
        local = Mock()
        self.semantic.ask_local(query, local)
        prompt = local.generate.call_args.args[0]
        self.assertLess(prompt.index("Assistant"), prompt.index("Other app"))

    def test_offline_aliases_and_preference_disambiguation(self):
        self.records = {
            "preferred_editor": "VS Code", "favorite_language": "Python",
            "spoken_language": "English", "operating_system": "Windows"
        }
        self.embedder.embed.side_effect = RuntimeError("offline")
        for query, key in [
            ("Which IDE do I normally use?", "preferred_editor"),
            ("Which coding language do I prefer?", "favorite_language"),
            ("What is my OS?", "operating_system")
        ]:
            with self.subTest(query=query):
                result = self.semantic.retrieve(query, limit=1, hybrid=True)
                self.assertEqual(result[0]["key"], key)
        self.assertEqual(self.semantic.retrieve("Which sport do I prefer?", hybrid=True), [])

    def test_rare_field_terms_break_equal_hybrid_scores(self):
        self.records = {"home_address": "A", "work_address": "B", "work_phone": "C"}
        self.semantic._semantic_scores = Mock(return_value=dict.fromkeys(self.records, 0.6))
        results = self.semantic.retrieve("home work", hybrid=True)
        self.assertEqual(results[0]["score"], results[1]["score"])
        self.assertGreater(results[0]["field_score"], results[1]["field_score"])
        self.assertEqual(results[0]["key"], "home_address")

    def test_hybrid_offline(self):
        self.embedder.embed.side_effect = RuntimeError("Model unavailable")
        result = self.semantic.retrieve("Python", hybrid=True)
        self.assertEqual(result[0]["key"], "language")
        self.assertIsNone(result[0]["semantic_score"])
        local = Mock()
        self.semantic.ask_local("Python", local)
        self.assertIn("language: Python", local.generate.call_args.args[0])

    def test_retrieval_error_never_sends_unfiltered_context(self):
        self.semantic.retrieve = Mock(side_effect=RuntimeError("Retrieval failed"))

        local = Mock()

        result = self.semantic.ask_local(
            "coding", local
        )

        self.assertEqual(result, "Memory retrieval unavailable.")
        local.generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
