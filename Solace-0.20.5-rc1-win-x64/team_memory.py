"""Session-only message history, separate from the tool agent's snapshot."""
from contextvars import ContextVar
from dataclasses import dataclass, field

CURRENT = ContextVar("team_memory", default=None)
LIMIT = 8


@dataclass(frozen=True)
class Message:
    author: str
    text: str
    sources: tuple[int, ...]
    instruction: str = ""
    timing: tuple[float, float] | None = None


@dataclass
class Board:
    task: str = ""
    messages: list[Message] = field(default_factory=list)
    mode: str = ""
    agreement: str = ""
    abstentions: int = 0

    def clear(self):
        self.task = ""
        self.messages.clear()
        self.mode = self.agreement = ""
        self.abstentions = 0

    def replace(self, board):
        self.task = board.task
        self.messages[:] = board.messages
        self.mode = board.mode
        self.agreement = board.agreement
        self.abstentions = board.abstentions

    def stats(self):
        timed = [(i, m) for i, m in enumerate(self.messages, 1) if m.timing]
        original = [m.timing for _, m in timed if not m.instruction]
        if not original:
            return "No team timings available."
        span = max(end for _, end in original) - min(start for start, _ in original)
        lines = [f"Team execution | {self.mode}",
                 f"Specialist stages: {len(original)} | Elapsed: {span:.3f}s"]
        if self.mode == "parallel":
            first, second = original[:2]
            overlap = max(0, min(first[1], second[1]) - max(first[0], second[0]))
            lines.append(f"Draft request overlap: {overlap:.3f}s")
        if self.agreement:
            lines.append(f"Consensus: {self.agreement} | Abstentions: {self.abstentions}")
        for i, message in timed:
            start, end = message.timing
            label = " (follow-up)" if message.instruction else ""
            lines.append(f"[{i}] {message.author}{label} | {end-start:.3f}s | inputs: {len(message.sources)}")
        return "\n".join(lines)

    def publish(self, message):
        if len(self.messages) >= LIMIT or any(not 1 <= i <= len(self.messages) for i in message.sources):
            raise ValueError("Invalid message handoff")
        self.messages.append(message)

    def inputs(self, authors):
        return tuple(i for i, message in enumerate(self.messages, 1) if message.author in authors)

    def show(self):
        lines = [f"Team task: {self.task}"]
        for i, message in enumerate(self.messages, 1):
            sources = ", ".join(f"[{n}]" for n in message.sources)
            origin = "selected message" if message.instruction else "original task"
            lines.append(f"[{i}] {message.author} | {origin}" + (f" + {sources}" if sources else ""))
            if message.instruction:
                lines.append(f"Follow-up: {message.instruction}")
            lines.append("> " + message.text.replace("\n", "\n> "))
        return "\n".join(lines)

    def ask(self, question):
        from browser_control import answer_passages

        budget = 4800 // len(self.messages)
        passages, origins = [], []
        for i, message in enumerate(self.messages, 1):
            text = message.text.encode()[:budget].decode(errors="ignore")
            passages.append({"id": i, "author": message.author, "text": text})
            origins.append(f"Message {i} | {message.author}")
        return answer_passages("Answer only from these prior team messages. " + question,
                               passages, "Team answer", "Insufficient team evidence.", origins)


def clear():
    board = CURRENT.get()
    if board is not None:
        board.clear()
