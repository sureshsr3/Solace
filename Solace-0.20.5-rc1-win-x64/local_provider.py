import json
import base64
import http.client
from contextlib import closing
import configuration
from job_context import interruptible
from evidence import EVIDENCE_RULES
from session_cache import cached
from recovery import SERVICES, InterruptedStream, ServiceError


class LocalProvider:

    def __init__(self, history=()):
        self.history = history
        self.on_chunk = None
        self.model = configuration.settings().chat_model
        self.requests = 0

    def generate(self, prompt, *, style=""):

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a personal AI assistant. "
                        "You have no internet or computer tools. "
                        "Do not claim to execute actions. "
                        "Be accurate and acknowledge uncertainty. "
                        "When given a structured evidence request, " + EVIDENCE_RULES
                    )
                },
                *self.history,
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            "stream": self.on_chunk is not None,
            "options": {
                "temperature": 0.3,
                "num_ctx": 4096,
                "num_predict": 1024
            }
        }

        if style:
            payload["messages"][0]["content"] += "\n" + style
        return cached("local", payload, lambda: SERVICES["local"].call(
            lambda: self._request(payload)), question=prompt)

    def vision(self, image, question):
        payload = {
            "model": configuration.VISION_MODEL,
            # Moondream expects the image before the question, with no trailing space.
            "raw": True,
            "prompt": f"[img-0]\n\nQuestion: {question}\n\nAnswer:",
            "images": [base64.b64encode(image).decode("ascii")],
            "stream": False,
            "options": {"temperature": 0, "num_predict": 256},
            "keep_alive": 0,
        }
        return self._request(payload)

    def propose_steps(self, instructions, goal):
        return self._structured(instructions, goal, {"type": "array", "items": {"type": "string"}, "maxItems": 8})

    def answer_page(self, question, passages):
        instructions = EVIDENCE_RULES + (
            " Return JSON with answer (concise plain text) and sources (one to four integer passage IDs "
            "supporting your answer). If the requested fact is missing, return an empty sources list. "
            "Do not include citations in the answer. Use only the supplied page."
        )
        data = json.dumps({"question": question, "untrusted_evidence": passages}, ensure_ascii=False)
        return self._structured(instructions, data, {
            "type": "object", "required": ["answer", "sources"],
            "properties": {"answer": {"type": "string"},
                           "sources": {"type": "array", "items": {"type": "integer"}, "maxItems": 4}},
            "additionalProperties": False,
        })

    def compare_pages(self, question, passages):
        instructions = EVIDENCE_RULES + (
            " Compare the supplied pages to answer the question. Return a JSON array of up to five "
            "concise findings. Each finding must cite the integer passage IDs supporting it in sources. "
            "Use id, not page, for citations. Cover multiple pages. Identify agreement and differences "
            "when supported. Attribute conflicting claims to their pages without guessing which is true. "
            "Do not include citation markers in the prose. Return [] if fewer than two pages are relevant."
        )
        data = json.dumps({"question": question, "untrusted_evidence": passages}, ensure_ascii=False)
        return self._structured(instructions, data, {
            "type": "array", "maxItems": 5, "items": {
                "type": "object", "required": ["finding", "sources"],
                "properties": {"finding": {"type": "string"},
                               "sources": {"type": "array", "minItems": 1, "maxItems": 4,
                                           "items": {"type": "integer"}}},
                "additionalProperties": False,
            },
        })

    def additional_tools(self, instructions, request, names, remaining):
        return self._structured(instructions, request, {
            "type": "array", "maxItems": min(remaining, len(names)),
            "items": {"type": "string", "enum": sorted(names)},
        })

    def review_run(self, request, plan, evidence):
        instructions = EVIDENCE_RULES + (
            " Evaluate a past run against the original request. Do not perform the request. "
            "Return supported only if all requested information is present. Return partial if some "
            "parts are missing, or insufficient if no useful answer is supported. "
            "A tool being listed does not mean it ran. Cite the integer step numbers of relevant "
            "results in steps. Never cite missing results. "
            "Explain what was covered and what is missing in one short sentence. "
            "Do not give commands or suggest actions."
        )
        data = json.dumps({"question": request, "planned_tools": plan,
                           "untrusted_evidence": evidence}, ensure_ascii=False)
        return self._structured(instructions, data, {
            "type": "object", "required": ["verdict", "reason", "steps"],
            "properties": {
                "verdict": {"type": "string", "enum": ["supported", "partial", "insufficient"]},
                "reason": {"type": "string"},
                "steps": {"type": "array", "items": {"type": "integer"}, "maxItems": 4},
            },
            "additionalProperties": False,
        })

    def choose_team(self, instructions, task, choices):
        return self._structured(instructions, task, {
            "type": "object", "required": ["workflow"],
            "properties": {"workflow": {"type": "string", "enum": list(choices)}},
            "additionalProperties": False,
        })

    def ballot(self, instructions, task):
        return self._structured(instructions, task, {
            "type": "object", "required": ["conclusion", "support"],
            "properties": {"conclusion": {"type": "string"}, "support": {"type": "string"}},
            "additionalProperties": False,
        })

    def skill_reports(self, request):
        instructions = (
            "Classify a read-only request about this assistant. Return only the report names "
            "needed to answer it. Use /resources for CPU, RAM, latency or system load, "
            "/recovery for retries or service failures, /cache for cache statistics, "
            "/tasks for background job statuses, /schedules for scheduled jobs, "
            "/permissions for allowed actions. Return an empty list for unrelated, ambiguous "
            "or action requests, including requests to change settings. Do not execute anything. "
            'Examples: "Show CPU usage" -> {"reports":["/resources"]}. '
            '"Show upcoming jobs" -> {"reports":["/schedules"]}. '
            '"Show cache and task status" -> {"reports":["/cache","/tasks"]}. '
            '"Delete jobs" -> {"reports":[]}.'
        )
        from permissions import PLUGIN_REPORTS
        raw = self._structured(instructions, request, {
            "type": "object", "required": ["reports"], "additionalProperties": False,
            "properties": {"reports": {"type": "array", "maxItems": len(PLUGIN_REPORTS),
                            "items": {"type": "string", "enum": sorted(PLUGIN_REPORTS)}}},
        })
        if not isinstance(raw, str) or len(raw) > 512:
            raise ValueError
        result = json.loads(raw)
        if not isinstance(result, dict) or set(result) != {"reports"}:
            raise ValueError
        return result["reports"]

    def role_response(self, instructions, payload):
        return self._structured(instructions, payload, {
            "type": "object", "required": ["response"],
            "properties": {"response": {"type": "string"}},
            "additionalProperties": False,
        })

    def _structured(self, instructions, goal, schema):
        """Isolated structured request without chat history, streaming or caching."""
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": instructions},
                         {"role": "user", "content": goal}],
            "stream": False,
            "format": schema,
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 768},
            "keep_alive": 0,
        }
        return SERVICES["local"].call(lambda: self._request(payload))

    def _request(self, payload):
        self.requests += 1
        connection = http.client.HTTPConnection(
            configuration.HOST,
            configuration.settings().ollama_port,
            timeout=configuration.settings().timeout
        )

        with interruptible(connection):
            connection.request(
                "POST",
                "/api/generate" if payload.get("raw") else "/api/chat",
                body=json.dumps(payload),
                headers={
                    "Content-Type": "application/json"
                }
            )

            with closing(connection.getresponse()) as response:
                if response.status != 200:
                    raise ServiceError(response)
                if payload["stream"]:
                    return self._stream(response)
                body = response.read()
                if not body:
                    raise http.client.IncompleteRead(b"")
                data = json.loads(body)

            if payload.get("raw"):
                if data.get("error") or not data.get("done") or not data["response"].strip():
                    raise RuntimeError("Incomplete vision response")
                return data["response"]
            if "error" in data or data["message"].get("tool_calls"):
                raise RuntimeError("Unexpected local response")
            if data.get("done") is not True:
                raise http.client.IncompleteRead(b"")
            return data["message"]["content"]

    def _stream(self, response):
        parts = []
        try:
            while True:
                line = response.readline(65537)
                if not line:
                    # A clean EOF without a final frame is still a truncated reply.
                    raise http.client.IncompleteRead(b"")
                if len(line) > 65536:
                    raise RuntimeError("Incomplete local stream")
                frame = json.loads(line)
                message = frame.get("message", {})
                if "error" in frame or message.get("tool_calls"):
                    raise RuntimeError("Unexpected local response")
                text = message.get("content", "")
                if not isinstance(text, str):
                    raise RuntimeError("Invalid local response")
                if text:
                    parts.append(text)
                    self.on_chunk(text)
                if frame.get("done") is True:
                    if not parts:
                        raise RuntimeError("Empty local response")
                    return "".join(parts)
        except Exception as exc:
            # Retrying after visible output would duplicate the beginning.
            if parts:
                raise InterruptedStream("Interrupted local stream") from exc
            raise
