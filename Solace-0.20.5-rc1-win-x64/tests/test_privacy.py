import io
import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from google.genai import types
import main
from document_rag import DocumentIndex
from llm_provider import GeminiProvider
from memory import Memory
from memory_extraction import propose
from privacy import PrivacyError, PrivacyLogFilter, sensitive
from router import RequestRouter
from tools import execute_tool
from web_search import web_search


class TestPrivacy(unittest.TestCase):
    def test_terminal_never_echoes_blocked_values(self):
        lines = ["/remember contact=demo@example.invalid", "Look up demo@example.invalid",
                 "/permissions", "exit"]
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(main, "Memory", return_value=Memory(Path(folder) / "test.db")) as db,
            patch.object(main, "Agent") as agent,
            patch("main.terminal_input", side_effect=lines),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            main.run_assistant()
            self.assertNotIn("demo@example.invalid", output.getvalue())
            self.assertEqual(output.getvalue().count("Privacy filter blocked"), 2)
            self.assertEqual(db.return_value.list_keys(), [])
            agent.return_value.run.assert_not_called()

    def test_private_examples(self):
        for text in (
            "name@example.invalid", "name%40example.invalid", "My password is demo",
            "api_key=example", "Bearer examplevalue", "-----BEGIN PRIVATE KEY-----",
            "000-12-3456", "4111 1111 1111 1111", "(202) 555-0199", "+442079460000",
            "postgres://demo:demo@localhost", "verification code 654321",
            "secret: hidden", "token=private", "a\u200bb@example.invalid",
        ):
            with self.subTest(text=text):
                self.assertTrue(sensitive(text))

    def test_configured_key(self):
        with patch.dict("os.environ", GEMINI_API_KEY="synthetic-example"):
            self.assertTrue(sensitive("prefix synthetic-example suffix"))

    def test_structured_field_normalization(self):
        client = Mock()
        provider = GeminiProvider("dummy", "mock", client)
        for label in (" api_key ", "ｐａｓｓｗｏｒｄ", "access\u2060_token", "client%5Fsecret"):
            with self.assertRaises(PrivacyError):
                provider.generate([{"result": {label: "example"}}], None)
        client.models.generate_content.assert_not_called()

    def test_ordinary_text(self):
        for text in ("How do I reset a password?", "Explain API keys", "Python 3.12",
                     "What is the time?", "What is my favorite language?"):
            self.assertFalse(sensitive(text))

    def test_router_does_not_send(self):
        agent = Mock()
        router = RequestRouter(agent)
        self.assertIn("Privacy filter", router.run("Email name@example.invalid"))
        agent.run.assert_not_called()
        self.assertEqual(router.stats["cloud"], 0)

    def test_nested_gemini_messages(self):
        client = Mock()
        provider = GeminiProvider("dummy", "mock", client)
        part = types.Part.from_function_response(
            name="list_files", response={"result": ["name@example.invalid.txt"]})
        for contents in ([types.Content(role="user", parts=[part])],
                         [types.Content(role="user", parts=[
                             types.Part.from_text(text="password=example")]), "hello"],
                         [{"args": {"api_key": "example"}}]):
            with self.assertRaises(PrivacyError):
                provider.generate(contents, None)
        client.models.generate_content.assert_not_called()
        self.assertEqual(provider.requests, 0)

    def test_search_blocked_before_prompt_and_backend(self):
        query = "look up name@example.invalid"
        with patch("web_search.DDGS") as backend, patch("permissions.terminal_input") as ask:
            result = execute_tool("web_search", {"query": query})
            self.assertIn("Privacy filter", result["error"])
            self.assertNotIn(query, result["error"])
            with self.assertRaises(PrivacyError):
                web_search(query)
            ask.assert_not_called()
            backend.assert_not_called()

    def test_block_writes_and_suggestions(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = Memory(Path(directory) / "test.db")
            memory.remember("project", "Atlas")
            for key, value in [("project", "name@example.invalid"), ("db_password", "demo")]:
                with self.assertRaises(PrivacyError):
                    memory.remember(key, value)
            self.assertEqual(memory.recall("project"), "Atlas")
            self.assertEqual(memory.list_keys(), ["project"])
            with self.assertRaises(PrivacyError):
                propose("My name is (202) 555-0199", memory)

    def test_scan_document_before_embedding_or_storage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            embedder = Mock()
            docs = DocumentIndex(root, root / "docs.db", embedder)
            (root / "private.txt").write_text("public " * 300 + "api_key=demo")
            with self.assertRaises(PrivacyError):
                docs.index("private.txt")
            embedder.embed.assert_not_called()
            self.assertNotIn("private.txt", docs.command("/docs", Mock()))

    def test_log_suppresses_values_and_tracebacks(self):
        output = io.StringIO()
        handler = logging.StreamHandler(output)
        handler.addFilter(PrivacyLogFilter())
        logger = logging.Logger("test")
        logger.addHandler(handler)
        logger.info("Routine event")
        logger.warning("Search %s", "name@example.invalid")
        try:
            raise ValueError("private detail")
        except ValueError:
            logger.exception("failure")
        self.assertIn("Routine event", output.getvalue())
        self.assertNotIn("example.invalid", output.getvalue())
        self.assertNotIn("private detail", output.getvalue())
