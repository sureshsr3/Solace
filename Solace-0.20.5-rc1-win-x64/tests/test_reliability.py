"""Deterministic local failures at the HTTP, worker and encrypted storage boundaries."""
from collections import deque
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch

import auth
from background import Tasks
from configuration import Settings
from memory import Memory
import recovery
import security_audit as audit
from system_check import HTTPJourney, Model, fixture, serve
from task_store import TaskStore
import vault


class Reliability(HTTPJourney):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for field in ("_path", "_run"):
            self.enterContext(patch.object(audit, field, None))
        audit.start(self.root / "audit.db")
        self.now = 100
        self.circuit = recovery.Circuit("local", clock=lambda: self.now)
        self.enterContext(patch.dict(recovery.SERVICES, local=self.circuit))
        self.wait = self.enterContext(patch("recovery.wait"))
        self.faults = deque()
        self.calls = 0
        case = self

        class FaultModel(Model):
            def do_POST(self):
                case.calls += 1
                if not case.faults:
                    return super().do_POST()
                self.rfile.read(int(self.headers["Content-Length"]))
                fault = case.faults.popleft()
                if fault == "empty":
                    self.send_frames()
                elif fault == "partial":
                    self.send_frames({"message": {"content": "unfinished"}, "done": False})
                else:
                    self.send_error(503)

        config = Settings("fixture:1", self.enterContext(fixture(FaultModel)), 5, 8000, 1)
        self.enterContext(patch("configuration.settings", return_value=config))
        self.enterContext(patch("vault_backups.settings", return_value=config))
        self.chat = "/api/v1/conversations"
        self.body = {"question": "What is 4 + 5?"}

    def start_api(self):
        self.token = secrets.token_urlsafe(32)
        owner = auth.Owner(self.root / "owner.auth")
        with patch("auth.secret", return_value=secrets.token_urlsafe(24)), patch("builtins.print"):
            owner.enroll()
            identity = owner, owner.login()
        self.port = self.enterContext(serve(identity, self.root, self.token, self.root))

    def send(self, status=200, *, stream=False):
        return self.request(self.chat + ("/stream" if stream else ""), status, method="POST", body=self.body)

    def test_outage_pause_failed_probe_and_recovery(self):
        self.start_api()
        self.faults.extend(["busy"] * 4)
        self.send(503)
        self.assertEqual((self.calls, self.wait.call_count), (3, 2))
        self.send(503)
        self.assertEqual(self.calls, 3)
        self.assertEqual(self.request("/health", token=""), {"status": "ok"})
        self.now += recovery.COOLDOWN
        self.send(503)
        self.assertEqual(self.calls, 4)
        self.assertEqual(self.request(self.chat), [])
        self.now += recovery.COOLDOWN
        self.assertEqual(self.send()["answer"], "Nine.")
        self.assertEqual((self.calls, self.circuit.recovered), (5, 1))
        self.assertEqual(len(self.request(self.chat)), 1)

    def test_disconnect_before_output_retries_once(self):
        self.start_api()
        self.faults.append("empty")
        frames = self.send(stream=True)
        self.assertEqual([f["delta"] for f in frames if "delta" in f], ["Seven", "."])
        self.assertTrue(frames[-1]["done"])
        self.assertEqual((self.calls, self.circuit.recovered), (2, 1))
        self.assertEqual(len(self.request(self.chat)), 1)

    def test_visible_stream_is_never_replayed_or_saved(self):
        self.start_api()
        self.faults.append("partial")
        self.assertEqual(self.send(stream=True), [{"delta": "unfinished"}, {"error": 503}])
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.request(self.chat), [])
        self.assertTrue(self.send(stream=True)[-1]["done"])
        self.assertEqual(self.calls, 2)

    def test_incomplete_nonstream_reply_is_not_saved(self):
        self.start_api()
        self.faults.append("partial")
        self.assertEqual(self.send()["answer"], "Nine.")
        self.assertEqual(self.calls, 2)
        self.assertEqual(len(self.request(self.chat)), 1)

    def test_interrupted_probe_restarts_cooldown_without_replay(self):
        self.start_api()
        self.faults.extend(["busy"] * recovery.MAX_ATTEMPTS + ["partial"])
        self.send(503)
        self.now += recovery.COOLDOWN
        self.assertEqual(self.send(stream=True)[-1], {"error": 503})
        self.send(503)
        self.assertEqual(self.calls, recovery.MAX_ATTEMPTS + 1)
        self.assertEqual(self.request(self.chat), [])
        self.now += recovery.COOLDOWN
        self.assertTrue(self.send(stream=True)[-1]["done"])
        self.assertEqual(self.circuit.recovered, 1)

    def test_exhausted_incomplete_replies_never_commit(self):
        self.start_api()
        self.faults.extend(["partial"] * recovery.MAX_ATTEMPTS)
        self.send(503)
        self.assertEqual(self.calls, recovery.MAX_ATTEMPTS)
        self.assertEqual(self.request(self.chat), [])
        self.now += recovery.COOLDOWN
        self.assertEqual(self.send()["answer"], "Nine.")
        self.assertEqual(self.calls, recovery.MAX_ATTEMPTS + 1)

    def test_failed_save_preserves_prior_revision(self):
        self.start_api()
        first = self.send()
        path = self.root / "conversations.db"
        original = path.read_bytes()
        self.body.update(id=first["id"], revision=1, question="Repeat the answer")
        replace = vault.os.replace

        def disk_full(src, dst):
            if Path(dst) == path:
                raise OSError("simulated storage failure")
            return replace(src, dst)

        with patch("vault.os.replace", side_effect=disk_full):
            self.send(503)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(len(self.request(self.chat + "/" + first["id"])), 1)
        self.assertEqual(self.send()["revision"], 2)

    def test_interrupted_saved_job_recovers_only_once(self):
        path = self.root / "tasks.db"
        store = TaskStore(path)
        try:
            store.open()
            store.enqueue("/local", self.body["question"])
            store.begin("p1")
        finally:
            store.close()
        self.faults.append("busy")
        for _ in range(2):
            tasks = Tasks(Memory(self.root / "memory.db"))
            try:
                tasks.resume(path)
                self.assertEqual(tasks.jobs["p1"].future.result(10), "Nine.")
            finally:
                tasks.close()
            self.assertEqual(self.calls, 2)
