import socket
import ssl
import tempfile
import time
import unittest
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import api
import mobile
import phone_client


class MobileTests(unittest.TestCase):
    def setUp(self):
        self.options = SimpleNamespace(host="192.168.1.2", peer="192.168.1.3", scopes=["chat", "time"])
        owner = Mock()
        owner._load.return_value = {"salt": "test"}
        self.identity = owner, "test"
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("api.Memory", return_value=api.Memory(Path(folder) / "test.db")))
        self.generate = self.enterContext(patch("api.LocalProvider.generate", return_value="sample"))

    def client(self, scheme="https", peer=None):
        app = api.create_app(self.identity, "owner", mobile=self.options)
        return self.enterContext(TestClient(app, base_url=f"{scheme}://{self.options.host}:8443",
                                            client=(peer or self.options.peer, 1234),
                                            headers={"Authorization": "Bearer " + app.state.grant.token}))

    def test_lan_only(self):
        for ip in ("0.0.0.0", "127.0.0.1", "8.8.8.8", "::", "224.0.0.1"):
            with self.assertRaises(ValueError):
                mobile.private_ip(ip)
        self.assertEqual(mobile.private_ip(self.options.peer), self.options.peer)

    def test_mobile_boundaries(self):
        c = self.client()
        path = "/api/v1/time"
        self.assertEqual(c.get(path).status_code, 200)
        self.assertEqual(c.get(path, headers={"Authorization": "Bearer owner"}).status_code, 401)
        self.assertEqual(c.get(path, headers={"Origin": "https://192.168.1.2:8443"}).status_code, 403)
        for route in ("/docs", "/openapi.json", "/health", "/api/v1/tasks", "/api/v1/tokens",
                      "/api/v1/documents", "/api/v1/memories"):
            self.assertEqual(c.get(route).status_code, 403)
        for mode in ("documents", "memory"):
            r = c.post("/api/v1/chat", json={"question": "sample", "mode": mode})
            self.assertEqual(r.status_code, 403)
        self.generate.assert_not_called()

    def test_optional_context_only_for_chat(self):
        self.options.scopes.append("memory")
        c = self.client()
        with patch("api.SemanticMemory") as memory:
            memory.return_value.ask_local.return_value = "example"
            r = c.post("/api/v1/chat", json={"question": "sample", "mode": "memory"})
            self.assertEqual(r.json(), {"answer": "example"})
        self.assertEqual(c.get("/api/v1/memories").status_code, 403)

    def test_peer_and_transport(self):
        for c in (self.client("http"), self.client(peer="192.168.1.4")):
            self.assertEqual(c.get("/api/v1/time", headers={"X-Forwarded-For": self.options.peer,
                                                            "X-Forwarded-Proto": "https"}).status_code, 403)

    def test_https_pairing(self):
        self.options.host = self.options.peer = "127.0.0.1"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            server, code = mobile.prepare(self.identity, self.options, listener.getsockname()[1])
            thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(.05)
                self.assertTrue(server.started)
                parts = code.split(":")
                parts[2] = "0" * 64
                with self.assertRaises(ssl.SSLError):
                    phone_client.query(":".join(parts), "hello")
                self.generate.assert_not_called()
                self.assertTrue(phone_client.query(code, "/time"))
                self.assertEqual(phone_client.query(code, "hello"), "sample")
                with self.assertRaisesRegex(RuntimeError, "401"):
                    phone_client.query(code + "x", "/time")
                server.deadline = 0
                thread.join(3)
                self.assertFalse(thread.is_alive())
            finally:
                server.should_exit = True
                thread.join(3)
