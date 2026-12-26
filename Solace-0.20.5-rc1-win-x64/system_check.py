"""Exercise the installed Solace HTTP stack with disposable owner and vault data."""
import argparse
from contextlib import contextmanager
from dataclasses import replace
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from pathlib import Path
import secrets
import socket
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch

import uvicorn

import api
import auth
import configuration
from document_rag import DocumentIndex
from memory import Memory
import security_audit as audit
import vault
import vault_backups


class Model(BaseHTTPRequestHandler):
    """Loopback Ollama protocol fixture. No prompts or headers are logged."""
    def log_message(self, *args):
        pass

    def send_frames(self, *frames):
        body = b"".join(json.dumps(frame).encode() + b"\n" for frame in frames)
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/api/tags":
            return self.send_error(404)
        self.send_frames({"models": [{"name": "fixture:1"}]})

    def do_POST(self):
        if self.path == "/api/embed":
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            return self.send_frames({"embeddings": [[1.0, 0.0] for _ in payload["input"]]})
        if self.path != "/api/chat":
            return self.send_error(404)
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if payload["model"] != "fixture:1":
            return self.send_error(400)
        if payload["stream"]:
            self.send_frames({"message": {"content": "Seven"}},
                             {"message": {"content": "."}, "done": True})
        else:
            self.send_frames({"message": {"content": "Nine."}, "done": True})


@contextmanager
def fixture(handler=Model):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as http:
        worker = Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            yield http.server_port
        finally:
            http.shutdown()
            worker.join(5)


@contextmanager
def serve(identity, root, token, workspace):
    with (socket.socket() as listener,
          patch("api.Memory", return_value=Memory(root / "memory.db")),
          patch("api.DocumentIndex", return_value=DocumentIndex(workspace, root / "documents.db"))):
        listener.bind(("127.0.0.1", 0))
        app = api.create_app(identity, token)
        server = uvicorn.Server(uvicorn.Config(app, proxy_headers=False, ws="none",
                                               access_log=False, log_config=None))
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            until = time.monotonic() + 20
            while not server.started:
                if not worker.is_alive() or time.monotonic() >= until:
                    raise RuntimeError("Temporary API did not start")
                time.sleep(.02)
            yield listener.getsockname()[1]
        finally:
            server.should_exit = True
            worker.join(10)
            if worker.is_alive():
                raise RuntimeError("Temporary API did not stop")


class HTTPJourney(unittest.TestCase):

    def request(self, path, status=200, *, method="GET", body=None, token=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=150)
        try:
            headers = {"Content-Type": "application/json"}
            if token is None:
                token = self.token
            if token:
                headers["Authorization"] = "Bearer " + token
            conn.request(method, path, json.dumps(body) if body is not None else None, headers)
            response = conn.getresponse()
            raw = response.read()
            self.assertEqual(response.status, status, f"{method} {path}")
            if status == 202:
                return response.getheader("Location")
            if response.getheader("Content-Type", "").startswith("application/x-ndjson"):
                return [json.loads(line) for line in raw.splitlines()]
            return json.loads(raw) if raw else None
        finally:
            conn.close()


class SystemJourney(HTTPJourney):
    live = False

    def test_authenticated_recovery(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for field in ("_path", "_run"):
            self.enterContext(patch.object(audit, field, None))
        audit.start(root / "audit.db")
        self.enterContext(patch("vault_backups.today", return_value=vault_backups.today()))
        config = configuration.settings() if self.live else configuration.Settings(
            "fixture:1", self.enterContext(fixture()), 10, 8000, 1)
        self.enterContext(patch("configuration.settings", return_value=config))
        self.enterContext(patch("diagnostics.settings", return_value=config))
        self.enterContext(patch("vault_backups.settings", return_value=replace(config, backup_copies=2)))
        self.enterContext(patch("auth.secret", return_value=secrets.token_urlsafe(24)))
        owner = auth.Owner(root / "owner.auth")
        with patch("builtins.print"):
            owner.enroll()
        workspace = root / "workspace"
        workspace.mkdir()
        source = workspace / "orchard.txt"
        source.write_text("Orchard harvest starts in April.", encoding="utf8")
        docs = DocumentIndex(workspace, root / "documents.db")
        mode = docs.index(source.name)
        self.assertIn("Indexed", mode)
        if self.live:
            print(mode)
        else:
            self.assertIn("hybrid", mode)
        memory = Memory(root / "memory.db")
        memory.remember("orchard", "Silver pear")
        self.token = secrets.token_urlsafe(32)
        base = "/api/v1"
        chat = base + "/conversations"
        with serve((owner, owner.login()), root, self.token, workspace) as self.port:
            self.assertEqual(self.request("/health", token="")["status"], "ok")
            self.request(base + "/ready", 401, token="")
            self.assertEqual(self.request(base + "/ready")["status"], "ready")
            self.request(base + "/chat", 422, method="POST", body={"question": self.token})
            grant = self.request(base + "/tokens", 201, method="POST", body={"scopes": ["chat"]})
            self.request(base + "/memories", 403, token=grant["token"])
            self.assertEqual(self.request(base + "/memories/orchard")["value"], "Silver pear")
            search = base + "/documents/search"
            matches = self.request(search, method="POST", body={"question": "orchard"})
            self.assertEqual(matches[0]["text"], source.read_text())
            frames = self.request(chat + "/stream", method="POST", body={"question": "What is 3 + 4?"})
            answer = "".join(f.get("delta", "") for f in frames)
            self.assertTrue(answer.strip() and frames[-1].get("done"))
            self.assertRegex(answer, re.compile(r"\b(7|seven)\b", re.I))
            if not self.live:
                self.assertEqual(answer, "Seven.")
            turn = chat + "/" + frames[-1]["id"]
            self.assertEqual(self.request(turn)[0]["answer"], answer)
            self.request(chat, 409, method="POST", body={"id": frames[-1]["id"], "revision": 0,
                                                       "question": "stale"})
            job = self.request(base + "/tasks", 202, method="POST", body={"question": "What is 4 + 5?"})
            until = time.monotonic() + 140
            while True:
                result = self.request(job)
                if result["status"] not in ("queued", "running", "pending"):
                    break
                self.assertLess(time.monotonic(), until)
                time.sleep(.1)
            self.assertEqual(result["status"], "completed")
            self.assertTrue(result["answer"].strip())
            self.assertRegex(result["answer"], re.compile(r"\b(9|nine)\b", re.I))
            if not self.live:
                self.assertEqual(result["answer"], "Nine.")
            self.request(base + "/session", 204, method="DELETE")
            self.request(turn, 401)
            self.request(base + "/chat", 401, method="POST", token=grant["token"], body={"question": "hello"})

        journal = vault.unseal((root / "audit.db").read_bytes(), "audit")
        self.assertIn(b"privacy", journal)
        for private in (self.token, grant["token"], "Silver pear", "What is 3 + 4?", "Orchard harvest"):
            self.assertNotIn(private.encode(), journal)
        vault_backups.run_daily(root)
        self.assertEqual(vault_backups.drill(root), 3)
        restored = root / "restored"
        restored.mkdir()
        for kind in ("memory", "conversations", "documents"):
            copy, = (root / "automatic").glob(kind + ".db.*.bak")
            self.assertNotIn(b"Orchard harvest", copy.read_bytes())
            self.assertNotIn(b"Silver pear", copy.read_bytes())
            self.assertNotIn(b"What is 3 + 4?", copy.read_bytes())
            vault.restore(copy, restored / (kind + ".db"), kind)
        old = self.token
        self.token = secrets.token_urlsafe(32)
        with serve((owner, owner.login()), restored, self.token, workspace) as self.port:
            self.request(turn, 401, token=old)
            self.assertEqual(self.request(turn)[0]["answer"], answer)
            self.assertEqual(self.request(base + "/memories/orchard")["value"], "Silver pear")
            self.assertEqual(self.request(base + "/tasks"), [])
            self.assertEqual(self.request(search, method="POST", body={"question": "orchard"}), matches)
            source.write_text("Updated orchard notes.", encoding="utf8")
            self.assertEqual(self.request(search, method="POST", body={"question": "orchard"}), [])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="use the configured local Ollama server")
    SystemJourney.live = parser.parse_args().live
    unittest.main(argv=["system_check.py"], verbosity=2)
