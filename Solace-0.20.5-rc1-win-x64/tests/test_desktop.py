import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import auth
import desktop
import main
import permissions
import security_audit as audit
from background import Tasks
from job_context import JobContext, current_job
from tools import execute_tool


class TestDesktop(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(audit, "_path", None))
        self.enterContext(patch.object(audit, "_run", None))
        audit.start(self.folder / "audit.db")
        self.enterContext(patch("sys.stdin.isatty", return_value=True))
        self.enterContext(patch("sys.stdout.isatty", return_value=True))
        self.owner = Mock()
        self.owner._load.return_value = {"salt":"version"}
        self.launch = self.enterContext(patch("desktop.win32process.CreateProcess"))
        self.process, self.thread = Mock(), Mock()
        self.launch.return_value = self.process, self.thread, 1, 2
        self.ask = self.enterContext(patch("builtins.input", return_value="y"))

    def test_catalog(self):
        self.assertEqual(set(permissions.DESKTOP), set(desktop.APPLICATIONS))
        self.assertTrue(set(desktop.APPLICATIONS) <= audit.TARGETS)
        listing = desktop.command("/apps")
        for key in desktop.APPLICATIONS:
            self.assertIn(key, listing)
            self.assertIn("/open " + key, permissions.describe())
        self.launch.assert_not_called()
        self.ask.assert_not_called()

    def test_launch_confirmed_absolute_no_arguments(self):
        with auth.session((self.owner, "version")), patch.dict(os.environ, GEMINI_API_KEY="sensitive"):
            result = desktop.command("/open", "Calculator")
        self.assertIn("requested", result)
        self.launch.assert_called_once()
        app, line, _, _, inherit, _, env, cwd, _ = self.launch.call_args.args
        self.assertEqual(Path(app), Path(desktop.win32api.GetSystemDirectory()) / "calc.exe")
        self.assertEqual(line, f'"{app}"')
        self.assertEqual(Path(cwd), Path(app).parent)
        self.assertFalse(inherit)
        self.assertNotIn("GEMINI_API_KEY", env)
        self.assertIn(app, self.ask.call_args.args[0])
        self.process.Close.assert_called_once()
        self.thread.Close.assert_called_once()
        events = [tuple(row[3:]) for row in audit.recent()]
        self.assertIn(("desktop.permission", "allowed", "calculator"), events)
        self.assertIn(("desktop.execution", "success", "calculator"), events)

    def test_untrusted_arguments_never_prompt_or_reach_audit(self):
        for argument in ("", "calc.exe", "notepad private.txt", "../notepad",
                         "notepad & calculator", "notepad\nY", "C:\\Windows\\notepad.exe",
                         "shell:appsFolder", "https://example.org", "notepad --approved"):
            desktop.command("/open", argument)
        self.assertNotIn("private.txt", audit.report())
        self.ask.assert_not_called()
        self.launch.assert_not_called()

    def test_each_action_needs_new_consent(self):
        self.ask.side_effect = ["yes", "no", "", "yes always", EOFError(), KeyboardInterrupt()]
        with auth.session((self.owner, "version")):
            for _ in range(6):
                desktop.command("/open", "notepad")
        self.assertEqual(self.ask.call_count, 6)
        self.launch.assert_called_once()

    def test_missing_and_revoked_sessions(self):
        with self.assertRaises(auth.Locked):
            desktop.command("/open", "notepad")
        self.ask.assert_not_called()
        self.ask.side_effect = ["y", "/lock"]
        with auth.session((self.owner, "old")):
            for _ in range(2):
                with self.assertRaises(auth.Locked):
                    desktop.command("/open", "notepad")
        self.launch.assert_not_called()

    def test_fail_closed_policy_and_redirected_input(self):
        for policy in ({}, {"notepad":permissions.Decision.DENY}, {"notepad":permissions.Decision.ALLOW}):
            with patch.object(permissions, "DESKTOP", policy):
                desktop.command("/open", "notepad")
        with patch("sys.stdin.isatty", return_value=False):
            desktop.command("/open", "notepad")
        self.ask.assert_not_called()
        self.launch.assert_not_called()

    def test_app_missing_or_changed(self):
        with patch.object(desktop, "_target", side_effect=FileNotFoundError()):
            self.assertIn("unavailable", desktop.command("/open", "notepad"))
        self.ask.assert_not_called()
        with auth.session((self.owner, "version")), patch.object(
                desktop, "_target", side_effect=[Path("one"), Path("two")]):
            self.assertIn("Could not", desktop.command("/open", "notepad"))
        self.launch.assert_not_called()

    def test_failed_launch_redacts_errors(self):
        self.launch.side_effect = OSError("private information")
        with auth.session((self.owner, "version")):
            self.assertEqual(desktop.command("/open", "notepad"), "Could not launch Notepad.")
        self.assertNotIn("private information", audit.report())

    def test_tools_and_background_denied(self):
        self.assertIn("error", execute_tool("/open", {"app":"notepad"}))
        tasks = Tasks(Mock())
        self.addCleanup(tasks.close)
        self.assertIn("Usage:", tasks.submit("/open notepad"))
        token = current_job.set(JobContext())
        try:
            with auth.session((self.owner, "version")):
                desktop.command("/open", "notepad")
        finally:
            current_job.reset(token)
        self.ask.assert_not_called()
        self.launch.assert_not_called()

    def test_main_cli_dispatch_stays_local(self):
        agent = Mock()
        self.ask.side_effect = ["/apps", "/open calculator", "no", "exit"]
        with auth.session((self.owner, "version")), patch("sys.stdout", new_callable=io.StringIO) as output:
            output.isatty = lambda: True
            main.command_loop(agent, Mock(), Mock())
        self.assertIn("Launch cancelled", output.getvalue())
        agent.run.assert_not_called()
        self.launch.assert_not_called()

    def test_standalone_login_and_lock(self):
        self.ask.side_effect = ["/open character-map", "/lock"]
        with (patch("desktop.audit.start"), patch("desktop.auth.authenticate",
              return_value=(self.owner, "version")) as login,
              patch("sys.stdout", new_callable=io.StringIO) as output):
            output.isatty = lambda: True
            desktop.main()
        login.assert_called_once_with()
        self.assertIn("Desktop session closed.", output.getvalue())
        self.launch.assert_not_called()

    def install_fixture(self, key):
        path = self.folder / desktop.APPLICATIONS[key].filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"application fixture")
        self.enterContext(patch("desktop._roots", return_value=[self.folder]))
        return path

    def test_natural_requests(self):
        for line, expected in [
            ("Open Chrome", "/open Chrome"),
            ("launch VS Code", "/open VS Code"),
            ("Could you please open Google Chrome?", "/open Google Chrome"),
            ("START Microsoft Word, please!", "/open Microsoft Word"),
            ("Find app browser", "/find-app browser"),
            ("show installed apps", "/apps"),
            ("Explain how to open Chrome", "Explain how to open Chrome"),
            ("/local open Chrome", "/local open Chrome"),
        ]:
            self.assertEqual(desktop.normalize_request(line), expected)

    def test_ambiguous_and_similar_names_are_suggestions_only(self):
        for query, expected in [("browser", "chrome"), ("office", "powerpoint"),
                                ("editor", "notepad"), ("chorme", "chrome")]:
            result = desktop.command("/open", query)
            self.assertIn(expected, result)
            self.assertIn("Nothing launched", result)
        self.assertIn("vscode", desktop.command("/find-app", "studio"))
        self.ask.assert_not_called()
        self.launch.assert_not_called()

    def test_alias_resolves_only_exact_executable(self):
        path = self.install_fixture("vscode")
        with auth.session((self.owner, "version")):
            desktop.command("/open", "VS Code")
        self.assertIn(str(path), self.ask.call_args.args[0])
        self.assertEqual(self.launch.call_args.args[:2], (str(path), f'"{path}"'))

    def test_explicit_denial_covers_all_aliases(self):
        with patch.object(permissions, "DESKTOP", {"vscode":permissions.Decision.DENY}):
            for query in ("code", "visual studio code", "vs code", "vscode"):
                self.assertIn("denied", desktop.command("/open", query))
        self.launch.assert_not_called()
        self.ask.assert_not_called()

    def test_replacement_during_confirmation_aborts(self):
        path = self.install_fixture("chrome")
        def replace(prompt):
            path.write_bytes(b"changed application")
            return "yes"
        self.ask.side_effect = replace
        with auth.session((self.owner, "version")):
            self.assertIn("Could not", desktop.command("/open", "Chrome"))
        self.launch.assert_not_called()

    def test_path_search_and_arguments_are_ignored(self):
        (self.folder / "chrome.exe").write_bytes(b"wrong location")
        with patch("desktop._roots", return_value=[self.folder]), patch.dict(os.environ, PATH=str(self.folder)):
            self.assertIn("unavailable", desktop.command("/open", "Chrome"))
            for request in ("chrome --incognito", "VS Code .", "chrome example.org", "notepad & calc",
                            "edge; start word", "chrome\nY", "../chrome", "word private"):
                desktop.command("/open", request)
        self.ask.assert_not_called()
        self.launch.assert_not_called()

    def test_main_routes_launch_requests_locally(self):
        self.install_fixture("chrome")
        agent = Mock()
        self.ask.side_effect = ["Open Chrome", "yes", "Launch browser", "Open chrome --private",
                                "find app office", "Open unknown app", "exit"]
        with auth.session((self.owner, "version")), patch("sys.stdout", new_callable=io.StringIO) as output:
            output.isatty = lambda: True
            main.command_loop(agent, Mock(), Mock())
        self.launch.assert_called_once()
        agent.run.assert_not_called()
        self.assertIn("Nothing launched", output.getvalue())

    def test_standalone_recognizes_display_name(self):
        self.install_fixture("vscode")
        self.ask.side_effect = ["Launch Visual Studio Code", "yes", "exit"]
        with (patch("desktop.audit.start"), patch("desktop.auth.authenticate",
              return_value=(self.owner, "version")), patch("sys.stdout", new_callable=io.StringIO) as output):
            output.isatty = lambda: True
            desktop.main()
        self.launch.assert_called_once()
        self.assertIn("Launch requested for Visual Studio Code", output.getvalue())
