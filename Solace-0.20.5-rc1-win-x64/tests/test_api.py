import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import api
from document_rag import DocumentIndex
from memory import Memory


class TestAPI(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.owner = Mock()
        self.owner._load.return_value = {"salt": "version"}
        self.now = 0
        self.memory = Memory(self.folder / "memory.db")
        self.enterContext(patch("api.Memory", return_value=self.memory))
        self.local = self.enterContext(patch("api.LocalProvider.generate", return_value="test answer"))
        self.token = "temporary-api-test"
        self.headers = {"Authorization": "Bearer " + self.token}
        app = api.create_app((self.owner, "version"), self.token, clock=lambda: self.now)
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8000",
                                                  client=("127.0.0.1", 12345)))
        self.base = "/api/v1"

    def test_owner_readiness(self):
        url = self.base + "/ready"
        _, client = self.grant(["chat"])
        with patch("diagnostics._model", return_value="ok") as model, patch("diagnostics._disk", return_value="ok"):
            self.assertEqual(self.client.get(url).status_code, 401)
            self.assertEqual(self.client.get(url, headers=client).status_code, 403)
            model.assert_not_called()
            self.assertEqual(self.client.get(url, headers=self.headers).status_code, 200)
            model.side_effect = TimeoutError("private")
            response = self.client.get(url, headers=self.headers)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("private", response.text)
            self.assertEqual(response.json()["checks"]["ollama"], "unavailable")
            self.assertEqual(self.client.get("/health").status_code, 200)

    def test_public_schema_and_local_docs(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        schema = self.client.get("/openapi.json").json()
        self.assertEqual(schema["openapi"], "3.0.3")
        self.assertTrue(schema["components"]["schemas"]["Job"]["properties"]["answer"]["nullable"])
        self.assertTrue(schema["paths"][self.base + "/chat"]["post"]["security"])
        docs = self.client.get("/docs").text
        self.assertIn("/swagger.js", docs)
        self.assertNotIn("https://", docs)
        self.assertNotIn(self.token, docs)
        self.assertEqual(self.client.get("/swagger.js").status_code, 200)

    def test_authentication_precedes_body_validation(self):
        for headers in ({}, {"Authorization": "Bearer wrong"}):
            r = self.client.post(self.base + "/chat", json={"extra": "private"}, headers=headers)
            self.assertEqual(r.status_code, 401)
            self.assertNotIn("private", r.text)
        self.local.assert_not_called()

    def test_local_chat_never_interprets_commands(self):
        r = self.client.post(self.base + "/chat", json={"question": "/forget topic"}, headers=self.headers)
        self.assertEqual(r.json(), {"answer": "test answer"})
        self.assertEqual(r.headers["cache-control"], "no-store")
        self.local.assert_called_once_with("/forget topic")

    def test_errors_do_not_echo_values(self):
        for payload in [{"question": " "}, {"question": "private", "mode": "cloud"},
                        {"question": "hello", "tools": "private"}, {"question": "x"*8001}]:
            r = self.client.post(self.base + "/chat", json=payload, headers=self.headers)
            self.assertEqual(r.status_code, 422)
            self.assertNotIn("private", r.text)
        r = self.client.post(self.base + "/chat", json={"question": "x"*70000}, headers=self.headers)
        self.assertEqual(r.status_code, 413)
        self.local.side_effect = RuntimeError("private details")
        r = self.client.post(self.base + "/chat", json={"question": "test"}, headers=self.headers)
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("private", r.text)

    def test_error_reference_is_owner_only(self):
        _, client = self.grant(["chat"])
        self.local.side_effect = TimeoutError("private")
        with patch("api.error_tracking.capture", return_value=42) as capture:
            for headers in (self.headers, client):
                r = self.client.post(self.base + "/chat", json={"question": "test"}, headers=headers)
                self.assertEqual(r.status_code, 503)
                self.assertNotIn("private", r.text)
                self.assertEqual(r.headers.get("X-Error-ID"), "42" if headers == self.headers else None)
                self.assertEqual(capture.call_args.args[0], "api")

    def test_privacy_headers_on_denials_and_failures(self):
        self.local.side_effect = RuntimeError("private")
        for headers, status in [({}, 401), ({"Origin": "https://example.invalid"}, 403),
                                (self.headers, 503)]:
            response = self.client.post(self.base + "/chat", headers=headers, json={"question": "hello"})
            self.assertEqual(response.status_code, status)
            for name, value in [("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"),
                                ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer")]:
                self.assertEqual(response.headers[name], value)

    def test_credentials_stay_out_of_processing(self):
        with patch("api.DocumentIndex") as docs, patch("api.speech_input.synthesize") as speak:
            for path in ("/chat", "/chat/stream", "/conversations", "/conversations/stream",
                         "/tasks", "/documents/search", "/speech/synthesize"):
                field = "text" if path == "/speech/synthesize" else "question"
                r = self.client.post(self.base + path, headers=self.headers, json={field: self.token})
                self.assertEqual(r.status_code, 422, path)
                self.assertNotIn(self.token, r.text)
            docs.assert_not_called()
            speak.assert_not_called()
        self.local.assert_not_called()
        self.assertEqual(self.client.get(self.base + "/tasks", headers=self.headers).json(), [])
        self.assertFalse((self.folder / "conversations.db").exists())

    def test_scoped_history_credential_check(self):
        _, headers = self.grant(["chat"])
        token = headers["Authorization"].split()[1]
        for value in (token, "sample-cloud-key"):
            body = {"question": "continue", "history": [{"question": "hello", "answer": value}]}
            with patch.dict("os.environ", GEMINI_API_KEY="sample-cloud-key"):
                r = self.client.post(self.base + "/chat", headers=headers, json=body)
            self.assertEqual(r.status_code, 422)
            self.assertNotIn(value, r.text)
        self.local.assert_not_called()

    def test_host_and_origin(self):
        for header, expected in [({"Host": "other.invalid"}, 400),
                                 ({"Origin": "https://other.invalid"}, 403)]:
            r = self.client.get(self.base + "/memories", headers=self.headers | header)
            self.assertEqual(r.status_code, expected)

    def test_read_only_memory(self):
        self.memory.remember("language", "Python")
        path = self.base + "/memories"
        self.assertEqual(self.client.get(path, headers=self.headers).json(), ["language"])
        self.assertEqual(self.client.get(path+"/language", headers=self.headers).json(), {"value":"Python"})
        self.assertEqual(self.client.get(path+"/missing", headers=self.headers).status_code, 404)
        self.assertEqual(self.client.delete(path+"/language", headers=self.headers).status_code, 405)
        with patch("api.route_allowed", return_value=False):
            self.assertEqual(self.client.get(path, headers=self.headers).status_code, 403)

    def test_search_returns_passage_with_location(self):
        embed = Mock()
        embed.embed.return_value = [[1, 0]]
        docs = DocumentIndex(self.folder, self.folder / "docs.db", embed)
        (self.folder / "plan.md").write_text("Atlas launches in April")
        docs.index("plan.md")
        with patch("api.DocumentIndex", return_value=docs):
            path = self.base + "/documents"
            self.assertEqual(self.client.get(path, headers=self.headers).json(), ["plan.md"])
            r = self.client.post(path+"/search", json={"question":"Atlas"}, headers=self.headers)
            self.assertEqual(r.json()[0]["location"], "line 1")
            self.assertIn("April", r.json()[0]["text"])

    def test_session_task_lifecycle(self):
        path = self.base + "/tasks"
        r = self.client.post(path, json={"question": "synthetic"}, headers=self.headers)
        self.assertEqual(r.status_code, 202)
        task = r.headers["location"]
        for _ in range(50):
            job = self.client.get(task, headers=self.headers).json()
            if job["status"] == "completed":
                break
            time.sleep(.01)
        self.assertEqual(job["answer"], "test answer")
        self.assertNotIn("test answer", self.client.get(path, headers=self.headers).text)
        self.assertEqual(self.client.delete(task, headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get(task, headers=self.headers).status_code, 404)
        self.assertFalse((self.folder / "tasks.db").exists())

    def test_expiry_denies_access(self):
        self.now = 300
        self.assertEqual(self.client.get(self.base + "/time", headers=self.headers).status_code, 401)

    def test_password_change_invalidates_token(self):
        self.owner._load.return_value = {"salt": "changed"}
        self.assertEqual(self.client.get(self.base + "/memories", headers=self.headers).status_code, 401)

    def test_lock(self):
        self.assertEqual(self.client.delete(self.base + "/session", headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get(self.base + "/memories", headers=self.headers).status_code, 401)

    def grant(self, scopes, ttl=120):
        response = self.client.post(self.base + "/tokens", headers=self.headers,
                                    json={"scopes": scopes, "ttl_seconds": ttl})
        self.assertEqual(response.status_code, 201)
        grant = response.json()
        return grant["id"], {"Authorization": "Bearer " + grant["token"]}

    def test_issue_list_revoke(self):
        key, headers = self.grant(["time"])
        path = self.base + "/tokens"
        listing = self.client.get(path, headers=self.headers)
        self.assertEqual(listing.json(), [{"id": key, "remaining_seconds": 120, "scopes": ["time"]}])
        self.assertEqual(self.client.get(self.base + "/time", headers=headers).status_code, 200)
        self.assertEqual(self.client.get(self.base + "/memories", headers=headers).status_code, 403)
        self.assertEqual(self.client.delete(path + "/" + key, headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get(self.base + "/time", headers=headers).status_code, 401)

    def test_client_cannot_manage_session_or_tasks(self):
        key, headers = self.grant(["chat", "memory", "documents", "time"])
        for method, route, body in [
            ("POST", "/tokens", {"scopes": ["chat"]}), ("GET", "/tokens", None),
            ("DELETE", "/tokens/" + key, None), ("DELETE", "/session", None),
            ("POST", "/tasks", {"question": "hello"}), ("GET", "/tasks", None),
            ("GET", "/tasks/1", None), ("DELETE", "/tasks/1", None)
        ]:
            response = self.client.request(method, self.base + route, headers=headers, json=body)
            self.assertEqual(response.status_code, 403, route)
        self.local.assert_not_called()

    def test_chat_requires_data_scope(self):
        _, headers = self.grant(["chat"])
        for mode in ("memory", "documents"):
            r = self.client.post(self.base + "/chat", headers=headers, json={"question": "x", "mode": mode})
            self.assertEqual(r.status_code, 403)
        self.local.assert_not_called()
        self.assertEqual(self.client.post(self.base + "/chat", headers=headers,
                                          json={"question": "x"}).status_code, 200)

    def test_data_scopes(self):
        _, headers = self.grant(["memory"])
        self.assertEqual(self.client.get(self.base + "/memories", headers=headers).status_code, 200)
        with patch("api.DocumentIndex") as index:
            self.assertEqual(self.client.get(self.base + "/documents", headers=headers).status_code, 403)
            self.assertEqual(self.client.post(self.base + "/documents/search", headers=headers,
                                              json={"question": "x"}).status_code, 403)
            index.assert_not_called()
            _, headers = self.grant(["documents"])
            index.return_value.list_names.return_value = ["sample"]
            self.assertEqual(self.client.get(self.base + "/documents", headers=headers).json(), ["sample"])
            self.assertEqual(self.client.get(self.base + "/memories/key", headers=headers).status_code, 403)

    def test_token_validation(self):
        for body in [{"scopes": []}, {"scopes": ["owner"]}, {"scopes": ["time"], "ttl_seconds": 301},
                     {"scopes": ["time"], "ttl_seconds": 0}, {"scopes": ["time"], "admin": True}]:
            self.assertEqual(self.client.post(self.base + "/tokens", headers=self.headers,
                                              json=body).status_code, 422)

    def test_expiry_during_generation(self):
        _, headers = self.grant(["chat"], 10)
        self.local.side_effect = lambda question: setattr(self, "now", 10) or "private answer"
        response = self.client.post(self.base + "/chat", headers=headers, json={"question": "x"})
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("private answer", response.text)

    def test_clients_cannot_extend_owner_session(self):
        self.now = 200
        _, headers = self.grant(["time"], 300)
        self.now = 499
        self.assertEqual(self.client.get(self.base + "/time", headers=headers).status_code, 200)
        self.now = 500
        self.assertEqual(self.client.get(self.base + "/time", headers=headers).status_code, 401)
        self.assertEqual(self.client.get(self.base + "/time", headers=self.headers).status_code, 401)

    def test_web_shell_and_headers(self):
        for path in ("/", "/app.js", "/app.css"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertNotIn(self.token, response.text)
        self.assertEqual(self.client.get("/api.py").status_code, 401)

    def test_session_check_does_not_refresh_owner(self):
        path = self.base + "/session"
        self.assertEqual(self.client.get(path).status_code, 401)
        _, headers = self.grant(["chat"])
        self.assertEqual(self.client.get(path, headers=headers).json(), {"owner": False, "scopes": ["chat"]})
        self.now = 299
        self.assertTrue(self.client.get(path, headers=self.headers).json()["owner"])
        self.now = 300
        self.assertEqual(self.client.get(path, headers=self.headers).status_code, 401)

    def test_saved_chat_round_trip(self):
        from conversations import Conversations
        path = self.base + "/conversations"
        def post(**body):
            return self.client.post(path, headers=self.headers, json=body)
        first = post(question="My pet is Clover").json()
        key = first["id"]
        store = Conversations(self.folder)
        self.assertNotIn(b"Clover", store.path.read_bytes())
        self.assertEqual(store.read(key)[0]["question"], "My pet is Clover")
        self.assertEqual(self.client.get(path, headers=self.headers).json()[0]["title"], "My pet is Clover")
        with patch("api.LocalProvider") as provider:
            provider.return_value.generate.return_value = "Clover"
            follow = post(question="What is its name?", id=key, revision=1)
            self.assertEqual(follow.json()["revision"], 2)
            provider.assert_called_once_with([{"role":"user", "content":"My pet is Clover"},
                                              {"role":"assistant", "content":"test answer"}])
        self.assertEqual(post(question="stale", id=key, revision=1).status_code, 409)
        route = path + "/" + key
        self.assertEqual(len(self.client.get(route, headers=self.headers).json()), 2)
        self.assertEqual(self.client.delete(route, headers=self.headers).status_code, 204)
        self.assertEqual(post(question="stale", id=key, revision=2).status_code, 404)
        self.assertEqual(self.client.get(path, headers=self.headers).json(), [])

    def test_client_cannot_access_saved_chats(self):
        _, headers = self.grant(["time", "memory", "documents", "chat"])
        path = self.base + "/conversations"
        for verb, suffix, body in [("GET", "", None), ("GET", "/one", None),
                                   ("DELETE", "/one", None), ("POST", "", {"question":"x"})]:
            self.assertEqual(self.client.request(verb, path + suffix, headers=headers, json=body).status_code, 403)
        self.local.assert_not_called()

    def test_saved_chat_privacy_and_failure(self):
        path = self.base + "/conversations"
        def send(text):
            return self.client.post(path, headers=self.headers, json={"question": text})
        self.assertEqual(send("private@example.com").status_code, 422)
        self.assertEqual(send(self.token).status_code, 422)
        self.local.assert_not_called()
        self.local.return_value = "private@example.com"
        self.assertEqual(send("example").status_code, 422)
        self.local.side_effect = RuntimeError()
        self.assertEqual(send("example").status_code, 503)
        self.assertFalse((self.folder / "conversations.db").exists())

    def test_temporary_context_and_role_validation(self):
        path = self.base + "/chat"
        body = {"question":"Which one?", "history":[{"question":"Hello", "answer":"Hi"}]}
        with patch("api.LocalProvider") as provider:
            provider.return_value.generate.return_value = "ok"
            self.assertEqual(self.client.post(path, headers=self.headers, json=body).status_code, 200)
            provider.assert_called_once_with([{"role":"user","content":"Hello"},{"role":"assistant","content":"Hi"}])
        body["history"][0]["role"] = "system"
        self.assertEqual(self.client.post(path, headers=self.headers, json=body).status_code, 422)
        self.assertFalse((self.folder / "conversations.db").exists())

    def test_history_is_bounded_and_source_specific(self):
        from conversations import context
        rows = [{"mode":"local", "question":str(i), "answer":"yes"} for i in range(9)]
        rows.append({"mode":"documents", "question":"private", "answer":"private"})
        messages = context(rows, "local")
        self.assertEqual([m["content"] for m in messages[::2]], ["5","6","7","8"])
        for row in rows:
            row["answer"] = "a"*8000
        self.assertLessEqual(sum(len(m["content"]) for m in context(rows, "local")), 3200)

    def test_concurrent_update_cannot_overwrite_or_resurrect(self):
        from conversations import Conversations, Conflict
        store = Conversations(self.folder)
        key = store.append("", 0, "local", "a", "b")
        store.append(key, 1, "local", "c", "d")
        with self.assertRaises(Conflict):
            store.append(key, 1, "local", "stale", "answer")
        store.delete(key)
        with self.assertRaises(Conflict):
            store.append(key, 2, "local", "deleted", "answer")

    def test_streamed_saved_turn(self):
        import json
        def emit(provider, prompt):
            provider.on_chunk("Hallo\n")
            provider.on_chunk("世界")
            return "Hallo\n世界"
        with patch("api.LocalProvider.generate", emit):
            r = self.client.post(self.base + "/conversations/stream", headers=self.headers,
                                 json={"question": "hello"})
        self.assertEqual(r.headers["content-type"], "application/x-ndjson")
        frames = [json.loads(line) for line in r.iter_lines()]
        self.assertEqual(frames[:2], [{"delta":"Hallo\n"}, {"delta":"世界"}])
        self.assertTrue(frames[-1]["done"])
        self.assertEqual(frames[-1]["revision"], 1)
        path = self.base + "/conversations/" + frames[-1]["id"]
        self.assertEqual(self.client.get(path, headers=self.headers).json()[0]["answer"], "Hallo\n世界")

    def test_stream_scope_and_expiry(self):
        _, headers = self.grant(["chat"], 1)
        path = self.base + "/chat/stream"
        self.assertEqual(self.client.post(path, headers=headers,
                         json={"question":"hello", "mode":"memory"}).status_code, 403)
        self.assertEqual(self.client.post(self.base + "/conversations/stream", headers=headers,
                         json={"question":"hello"}).status_code, 403)
        self.local.side_effect = lambda prompt: setattr(self, "now", 1) or "hidden"
        r = self.client.post(path, headers=headers, json={"question":"hello"})
        self.assertIn("401", r.text)
        self.assertNotIn("hidden", r.text)

    def test_stream_failure_never_saves_partial(self):
        def interrupted(provider, prompt):
            provider.on_chunk("partial")
            raise RuntimeError("private failure")
        with patch("api.LocalProvider.generate", interrupted):
            r = self.client.post(self.base + "/conversations/stream", headers=self.headers,
                                 json={"question":"hello"})
        self.assertIn('"error": 503', r.text)
        self.assertNotIn("private failure", r.text)
        self.assertNotIn('"done"', r.text)
        self.assertFalse((self.folder / "conversations.db").exists())

    def test_stream_privacy_and_conflict(self):
        path = self.base + "/conversations/stream"
        r = self.client.post(path, headers=self.headers, json={"question":"hello", "revision":1})
        self.assertEqual(r.status_code, 409)
        self.local.assert_not_called()
        self.local.return_value = "hidden@example.com"
        r = self.client.post(path, headers=self.headers, json={"question":"hello"})
        self.assertIn('"error": 422', r.text)
        self.assertFalse((self.folder / "conversations.db").exists())

    def test_stream_document_suffix(self):
        def command(_, provider):
            provider.on_chunk("Answer")
            return "Answer\nRetrieved sources:\n[1] sample"
        with patch("api.DocumentIndex") as index:
            index.return_value.command.side_effect = command
            r = self.client.post(self.base + "/chat/stream", headers=self.headers,
                                 json={"question":"hello", "mode":"documents"})
        import json
        frames = [json.loads(line) for line in r.iter_lines()]
        self.assertEqual("".join(f["delta"] for f in frames[:-1]), "Answer\nRetrieved sources:\n[1] sample")
        self.assertTrue(frames[-1]["done"])

    def test_ollama_frames(self):
        from io import BytesIO
        provider = api.LocalProvider()
        pieces = []
        provider.on_chunk = pieces.append
        first = b'{"message":{"content":"one"}}\n'
        last = b'{"message":{"content":"two"},"done":true}\n'
        self.assertEqual(provider._stream(BytesIO(first + last)), "onetwo")
        self.assertEqual(pieces, ["one", "two"])
        for data in [first, first + b'{"error":"failure"}\n',
                     first + b'{"message":{"tool_calls":[1]},"done":true}\n']:
            with self.assertRaises(RuntimeError):
                provider._stream(BytesIO(data))

    def speak(self, headers=None, audio=bytes(8000), mime="application/octet-stream"):
        return self.client.post(self.base + "/speech", content=audio,
                                headers=(self.headers if headers is None else headers) | {"Content-Type":mime})

    def test_speech_scopes(self):
        _, time_only = self.grant(["time"])
        _, chat = self.grant(["chat"])
        with patch("speech_input.transcribe", return_value="test draft") as recognize:
            self.assertEqual(self.speak({}).status_code, 401)
            self.assertEqual(self.speak(time_only).status_code, 403)
            recognize.assert_not_called()
            response = self.speak(chat)
            self.assertEqual(response.json(), {"text":"test draft"})
            self.assertEqual(response.headers["cache-control"], "no-store")
            recognize.assert_called_once_with(bytes(8000))
        self.local.assert_not_called()
        self.assertFalse((self.folder / "conversations.db").exists())

    def test_speech_bounds(self):
        with patch("speech_input.transcribe") as recognize:
            for size, status in [(20,422), (8001,422), (960002,413)]:
                self.assertEqual(self.speak(audio=bytes(size)).status_code, status)
            self.assertEqual(self.speak(mime="audio/webm").status_code, 415)
            recognize.assert_not_called()
            recognize.return_value = "ok"
            self.assertEqual(self.speak(audio=bytes(960000)).status_code, 200)

    def test_speech_failures(self):
        import speech_input
        with patch("speech_input.transcribe", return_value="") as recognize:
            self.assertEqual(self.speak().status_code, 422)
            recognize.side_effect = speech_input.SpeechBusy()
            self.assertEqual(self.speak().status_code, 429)
            recognize.side_effect = RuntimeError("sensitive detail")
            response = self.speak()
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("sensitive detail", response.text)

    def test_speech_expiry(self):
        _, headers = self.grant(["chat"], 1)
        with patch("speech_input.transcribe", side_effect=lambda audio: setattr(self, "now", 1) or "draft"):
            response = self.speak(headers)
            self.assertEqual(response.status_code, 401)
            self.assertNotIn("draft", response.text)

    def test_voice_output_permissions(self):
        path = self.base + "/speech/synthesize"
        _, time_only = self.grant(["time"])
        _, chat = self.grant(["chat"])
        with patch("speech_input.synthesize", return_value=b"sample") as render:
            for headers, status in [({}, 401), (time_only, 403)]:
                self.assertEqual(self.client.post(path, headers=headers, json={"text":"hello"}).status_code, status)
            render.assert_not_called()
            for headers in (self.headers, chat):
                response = self.client.post(path, headers=headers, json={"text":"hello", "rate":2})
                self.assertEqual(response.content, b"sample")
                self.assertEqual(response.headers["content-type"], "audio/wav")
                self.assertEqual(response.headers["cache-control"], "no-store")
                render.assert_called_with("hello", 2, "")
        self.local.assert_not_called()
        self.assertFalse((self.folder / "conversations.db").exists())

    def test_voice_output_validation(self):
        with patch("speech_input.synthesize") as render:
            for body in ({"text":" "}, {"text":"x"*1201}, {"text":"a", "rate":3},
                         {"text":"a", "rate":True}, {"text":"a", "file":"test.wav"}):
                r = self.client.post(self.base + "/speech/synthesize", headers=self.headers, json=body)
                self.assertEqual(r.status_code, 422)
            render.assert_not_called()

    def test_voice_output_expiry_and_errors(self):
        import speech_input
        path = self.base + "/speech/synthesize"
        _, headers = self.grant(["chat"], 1)
        with patch("speech_input.synthesize") as render:
            for failure, status in [(speech_input.SpeechBusy(), 429), (RuntimeError("private"), 503)]:
                render.side_effect = failure
                r = self.client.post(path, headers=headers, json={"text":"private"})
                self.assertEqual(r.status_code, status)
                self.assertNotIn("private", r.text)
            render.side_effect = lambda *args: setattr(self, "now", 1) or b"secret"
            r = self.client.post(path, headers=headers, json={"text":"private"})
            self.assertEqual(r.status_code, 401)
            self.assertNotIn(b"secret", r.content)

    def test_voice_output_plain_text_pipe(self):
        import speech_input
        text = "<speak>café</speak>\n$example"
        with patch("speech_input.subprocess.run") as run:
            run.return_value.stdout = b"RIFF0000WAVE" + bytes(100)
            self.assertEqual(speech_input.synthesize(text, -2), run.return_value.stdout)
            self.assertEqual(run.call_args.kwargs["input"], ("-2\n" + text).encode())
            self.assertNotIn(text, str(run.call_args.args))
            run.return_value.stdout = b"invalid"
            with self.assertRaises(ValueError):
                speech_input.synthesize(text, 0)

    def test_wake_permissions_and_limits(self):
        _, denied = self.grant(["time"])
        _, allowed = self.grant(["chat"])
        def send(headers, size=16000):
            return self.client.post(self.base + "/speech/wake", content=bytes(size),
                                    headers=headers | {"Content-Type":"application/octet-stream"})
        with patch("speech_input.wake_match", return_value=True) as detect:
            self.assertEqual(send({}).status_code, 401)
            self.assertEqual(send(denied).status_code, 403)
            self.assertEqual(send(allowed, 128002).status_code, 413)
            self.assertEqual(send(allowed, 8001).status_code, 422)
            detect.assert_not_called()
            self.assertEqual(send(allowed).json(), {"matched": True})
            detect.return_value = False
            self.assertEqual(send(allowed).json(), {"matched": False})
        self.local.assert_not_called()
        self.assertFalse((self.folder / "conversations.db").exists())

    def test_wake_checks_do_not_extend_owner_session(self):
        self.now = 299
        with patch("speech_input.wake_match", return_value=False):
            r = self.client.post(self.base + "/speech/wake", content=bytes(16000),
                                 headers=self.headers | {"Content-Type":"application/octet-stream"})
            self.assertEqual(r.json(), {"matched": False})
        self.now = 300
        self.assertEqual(self.client.get(self.base + "/session",headers=self.headers).status_code, 401)

    def test_wake_worker_fails_closed(self):
        import speech_input
        with patch("speech_input._run", return_value=b"match") as worker:
            self.assertTrue(speech_input.wake_match(b"pcm"))
            worker.assert_called_once_with("recognize.ps1", b"pcm", "-WakeOnly")
            worker.return_value = b"Hey Solace"
            with self.assertRaises(ValueError):
                speech_input.wake_match(b"pcm")

    def test_preferences_owner_only_encrypted_round_trip(self):
        from voice_preferences import Preferences
        path = self.base + "/speech/preferences"
        _, client = self.grant(["chat"])
        self.assertEqual(self.client.get(path, headers=client).status_code, 403)
        self.assertEqual(self.client.post(path, headers=client, json={}).status_code, 403)
        self.assertEqual(self.client.get(path, headers=self.headers).json(), Preferences().model_dump())
        prefs = {"voice":"Example desktop voice", "rate":1, "volume":42}
        with patch("speech_input.voices", return_value=[prefs["voice"]]):
            self.assertEqual(self.client.post(path, headers=self.headers, json=prefs).json(), prefs)
        file = self.folder / "voice.settings"
        self.assertNotIn(b"Example desktop voice", file.read_bytes())
        self.assertEqual(Preferences.load(file).model_dump(), prefs)
        self.assertEqual(self.client.get(path, headers=self.headers).json(), prefs)
        self.assertEqual(self.client.post(path, headers=self.headers, json={}).json(), Preferences().model_dump())

    def test_invalid_preferences_rejected(self):
        with patch("speech_input.voices", return_value=["Speaker"]):
            for body in ({"voice":"unknown"}, {"autoSpeak":True}, {"barge":True}, {"volume":-1},
                         {"volume":101}, {"volume":False}, {"rate":"2"}, {"rate":3}):
                reply = self.client.post(self.base + "/speech/preferences", headers=self.headers, json=body)
                self.assertEqual(reply.status_code, 422)
        self.assertFalse((self.folder / "voice.settings").exists())

    def test_voice_catalog_and_selection(self):
        path = self.base + "/speech/"
        _, chat = self.grant(["chat"])
        _, limited = self.grant(["time"])
        with patch("speech_input.voices", return_value=("Speaker",)), \
             patch("speech_input.synthesize", return_value=b"sample") as render:
            self.assertEqual(self.client.get(path+"voices", headers=limited).status_code, 403)
            self.assertEqual(self.client.get(path+"voices", headers=chat).json(), ["Speaker"])
            self.assertEqual(self.client.post(path+"synthesize", headers=chat,
                             json={"text":"hi","voice":"unknown"}).status_code, 422)
            render.assert_not_called()
            self.assertEqual(self.client.post(path+"synthesize", headers=chat,
                             json={"text":"hi","voice":"Speaker","rate":-1}).content, b"sample")
            render.assert_called_once_with("hi", -1, "Speaker")
