import unittest
from unittest.mock import Mock, patch

from skill_performance import SkillPerformance
from skill_registry import Registry


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("auth.session_active", return_value=True))
        self.enterContext(patch("security_audit.record"))
        self.tasks = Mock()
        self.tasks.command.return_value = "private report"
        self.registry = Registry(self.tasks)
        self.run_skill = self.registry.command
        self.stats = self.registry.performance
        self.enabled = {"quick": ("/tasks",), "slow": ("/tasks",)}
        self.registry.enabled.update(self.enabled)
        self.enterContext(patch("skill_registry._manifest", side_effect=self.enabled.get))
        self.enterContext(patch("skill_registry.LocalProvider.skill_reports", return_value=["/tasks"]))
        self.ask = self.enterContext(patch("auth.terminal_input", return_value="yes"))

    def sample(self, name, ms, ok=True):
        self.stats.record(((name, self.enabled[name]),), ms / 1000, ok)

    def test_real_chain_counts_once_and_redacts(self):
        self.run_skill("/skill", "chain quick slow")
        self.tasks.command.assert_called_once()
        self.tasks.command.side_effect = RuntimeError("private error")
        self.run_skill("/skill", "chain quick slow")
        self.ask.return_value = "no"
        self.run_skill("/skill", "chain quick slow")
        text = self.run_skill("/plugins", "stats")
        self.assertIn("quick -> slow | 2 | 1", text)
        self.assertNotIn("private", text)
        self.run_skill("/plugins", "clear-stats")
        self.assertFalse(self.stats.samples)

    def test_opt_in_minimum_and_confirmation(self):
        for _ in range(3):
            self.sample("quick", 2)
            self.sample("slow", 10)
        self.assertIn("Choose", self.run_skill("/skill", "auto job status"))
        self.run_skill("/plugins", "adaptive on")
        self.ask.return_value = "no"
        self.assertIn("cancelled", self.run_skill("/skill", "auto job status"))
        prompt = self.ask.call_args.args[0]
        self.assertIn("Lower median", prompt)
        self.assertIn("Skills: quick", prompt)
        self.tasks.command.assert_not_called()
        self.run_skill("/plugins", "adaptive off")
        self.assertIn("Choose", self.run_skill("/skill", "auto job status"))

    def test_reliability_and_reset(self):
        self.run_skill("/plugins", "adaptive on")
        for i in range(3):
            self.sample("quick", 1, i != 2)
            self.sample("slow", 20)
        self.run_skill("/skill", "auto task status")
        self.assertIn("Higher recent success", self.ask.call_args.args[0])
        self.assertIn("Skills: slow", self.ask.call_args.args[0])
        self.registry.clear()
        self.assertFalse(self.registry.performance.samples)
        self.assertFalse(self.registry.performance.adaptive)

    def test_uncertain_or_changed_plan_needs_manual_choice(self):
        self.stats.adaptive = True
        for _ in range(2):
            self.sample("quick", 1)
            self.sample("slow", 20)
        self.assertIn("Choose", self.run_skill("/skill", "auto job status"))
        self.sample("quick", 1)
        self.sample("slow", 20)
        self.enabled["slow"] = ("/tasks", "/cache")
        self.assertIsNone(self.stats.choose([("quick",), ("slow",)], self.enabled))
        self.assertIsNone(self.stats.choose([("quick",)] * 4, self.enabled))
        self.ask.assert_not_called()

    def test_bounded_history_and_noise(self):
        self.stats.adaptive = True
        for _ in range(25):
            self.sample("quick", .1)
            self.sample("slow", .5)
        self.assertIsNone(self.stats.choose([("quick",), ("slow",)], self.enabled))
        self.assertIn("quick | 20 | 0", self.stats.describe())
        for i in range(80):
            self.stats.record(((str(i), ("/tasks",)),), .1, True)
        self.assertEqual(len(self.stats.samples), 64)
        self.assertNotIn("quick", self.stats.describe())
