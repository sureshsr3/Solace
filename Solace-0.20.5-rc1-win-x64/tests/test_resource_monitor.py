import io
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from background import Tasks
from local_provider import LocalProvider
from resource_monitor import ResourceMonitor, Snapshot, using_monitor, MIB
from session_cache import SessionCache, using_cache
from recovery import Circuit
import main


def snapshot(cpu=25, ram=45, rss=80):
    return Snapshot(cpu, ram, 1024 * MIB, 2048 * MIB, rss * MIB)


class TestResourceMonitor(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.sample = Mock(return_value=snapshot())
        self.monitor = ResourceMonitor(sample=self.sample, clock=lambda: self.now)
        self.monitor.refresh()
        self.enterContext(using_monitor(self.monitor))
        self.tasks = Tasks(Mock(), clock=lambda: self.now)
        self.addCleanup(self.tasks.close)
        self.addCleanup(self.monitor.close)

    def pressure(self, cpu=25, ram=45):
        self.sample.return_value = snapshot(cpu, ram)
        self.monitor.refresh()
        return self.monitor.worker_limit()

    def test_thresholds_and_recovery_gap(self):
        self.assertEqual(self.pressure(cpu=85), 1)
        self.assertEqual(self.pressure(cpu=81), 1)
        self.assertEqual(self.pressure(cpu=79), 2)
        self.assertEqual(self.pressure(ram=95), 0)
        self.assertEqual(self.pressure(ram=90), 0)
        self.assertEqual(self.pressure(ram=89), 1)
        self.assertEqual(self.pressure(), 2)

    def test_failed_sensor_limits_concurrency_and_recovers(self):
        self.sample.side_effect = OSError("private error")
        self.monitor.refresh()
        self.assertEqual(self.monitor.worker_limit(), 1)
        report = self.tasks.resource_report()
        self.assertIn("unavailable", report)
        self.assertNotIn("private error", report)
        self.sample.side_effect = None
        self.assertEqual(self.pressure(), 2)

    def test_paused_job_resumes_without_input(self):
        self.pressure(ram=98)
        with patch("background.SAMPLE_SECONDS", 0.05), patch(
            "background.execute", return_value="ok"
        ) as execute:
            self.tasks.command("/async", "/local private prompt")
            self.assertEqual(self.tasks.jobs["1"].status(), "queued")
            self.assertNotIn("private prompt", self.tasks.resource_report())
            execute.assert_not_called()
            self.now = 5
            self.pressure()
            self.assertEqual(self.tasks.jobs["1"].future.result(3), "ok")
            self.assertEqual(self.monitor.wait.last, 5)
            self.assertEqual(self.monitor.outcomes["completed"], 1)

    def test_existing_work_continues_under_pressure(self):
        release = Event()
        self.addCleanup(release.set)
        def slow(*args):
            release.wait(4)
            return "done"
        self.pressure(cpu=86)
        with patch("background.execute", side_effect=slow):
            for key in ["first", "second"]:
                self.tasks.command("/async", "/local " + key)
            self.assertEqual(self.tasks.busy, 1)
            self.assertEqual(self.tasks.jobs["2"].status(), "queued")
            self.pressure(cpu=99)
            self.now = 3
            release.set()
            self.assertEqual(self.tasks.jobs["1"].future.result(2), "done")
            self.assertEqual(self.tasks.jobs["2"].status(), "queued")
            self.assertEqual(self.monitor.runtime.last, 3)
            self.tasks.command("/cancel", "2")
            self.assertEqual(self.monitor.outcomes["cancelled"], 1)

    def test_service_latency_includes_retries_excludes_cache(self):
        provider = LocalProvider()
        def request(payload):
            self.now += 1
            if self.now == 1:
                raise TimeoutError()
            return "private response"
        provider._request = request
        with using_cache(SessionCache()), patch("recovery.wait", side_effect=lambda _: setattr(self, "now", 2)):
            provider.generate("test")
            provider.generate("test")
        self.assertEqual(self.monitor.services["local"].count, 1)
        self.assertEqual(self.monitor.services["local"].total, 3)
        self.assertNotIn("private response", self.tasks.resource_report())

    def test_worker_service_failure_is_counted(self):
        with patch.object(LocalProvider, "_request", side_effect=ValueError("private")):
            self.tasks.command("/async", "/local example")
            self.tasks.jobs["1"].future.exception(3)
        self.assertEqual(self.monitor.outcomes["failed"], 1)
        self.assertEqual(self.monitor.failures["local"], 1)
        self.assertNotIn("private", self.tasks.resource_report())

    def test_scheduled_delay_is_not_queue_wait(self):
        with tempfile.TemporaryDirectory() as folder, patch("background.execute", return_value="ok"):
            self.tasks.resume(Path(folder) / "tasks.db")
            self.tasks.command("/schedule", "in 2h /local hello")
            self.assertIn("scheduled 1", self.tasks.resource_report())
            self.now += 7200
            self.tasks._wake()
            self.tasks.jobs["p1"].future.result(2)
            self.assertEqual(self.monitor.wait.last, 0)
            self.tasks.close()

    def test_terminal_report_and_sampler_shutdown(self):
        with (patch("main.ResourceMonitor", return_value=self.monitor),
              patch("main.Agent") as agent, patch("main.Memory"),
              patch("main.terminal_input", side_effect=["/resources", "exit"]),
              patch("sys.stdout", new_callable=io.StringIO) as output):
            main.run_assistant()
        agent.return_value.run.assert_not_called()
        self.assertIn("System CPU 25.0%", output.getvalue())
        self.assertFalse(self.monitor.thread.is_alive())

    def test_peak_rss_and_isolation(self):
        self.sample.return_value = snapshot(rss=200)
        self.monitor.refresh()
        self.pressure()
        self.assertIn("sampled peak 200.0 MiB", self.tasks.resource_report())
        Circuit("search").call(lambda: "answer")
        fresh = ResourceMonitor()
        self.assertEqual(fresh.services["search"].count, 0)
        self.assertEqual(self.monitor.services["search"].count, 1)
