import io
import unittest
from unittest.mock import Mock, patch

import main
import permissions
from agent import TOOLS
from router import RequestRouter
from tools import ALLOWED_TOOLS, execute_tool


class TestPermissions(unittest.TestCase):
    def test_declarations_and_handlers_match_policy(self):
        declared = {fn.name for fn in TOOLS.function_declarations}
        self.assertEqual(declared, set(permissions.TOOLS))
        self.assertEqual(declared, set(ALLOWED_TOOLS))

    def test_registration_does_not_grant_access(self):
        handler = Mock()
        with patch.dict(ALLOWED_TOOLS, {"extra": handler, "/remember": handler}):
            for name in ("extra", "/remember", "forget", "index", None, []):
                self.assertEqual(execute_tool(name, {}), {"error": "Permission denied"})
        handler.assert_not_called()

    def test_invalid_request_never_prompts(self):
        with patch("permissions.terminal_input") as ask:
            for args in ([], {}, {"query": " "}, {"query": "a" * 501},
                         {"query": "a\nb"}, {"query": "ok", "approved": True}):
                self.assertEqual(execute_tool("web_search", args)["error"], "Invalid arguments")
            ask.assert_not_called()

    def test_consent_is_per_search(self):
        search = Mock(return_value=[])
        with patch.dict(ALLOWED_TOOLS, web_search=search), patch(
            "permissions.terminal_input", side_effect=["yes", "n", "", EOFError(), KeyboardInterrupt()]
        ):
            args = {"query": "weather"}
            self.assertEqual(execute_tool("web_search", args)["status"], "success")
            for _ in range(4):
                self.assertEqual(execute_tool("web_search", args)["error"], "Search denied by user")
        search.assert_called_once_with(query="weather")

    def test_execute_only_reviewed_query(self):
        args = {"query": "first"}
        search = Mock()
        def approve(prompt):
            args["query"] = "second"
            return "y"
        with patch.dict(ALLOWED_TOOLS, web_search=search), patch("permissions.terminal_input", approve):
            execute_tool("web_search", args)
        search.assert_called_once_with(query="first")

    def test_denied_and_unknown_routes_never_reach_cloud(self):
        router = RequestRouter(Mock())
        self.assertEqual(router.run("/unknown private"), "Permission denied")
        self.assertEqual(router.run("/ask-memory private"), "Permission denied")
        with patch.object(permissions, "ROUTES", {"cloud": permissions.Decision.DENY}):
            self.assertEqual(router.run("Explain gravity"), "Permission denied")
            self.assertEqual(router.run("time"), "Permission denied")
        router.agent.run.assert_not_called()

    def test_cli_rejects_unknown_and_incomplete_commands_locally(self):
        lines = ["/permissions", "/unknown private text", "/docs extra", "/local", "/ask-memory", "exit"]
        with (
            patch.object(main, "Agent") as agent,
            patch.object(main, "Memory"),
            patch.object(main, "DocumentIndex") as docs,
            patch("main.terminal_input", side_effect=lines),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            main.run_assistant()
            agent.return_value.run.assert_not_called()
            docs.assert_not_called()
            self.assertIn("web_search: confirm each time", output.getvalue())
            self.assertIn("Unknown command", output.getvalue())
            self.assertNotIn("private text", output.getvalue())
