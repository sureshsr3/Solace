"""One bounded, in-memory tool run per authenticated terminal session."""
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json

from evidence import suspicious
from privacy import sensitive

CURRENT = ContextVar("agent_context", default=None)
USAGE = "Use /context show, /context review, /context correct, /context ask <question> or /context clear."


@dataclass
class WorkingMemory:
    request: str = ""
    started: str = ""
    plan: tuple = ()
    results: list = field(default_factory=list)
    shortened: set = field(default_factory=set)
    status: str = ""
    correction_start: int | None = None

    def clear(self):
        self.request = self.started = self.status = ""
        self.plan = ()
        self.results.clear()
        self.shortened.clear()
        self.correction_start = None

    def begin(self, request, plan):
        self.clear()
        self.request = request
        self.started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.plan = tuple(plan)
        self.status = "running"

    def record(self, output):
        if not self.plan or len(self.results) >= len(self.plan):
            return
        text = " ".join(output.split())
        if not text.isprintable() or sensitive(text) or suspicious(text):
            text = ""
        elif len(text) > 1600:
            self.shortened.add(len(self.results) + 1)
            text = text[:1599] + "…"
        self.results.append(text)

    def show(self):
        lines = [f"Agent snapshot | {self.started} | {self.status}", f"Request: {self.request}"]
        for i, name in enumerate(self.plan):
            if i + 1 == self.correction_start:
                lines.append("Approved correction")
            if i < len(self.results):
                text = self.results[i] or "[output withheld or empty]"
                lines.append(f"{i+1}. {name} completed\n> {text}")
            else:
                state = "not completed" if i == len(self.results) else "not run"
                lines.append(f"{i+1}. {name} {state}")
        return "\n".join(lines)

    def _evidence(self):
        for index, text in enumerate(self.results):
            if not text or sensitive(text) or suspicious(text):
                continue
            excerpt = text.encode("utf-8")[:4800 // len(self.results)].decode("utf-8", "ignore")
            yield index + 1, self.plan[index], excerpt, index + 1 in self.shortened or excerpt != text

    def review(self):
        return self.evaluate()[0]

    def evaluate(self):
        """Return display text and a structured verdict. Never parse model prose as control flow."""
        evidence = {i: {"step": i, "tool": name, "text": text, "shortened": short}
                    for i, name, text, short in self._evidence()}
        count = len(self.results)
        lines = [f"Run {self.started} | {self.status} | {count}/{len(self.plan)} steps completed",
                 f"Request: {self.request}"]
        complete = self.status == "completed" and count == len(self.plan)
        for i, name in enumerate(self.plan, 1):
            if i > count:
                state = "not completed" if i == count + 1 else "not run"
            elif i not in evidence:
                state = "output withheld or empty"
            elif evidence[i]["shortened"]:
                state = "shortened excerpt"
            else:
                state = "evidence available"
            if state != "evidence available":
                complete = False
            lines.append(f"[{i}] {name} | {state}")
        if not evidence:
            return "\n".join(lines + ["Insufficient evidence. No results available for review."]), None
        if not complete:
            lines.append("Partial evidence. Full coverage unverified. Review the missing or shortened steps above.")
            for i, item in evidence.items():
                lines.append(f"[{i}] {item['tool']} excerpt\n> {item['text']}")
            return "\n".join(lines), None
        try:
            from local_provider import LocalProvider

            raw = LocalProvider().review_run(self.request, self.plan, list(evidence.values()))
            verdict, reason, refs = _validate_review(raw, evidence)
        except Exception:
            return "\n".join(lines + ["Assessment unavailable or invalid. Check /context show."]), None
        if verdict == "supported" and set(refs) != set(evidence):
            lines.append("Full coverage unverified. Some steps or citations are incomplete.")
            verdict = None
        else:
            lines.extend([f"Local AI assessment: {verdict}", f"> {reason}"])
        for i in refs:
            lines.append(f"[{i}] {self.plan[i-1]} excerpt\n> {evidence[i]['text']}")
        return "\n".join(lines), verdict

    def ask(self, question):
        from browser_control import answer_passages

        passages, origins = [], []
        for step, name, excerpt, _ in self._evidence():
            passages.append({"id": len(passages) + 1, "tool": name, "text": excerpt})
            origins.append(f"Step {step} | {name} | {self.started}")
        missing = "No supporting evidence in the retained agent results."
        if not passages:
            return missing
        task = ("Answer about this past tool run only. The results are historical, possibly incomplete. "
                "Do not claim live status. Question: " + question)
        return answer_passages(task, passages, "Agent snapshot answer", missing, origins)


def _validate_review(raw, evidence):
    if not isinstance(raw, str) or len(raw) > 6000:
        raise ValueError
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) != {"verdict", "reason", "steps"}:
        raise ValueError
    verdict, reason, refs = data["verdict"], data["reason"], data["steps"]
    if (verdict not in ("supported", "partial", "insufficient")
            or not isinstance(reason, str) or not reason.strip() or len(reason) > 600
            or not reason.isprintable() or sensitive(reason) or suspicious(reason)
            or not isinstance(refs, list) or len(refs) > 4
            or any(type(i) is not int or i not in evidence for i in refs)
            or (not refs and verdict != "insufficient")):
        raise ValueError
    return verdict, reason.strip(), sorted(set(refs))


def clear():
    memory = CURRENT.get()
    if memory is not None:
        memory.clear()
