import tempfile
import unittest
from concurrent.futures import CancelledError, ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ddgs.exceptions import TimeoutException

import recovery
from background import Tasks
from embedding_provider import EmbeddingProvider
from job_context import JobContext, current_job
from llm_provider import GeminiProvider
from local_provider import LocalProvider
from privacy import PrivacyError
from recovery import Circuit, CircuitOpen, ServiceError
from task_store import TaskStore
from tools import execute_tool


def status(code, hint=None):
    return ServiceError(SimpleNamespace(status=code, getheader=lambda name: hint))


class TestRecovery(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.services = {name: Circuit(name, clock=lambda: self.now) for name in recovery.SERVICES}
        self.enterContext(patch.dict(recovery.SERVICES, self.services))
        self.sleep = self.enterContext(patch("recovery.time.sleep"))
        self.enterContext(patch("recovery.random.uniform", return_value=1.0))

    def test_backoff_and_recovery(self):
        local = LocalProvider()
        local._request = Mock(side_effect=[ConnectionRefusedError(), status(503), "answer"])
        self.assertEqual(local.generate("hello"), "answer")
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [0.5, 1])
        self.assertEqual(self.services["local"].recovered, 1)
        self.assertIn("retries 2", recovery.report())

    def test_limit_and_independent_service(self):
        embed = EmbeddingProvider()
        embed._request = Mock(side_effect=TimeoutError())
        with self.assertRaises(TimeoutError):
            embed.embed(["test"])
        with self.assertRaises(CircuitOpen):
            embed.embed(["test"])
        self.assertEqual(embed._request.call_count, 3)
        self.assertEqual(self.services["local"].call(lambda: "ready"), "ready")

    def test_one_probe_then_close(self):
        circuit = self.services["local"]
        with self.assertRaises(TimeoutError):
            circuit.call(Mock(side_effect=TimeoutError()))
        self.now += 30
        started, release = Event(), Event()
        def probe():
            started.set()
            release.wait(3)
            return 7
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = executor.submit(circuit.call, probe)
            self.assertTrue(started.wait(2))
            with self.assertRaises(CircuitOpen):
                circuit.call(lambda: "duplicate")
            release.set()
            self.assertEqual(result.result(3), 7)
        self.assertEqual(circuit.call(lambda: 8), 8)

    def test_probe_failure_reopens_without_retries(self):
        circuit = self.services["cloud"]
        issue = Mock(side_effect=status(503))
        with self.assertRaises(ServiceError):
            circuit.call(issue)
        self.now += 30
        with self.assertRaises(ServiceError):
            circuit.call(issue)
        self.assertEqual(issue.call_count, 4)
        with self.assertRaises(CircuitOpen):
            circuit.call(issue)

    def test_non_transient_failures(self):
        for error in (PermissionError(), PrivacyError(), ValueError(), status(400),
                      status(401), status(403), status(404), RuntimeError("invalid response")):
            request = Mock(side_effect=error)
            with self.assertRaises(type(error)):
                self.services["cloud"].call(request)
            request.assert_called_once()
        self.sleep.assert_not_called()

    def test_cloud_rate_limit_and_usage(self):
        client = Mock()
        provider = GeminiProvider("dummy", "example", client)
        client.models.generate_content.side_effect = [status(429, "2"), SimpleNamespace(usage_metadata=None)]
        provider.generate("safe", None)
        self.sleep.assert_called_once_with(2)
        self.assertEqual((provider.requests, provider.failed_requests, provider.successful_requests), (2, 1, 1))
        client.models.generate_content.side_effect = status(429)
        with self.assertRaises(ServiceError):
            provider.generate("safe", None)
        self.assertEqual(provider.requests, 3)
        with self.assertRaises(CircuitOpen):
            provider.generate("safe", None)
        self.assertEqual(provider.requests, 3)

    def test_cloud_sdk_retry_disabled(self):
        with patch("llm_provider.genai.Client") as client:
            GeminiProvider("dummy", "example")
            self.assertEqual(client.call_args.kwargs["http_options"].retry_options.attempts, 1)

    def test_retry_after_date_and_long_pause(self):
        when = format_datetime(datetime.fromtimestamp(1120, timezone.utc), usegmt=True)
        with patch("recovery.time.time", return_value=1000), self.assertRaises(ServiceError):
            self.services["local"].call(Mock(side_effect=status(503, when)))
        self.assertIn("paused 120s", recovery.report())
        self.sleep.assert_not_called()

    def test_cancel_during_delay(self):
        job = JobContext()
        token = current_job.set(job)
        try:
            request = Mock(side_effect=TimeoutError())
            with patch.object(job.cancelled, "wait", return_value=True), self.assertRaises(CancelledError):
                self.services["local"].call(request)
            request.assert_called_once()
        finally:
            current_job.reset(token)

    def test_search_fallback_requires_approval_only_once(self):
        with patch("permissions.terminal_input", return_value="yes") as prompt, patch("web_search.DDGS") as ddgs:
            call = ddgs.return_value.text
            call.side_effect = [TimeoutException(), [{"href": "https://example.org/"}]]
            result = execute_tool("web_search", {"query": "example"})
            self.assertEqual(result["status"], "success")
            self.assertEqual([c.kwargs["backend"] for c in call.call_args_list], ["yahoo", "brave"])
            prompt.assert_called_once()

    def test_crash_loop_stops_before_fourth_run(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.db"
            for attempt in range(3):
                store = TaskStore(path)
                store.open()
                if attempt == 0:
                    store.enqueue("/local", "example")
                store.begin("p1")
                store.close()
            tasks = Tasks(Mock())
            try:
                with patch("background.execute") as execute:
                    tasks.resume(path)
                    self.assertIn("repeated interruptions", tasks.command("/result", "p1"))
                    execute.assert_not_called()
            finally:
                tasks.close()

    def test_graceful_pause_does_not_exhaust_interruptions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.db"
            for attempt in range(5):
                store = TaskStore(path)
                try:
                    store.open()
                    if attempt == 0:
                        store.enqueue("/local", "test")
                    store.begin("p1")
                    store.pause_running()
                finally:
                    store.close()

    def test_slow_timeout_does_not_restart_long_request(self):
        def slow():
            self.now += 120
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            self.services["local"].call(slow)
        self.sleep.assert_not_called()
        self.assertEqual(self.services["local"].retries, 0)

    def test_search_exhaustion_never_repeats_engine(self):
        with patch("permissions.terminal_input", return_value="yes"), patch("web_search.DDGS") as ddgs:
            call = ddgs.return_value.text
            call.side_effect = TimeoutException()
            result = execute_tool("web_search", {"query": "example"})
            self.assertIn("error", result)
            self.assertEqual([c.kwargs["backend"] for c in call.call_args_list],
                             ["yahoo", "brave", "duckduckgo"])
