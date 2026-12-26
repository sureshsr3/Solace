import io
import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import main
from agent import Agent
from background import Tasks
from document_rag import DocumentIndex
from embedding_provider import EmbeddingProvider
from local_provider import LocalProvider
from memory import Memory
from semantic_memory import SemanticMemory
from session_cache import SessionCache, using_cache, cached


class TestSessionCache(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.cache = SessionCache(clock=lambda: self.now)
        self.enterContext(using_cache(self.cache))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_expiration_model_separation_and_scope(self):
        local = LocalProvider()
        local._request = Mock(side_effect=["a", "b", "c", "d"])
        self.assertEqual(local.generate("Explain Python"), "a")
        self.now = 299
        self.assertEqual(local.generate("Explain Python"), "a")
        self.now = 300
        self.assertEqual(local.generate("Explain Python"), "b")
        local.model = "different"
        self.assertEqual(local.generate("Explain Python"), "c")
        with using_cache(SessionCache()):
            self.assertEqual(local.generate("Explain Python"), "d")

    def test_lru_and_size_limit(self):
        small = SessionCache(limit=2, max_bytes=15)
        with using_cache(small):
            for key in "abacb":
                cached("local", key, lambda: key)
            self.assertEqual(small.hits["local"], 1)
            self.assertEqual(small.evictions, 2)
            cached("local", "big", lambda: "x" * 20)
            self.assertLessEqual(small.size, 15)
            self.assertEqual(len(small.entries), 2)

    def test_sensitive_dynamic_and_failed_responses_bypass(self):
        local = LocalProvider()
        local._request = Mock(return_value="ordinary")
        for question in ("test@example.invalid", "latest news", "pick a random word"):
            local.generate(question)
            local.generate(question)
        self.assertEqual(local._request.call_count, 6)
        local._request.side_effect = [RuntimeError("down"), "", "test@example.invalid", "safe"]
        with self.assertRaises(RuntimeError):
            local.generate("hello")
        self.assertEqual(local.generate("hello"), "")
        self.assertIn("@", local.generate("hello"))
        self.assertFalse(self.cache.entries)
        self.assertEqual(local.generate("hello"), "safe")

    def test_vectors_copy_and_expiration(self):
        embed = EmbeddingProvider()
        embed._request = Mock(return_value=[[1.0, 2.0]])
        embed.embed(["sample"])[0][0] = 8
        self.assertEqual(embed.embed(["sample"]), [[1.0, 2.0]])
        self.now = 1800
        embed.embed(["sample"])
        self.assertEqual(embed._request.call_count, 2)

    def test_memory_change_and_clear_recompute_embeddings(self):
        memory = Memory(self.root / "memory.db")
        memory.remember("language", "Python")
        embed = EmbeddingProvider()
        embed._request = Mock(return_value=[[1, 0]])
        semantic = SemanticMemory(memory, embed)
        local = LocalProvider()
        local._request = Mock(side_effect=["Python", "Rust", "Rust again"])
        for _ in range(2):
            self.assertEqual(semantic.ask_local("language", local), "Python")
        self.assertEqual(embed._request.call_count, 2)
        memory.remember("language", "Rust")
        self.assertFalse(self.cache.entries)
        self.assertEqual(semantic.ask_local("language", local), "Rust")
        self.cache.clear()
        self.assertEqual(semantic.ask_local("language", local), "Rust again")
        self.assertEqual(embed._request.call_count, 6)
        memory.forget("language")
        self.assertFalse(self.cache.entries)

    def test_documents_checked_before_reuse(self):
        source = self.root / "notes.md"
        source.write_text("Orchard opens in June")
        embed = Mock()
        embed.embed.return_value = [[1, 0]]
        docs = DocumentIndex(self.root, self.root / "docs.db", embed)
        docs.index(source.name)
        local = LocalProvider()
        local._request = Mock(side_effect=["June", "April"])
        for _ in range(2):
            self.assertIn("June", docs.command("/ask-docs Orchard", local))
        source.write_text("Orchard opens in April")
        self.assertIn("No relevant", docs.command("/ask-docs Orchard", local))
        docs.index(source.name)
        self.assertIn("April", docs.command("/ask-docs Orchard", local))
        docs.unindex(source.name)
        self.assertFalse(self.cache.entries)

    def test_two_workers_and_foreground_share_one_call(self):
        started, release = Event(), Event()
        tasks = Tasks(Mock())
        self.addCleanup(tasks.close)
        self.addCleanup(release.set)
        def waiting(payload):
            started.set()
            release.wait(4)
            return "shared"
        with patch.object(LocalProvider, "_request", side_effect=waiting) as request:
            tasks.command("/async", "/local hello")
            self.assertTrue(started.wait(2))
            tasks.command("/async", "/local hello")
            release.set()
            for job in tasks.jobs.values():
                self.assertEqual(job.future.result(3), "shared")
            self.assertEqual(LocalProvider().generate("hello"), "shared")
            request.assert_called_once()

    def test_clear_revokes_pending_writer(self):
        started, release = Event(), Event()
        tasks = Tasks(Mock())
        self.addCleanup(tasks.close)
        self.addCleanup(release.set)
        def slow(payload):
            started.set()
            release.wait(3)
            return "late"
        with patch.object(LocalProvider, "_request", side_effect=slow):
            tasks.command("/async", "/local hello")
            self.assertTrue(started.wait(2))
            self.cache.clear()
            release.set()
            self.assertEqual(tasks.jobs["1"].future.result(3), "late")
        self.assertFalse(self.cache.entries)

    def test_scheduled_jobs_use_fresh_answers(self):
        tasks = Tasks(Mock(), clock=lambda: self.now)
        tasks.resume(self.root / "tasks.db")
        self.addCleanup(tasks.close)
        with patch.object(LocalProvider, "_request", side_effect=["first", "next"]):
            self.assertEqual(LocalProvider().generate("hello"), "first")
            tasks.command("/schedule", "in 1m /local hello")
            self.now = 60
            tasks._wake()
            self.assertEqual(tasks.jobs["p1"].future.result(3), "next")

    def test_summary_reuse_still_runs_planning_and_tools(self):
        with patch.dict("os.environ", GEMINI_API_KEY="dummy", GEMINI_MODEL="example"), patch("agent.GeminiProvider"):
            agent = Agent()
        plan = SimpleNamespace(candidates=[SimpleNamespace(content="plan")],
                               function_calls=[SimpleNamespace(name="list_files", args={})])
        def summary(text):
            return SimpleNamespace(function_calls=[], text=text)
        agent.provider.generate.side_effect = [plan, summary("one"), plan, plan, summary("two")]
        with patch("agent.execute_tool") as tool:
            tool.return_value = {"status": "success", "result": ["one.md"]}
            for _ in range(2):
                self.assertEqual(agent.run("List workspace"), "one")
            tool.return_value = {"status": "success", "result": ["two.md"]}
            self.assertEqual(agent.run("List workspace"), "two")
            self.assertEqual(tool.call_count, 3)
            self.assertEqual(agent.provider.generate.call_count, 5)

    def test_terminal_controls_and_lock(self):
        lines = ["/local hello", "/local hello", "/cache", "/clear-cache", "/local hello", main.Locked()]
        session = SessionCache()
        with (patch("main.Agent"), patch("main.Memory"),
              patch("main.SessionCache", return_value=session),
              patch.object(LocalProvider, "_request", return_value="sample") as generate,
              patch("main.terminal_input", side_effect=lines),
              patch("sys.stdout", new_callable=io.StringIO) as output, self.assertRaises(main.Locked)):
            main.run_assistant()
        self.assertEqual(generate.call_count, 2)
        self.assertIn("local: 1 hits", output.getvalue())
        self.assertTrue(session.closed)
        self.assertFalse(session.entries)
