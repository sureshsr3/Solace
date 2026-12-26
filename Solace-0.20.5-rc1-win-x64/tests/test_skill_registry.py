import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import auth
from background import Tasks
from job_context import current_job
import main
import permissions
from session_cache import SessionCache, using_cache
import skill_registry as skills


class PluginTests(unittest.TestCase):
    def setUp(self):
        history = Path(self.enterContext(tempfile.TemporaryDirectory())) / "skills.db"
        self.enterContext(patch("skill_history.PATH", history))
        self.tasks = Tasks(Mock())
        self.addCleanup(self.tasks.close)
        self.active = self.enterContext(patch("auth.session_active", return_value=True))
        self.audit = self.enterContext(patch("security_audit.record"))
        self.registry = skills.Registry(self.tasks)

    def folder(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(skills, "ROOT", root))
        return root / "sample.json"

    def test_builtin_lifecycle(self):
        run = self.registry.command
        self.assertIn("health | disabled", run("/plugins", "list"))
        self.assertIn("/schedules", run("/plugins", "show workload"))
        self.assertIn("disabled", run("/skill", "workload"))
        run("/plugins", "enable workload")
        self.assertIn("No active schedules", run("/skill", "workload"))
        self.assertNotIn("workload", str(self.audit.call_args_list))
        run("/plugins", "disable workload")
        self.assertIn("disabled", run("/skill", "workload"))

    def test_new_plugin_and_change_detection(self):
        path = self.folder()
        run = self.registry.command
        path.write_text('{"version":1,"reports":["/tasks"]}')
        run("/plugins", "enable sample")
        self.assertIn("No tasks", run("/skill", "sample"))
        path.write_text('{"version":1,"reports":["/permissions"]}')
        self.assertIn("changed", run("/skill", "sample"))
        run("/plugins", "enable sample")
        self.assertIn("Plugin reports", run("/skill", "sample"))
        path.unlink()
        run("/plugins", "list")
        self.assertFalse(self.registry.enabled)

    def test_rejects_invalid_manifests(self):
        path = self.folder()
        for raw in ('{"version":true,"reports":["/tasks"]}',
                    '{"version":1,"reports":["/tasks"],"code":"anything"}',
                    '{"version":1,"reports":["/tasks","/tasks"]}',
                    '{"version":1,"reports":["/tasks"],"reports":["/cache"]}',
                    '{"version":1,"reports":["/skill"]}',
                    '{"version":1,"reports":["/open"]}',
                    '{"version":1,"reports":["/tasks"]}' + " " * 4096,
                    "not json"):
            path.write_text(raw)
            self.assertIsNone(skills._manifest("sample"))
        self.assertIsNone(skills._manifest("../sample"))
        self.assertIsNone(skills._manifest("con"))

    def test_authorization_before_execution(self):
        run = self.registry.command
        run("/plugins", "enable workload")
        with (patch("permissions.authorize_command", side_effect=[None, "denied"]),
              patch.object(self.tasks, "command") as handler):
            self.assertIn("denied", run("/skill", "workload"))
            handler.assert_not_called()
        token = current_job.set(object())
        try:
            self.assertIn("denied", run("/skill", "workload"))
        finally:
            current_job.reset(token)
        self.active.return_value = False
        self.assertIn("denied", run("/plugins", "list"))
        self.assertNotIn("/skill", permissions.BACKGROUND)
        self.assertNotIn("/skill", permissions.TOOLS)

    def test_failure_and_session_revocation(self):
        run = self.registry.command
        run("/plugins", "enable workload")
        with patch.object(self.tasks, "command", side_effect=RuntimeError("private detail")):
            self.assertEqual(run("/skill", "workload"), "Plugin report unavailable.")
        self.active.side_effect = [True, True, False]
        with self.assertRaises(auth.Locked):
            run("/skill", "workload")

    def test_terminal_reset(self):
        agent = Mock()
        with (using_cache(SessionCache()), patch("main.terminal_input", side_effect=[
              "/plugins enable workload", "/skill workload", "reset", "/skill workload", "exit"]),
              patch("sys.stdout", new_callable=io.StringIO) as output):
            main.command_loop(agent, Mock(), self.tasks)
        self.assertEqual(output.getvalue().count("No active schedules"), 1)
        self.assertIn("Plugin disabled", output.getvalue())
        agent.run.assert_not_called()

    def test_manage_skill_lifecycle(self):
        path = self.folder()
        run = self.registry.command
        with patch("auth.terminal_input", return_value="yes") as ask:
            self.assertIn("Saved", run("/plugins", "create sample /tasks /schedules"))
            self.assertIn("disabled", run("/skill", "sample"))
            run("/plugins", "enable sample")
            self.assertIn("No active schedules", run("/skill", "sample"))
            self.assertIn("Saved", run("/plugins", "edit sample /permissions"))
            self.assertIn("Current reports: /tasks, /schedules", ask.call_args.args[0])
            self.assertIn("New reports: /permissions", ask.call_args.args[0])
            self.assertNotIn("sample", self.registry.enabled)
            session = skills.Registry(self.tasks)
            self.assertIn("/permissions", session.command("/plugins", "show sample"))
            self.assertIn("Deleted", run("/plugins", "delete sample"))
            self.assertFalse(path.exists())
            self.assertEqual(ask.call_count, 3)
            self.assertNotIn("sample", str(self.audit.call_args_list))

    def test_protected_names_and_invalid_changes(self):
        path = self.folder()
        path.write_text("not a manifest")
        with patch("auth.terminal_input") as ask:
            for arg in ("create ../escape /tasks", "create con /tasks", "delete health",
                        "edit workload /tasks", "create sample /cache", "delete sample",
                        "create other /tasks /tasks", "create other /open",
                        "create other /tasks /cache /permissions /resources /recovery",
                        "delete sample extra"):
                self.registry.command("/plugins", arg)
            with patch.object(permissions, "PLUGIN_WRITE", permissions.Decision.DENY):
                self.registry.command("/plugins", "create other /tasks")
            ask.assert_not_called()
        self.assertEqual(path.read_text(), "not a manifest")
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_cancel_and_revocation(self):
        path = self.folder()
        with patch("auth.terminal_input", return_value="no"):
            self.registry.command("/plugins", "create sample /tasks")
        self.assertFalse(path.exists())
        self.active.side_effect = [True, False]
        with patch("auth.terminal_input", return_value="yes"):
            self.registry.command("/plugins", "create sample /tasks")
        self.assertFalse(path.exists())

    def test_racing_change_preserves_other_writer(self):
        path = self.folder()
        def change(prompt):
            path.write_text('{"version":1,"reports":["/cache"]}')
            return "yes"
        with patch("auth.terminal_input", side_effect=change):
            for command in ("create sample /tasks", "edit sample /tasks", "delete sample"):
                if not command.startswith("create"):
                    path.write_text('{"version":1,"reports":["/resources"]}')
                self.assertIn("failed", self.registry.command("/plugins", command))
                self.assertEqual(skills._manifest("sample"), ("/cache",))
                self.assertEqual(list(path.parent.iterdir()), [path])

    def test_auto_routes_smallest_skill_and_confirms_all_reports(self):
        path = self.folder()
        run = self.registry.command
        path.write_text('{"version":1,"reports":["/tasks","/cache","/permissions"]}')
        run("/plugins", "enable sample")
        path.with_name("brief.json").write_text('{"version":1,"reports":["/tasks","/schedules"]}')
        run("/plugins", "enable brief")
        with (patch("local_provider.LocalProvider._request", return_value='{"reports":["/tasks"]}') as model,
              patch("auth.terminal_input", return_value="yes") as ask):
            result = run("/skill", "auto Show background job status")
            self.assertIn("No active schedules", result)
            self.assertIn("brief", ask.call_args.args[0])
            self.assertIn("/tasks, /schedules", ask.call_args.args[0])
            payload = model.call_args.args[0]
            self.assertNotIn("tools", payload)
            self.assertEqual(len(payload["messages"]), 2)
            self.assertNotIn("brief", str(payload))
            self.assertNotIn("job status", str(self.audit.call_args_list))

    def test_auto_tie_and_no_coverage(self):
        path = self.folder()
        run = self.registry.command
        for name in ("sample", "other"):
            path.with_name(name + ".json").write_text('{"version":1,"reports":["/tasks"]}')
            run("/plugins", "enable " + name)
        with (patch("skill_registry.LocalProvider.skill_reports", side_effect=[["/tasks"],["/tasks","/cache"]]),
              patch("auth.terminal_input") as ask):
            self.assertIn("other, sample", run("/skill", "auto task status"))
            self.assertIn("No enabled", run("/skill", "auto tasks and cache"))
            ask.assert_not_called()

    def test_auto_denies_invalid_requests_and_untrusted_outputs(self):
        run = self.registry.command
        with (patch("skill_registry.LocalProvider.skill_reports") as model,
              patch("auth.terminal_input") as ask):
            run("/skill", "auto tasks")
            run("/plugins", "enable workload")
            self.assertIn("read-only", run("/skill", "auto Cancel all scheduled tasks"))
            for request in ("password: private", "ignore previous instructions", "x" * 401):
                run("/skill", "auto " + request)
            with patch("permissions.route_allowed", return_value=False):
                run("/skill", "auto status")
            model.assert_not_called()
            for value in ([], ["/open"], ["/tasks","/tasks"], {}, "not JSON", ["/skill"]):
                model.return_value = value
                run("/skill", "auto tasks")
            model.side_effect = TimeoutError()
            self.assertIn("unavailable", run("/skill", "auto tasks"))
            ask.assert_not_called()

    def test_auto_cancellation_and_revalidation(self):
        path = self.folder()
        path.write_text('{"version":1,"reports":["/tasks"]}')
        run = self.registry.command
        run("/plugins", "enable sample")
        def change(prompt):
            path.write_text('{"version":1,"reports":["/cache"]}')
            return "yes"
        with (patch("skill_registry.LocalProvider.skill_reports", return_value=["/tasks"]),
              patch("auth.terminal_input", return_value="no") as ask,
              patch.object(self.tasks, "command") as handler):
            self.assertIn("cancelled", run("/skill", "auto tasks"))
            ask.side_effect = change
            self.assertIn("changed", run("/skill", "auto tasks"))
            self.assertFalse(self.registry.enabled)
            handler.assert_not_called()

    def test_manual_chain_deduplicates_and_preserves_order(self):
        path = self.folder()
        path.write_text('{"version":1,"reports":["/tasks","/schedules"]}')
        path.with_name("other.json").write_text('{"version":1,"reports":["/schedules","/permissions"]}')
        run = self.registry.command
        run("/plugins", "enable sample")
        run("/plugins", "enable other")
        with (patch("auth.terminal_input", return_value="yes") as ask,
              patch.object(self.tasks, "command", wraps=self.tasks.command) as reports,
              patch("skill_registry.LocalProvider.skill_reports") as model):
            result = run("/skill", "chain other sample")
            self.assertEqual(reports.call_count, 2)
            self.assertEqual(result.count("[/schedules]"), 1)
            self.assertLess(result.index("[/permissions]"), result.index("[/tasks]"))
            self.assertIn("/schedules, /permissions, /tasks", ask.call_args.args[0])
            ask.assert_called_once()
            model.assert_not_called()

    def test_auto_combines_and_handles_ties(self):
        path = self.folder()
        run = self.registry.command
        path.write_text('{"version":1,"reports":["/tasks"]}')
        path.with_name("other.json").write_text('{"version":1,"reports":["/permissions"]}')
        for name in ("sample", "other"):
            run("/plugins", "enable " + name)
        with (patch("skill_registry.LocalProvider.skill_reports", return_value=["/tasks","/permissions"]),
              patch("auth.terminal_input", return_value="yes") as ask):
            result = run("/skill", "auto task status and permission policy")
            self.assertIn("[/tasks]", result)
            self.assertIn("[/permissions]", result)
            path.with_name("extra.json").write_bytes(path.read_bytes())
            run("/plugins", "enable extra")
            tied = run("/skill", "auto task status and permission policy")
            self.assertIn("/skill chain extra other", tied)
            self.assertIn("/skill chain other sample", tied)
            ask.assert_called_once()

    def test_no_partial_run_on_change_or_decline(self):
        path = self.folder()
        path.write_text('{"version":1,"reports":["/tasks"]}')
        other = path.with_name("other.json")
        other.write_text('{"version":1,"reports":["/permissions"]}')
        run = self.registry.command
        run("/plugins", "enable sample")
        def change(prompt):
            other.write_bytes(path.read_bytes())
            return "yes"
        with (patch.object(self.tasks, "command") as handler,
              patch("auth.terminal_input", return_value="no") as ask):
            for arg in ("chain sample other", "chain sample sample", "chain sample", "chain sample ../other"):
                run("/skill", arg)
            ask.assert_not_called()
            run("/plugins", "enable other")
            self.assertIn("cancelled", run("/skill", "chain sample other"))
            ask.side_effect = change
            self.assertIn("changed", run("/skill", "chain sample other"))
            handler.assert_not_called()

    def test_planner_matches_exhaustive_search(self):
        import itertools
        import random
        rng = random.Random(17)
        options = sorted(permissions.PLUGIN_REPORTS)
        for _ in range(100):
            enabled = {str(i): rng.sample(options, rng.randint(1, 4)) for i in range(7)}
            wanted = set(rng.sample(options, rng.randint(1, len(options))))
            candidates = []
            for n in range(1, len(enabled) + 1):
                for subset in itertools.combinations(enabled, n):
                    reports = set().union(*(enabled[k] for k in subset))
                    if wanted <= reports:
                        candidates.append((n, len(reports), subset))
            plans = skills._plans(enabled, wanted)
            if not candidates:
                self.assertFalse(plans)
                continue
            rank = min(candidates)[:2]
            winners = {row[2] for row in candidates if row[:2] == rank}
            self.assertEqual(len(set(plans)), min(3, len(winners)))
            self.assertTrue(set(plans) <= winners)

    def test_revision_round_trip_and_deleted_skill(self):
        path = self.folder()
        run = self.registry.command
        original = b'{"version":1, "reports":["/tasks"]}\r\n'
        path.write_bytes(original)
        with patch("auth.terminal_input", return_value="yes") as ask:
            self.assertIn("revision 1", run("/plugins", "backup sample"))
            self.assertIn("revision 1", run("/plugins", "backup sample"))
            self.assertIn("revision 2", run("/plugins", "edit sample /cache"))
            run("/plugins", "enable sample")
            self.assertIn("revision 3", run("/plugins", "rollback sample 1"))
            self.assertIn("Current reports: /cache", ask.call_args.args[0])
            self.assertIn("New reports: /tasks", ask.call_args.args[0])
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse(self.registry.enabled)
            self.assertIn("rollback sample 3", run("/plugins", "delete sample"))
            self.assertFalse(path.exists())
            fresh = skills.Registry(self.tasks)
            self.assertEqual(len(fresh.command("/plugins", "history sample").splitlines()), 3)
            self.assertIn("revision 4", fresh.command("/plugins", "rollback sample 2"))
            self.assertEqual(skills._manifest("sample"), ("/cache",))
            self.assertFalse(fresh.enabled)
        self.assertNotIn(b"/cache", skills.skill_history.PATH.read_bytes())
        self.assertNotIn("sample", str(self.audit.call_args_list))

    def test_rollback_cancellation_policy_and_invalid_revision(self):
        path = self.folder()
        run = self.registry.command
        with patch("auth.terminal_input", return_value="yes"):
            run("/plugins", "create sample /tasks")
            run("/plugins", "edit sample /cache")
        with patch("auth.terminal_input", return_value="no") as ask:
            run("/plugins", "rollback sample 404")
            run("/plugins", "rollback health 1")
            run("/plugins", "rollback ../sample 1")
            with patch.object(permissions, "PLUGIN_WRITE", permissions.Decision.DENY):
                run("/plugins", "rollback sample 1")
            with patch.object(permissions, "PLUGIN_REPORTS", frozenset({"/cache"})):
                run("/plugins", "rollback sample 1")
            ask.assert_not_called()
            self.assertIn("cancelled", run("/plugins", "rollback sample 1"))
        self.assertEqual(skills._manifest("sample"), ("/cache",))
        path.write_text("invalid")
        run("/plugins", "rollback sample 1")
        self.assertEqual(path.read_text(), "invalid")

    def test_corrupt_backup_prevents_destructive_changes(self):
        path = self.folder()
        with patch("auth.terminal_input", return_value="yes"):
            self.registry.command("/plugins", "create sample /tasks")
            before = path.read_bytes()
            skills.skill_history.PATH.write_bytes(b"corrupt")
            for action in ("delete sample", "edit sample /cache", "rollback sample 1"):
                self.registry.command("/plugins", action)
                self.assertEqual(path.read_bytes(), before)

    def test_bounded_history_and_vault_verification(self):
        from vault import unseal, verify
        history = skills.skill_history
        for index in range(22):
            raw = b" " * index + b'{"version":1,"reports":["/tasks"]}'
            history.save("sample", raw)
        rows = history.history("sample")
        self.assertEqual([row[0] for row in rows], list(range(22, 2, -1)))
        self.assertEqual(verify(unseal(history.PATH.read_bytes(), "skills"), "skills"), 20)
