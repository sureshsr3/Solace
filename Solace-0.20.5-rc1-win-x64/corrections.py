"""Question-specific feedback for interactive local answers."""
from collections import Counter
from hashlib import sha256
import operator
import re

from evidence import suspicious
from privacy import sensitive
from vault import database

OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul}
LIMIT = 50


def arithmetic(prompt):
    match = re.fullmatch(r"(?:what is\s+)?(-?[0-9]{1,9})\s*([-+*])\s*(-?[0-9]{1,9})\s*[?=]?",
                         prompt, re.I)
    if match:
        return OPS[match[2]](int(match[1]), int(match[3]))
    return None


def safe(text):
    return (isinstance(text, str) and 0 < len(text) <= 500 and text.isprintable()
            and not text.startswith("/") and not sensitive(text) and not suspicious(text))


class Corrections:
    def __init__(self):
        self.entries = {}
        self.failures = Counter()
        self.hits = 0
        self.math_passes = 0
        self.flagged = {}
        self.begin()

    def begin(self):
        self.key = None
        self.expected = None
        self.answer_hash = None

    def flag(self, key, digest=None):
        if key not in self.flagged and len(self.flagged) >= LIMIT:
            del self.flagged[next(iter(self.flagged))]
        if digest or key not in self.flagged:
            self.flagged[key] = digest

    def lookup(self, prompt):
        self.expected = arithmetic(prompt)
        if safe(prompt):
            self.key = sha256(prompt.encode("utf-8")).hexdigest()
            answer = self.entries.get(self.key)
            if answer is not None and safe(answer):
                self.hits += 1
                return "Your correction | " + answer
        return None

    def failure(self, kind):
        self.failures[kind] += 1
        if self.key:
            self.flag(self.key)

    def check_answer(self, answer):
        if not isinstance(answer, str) or not answer.strip():
            self.failure("empty")
            return "Empty local answer. Try again or use /learn correct <answer>."
        if self.key:
            digest = sha256(answer.strip().encode("utf-8")).digest()
            if self.flagged.get(self.key) == digest:
                self.failure("repeated")
                return "The model repeated a flagged answer. Use /learn correct <answer> or rephrase."
            self.answer_hash = digest
        if self.expected is not None:
            number = re.fullmatch(r"(?:the answer is\s+)?([+-]?[0-9]{1,30})[.]?", answer.strip(), re.I)
            if number and int(number[1]) != self.expected:
                self.failure("arithmetic")
                return f"Arithmetic check found a mismatch. Calculated result: {self.expected}."
            if number:
                self.math_passes += 1
        return None

    def load(self, path):
        if not path.exists():
            return
        with database(path, "learning") as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='corrections'").fetchone():
                return
            rows = db.execute("SELECT fingerprint, answer FROM corrections ORDER BY rowid LIMIT ?",
                              (LIMIT + 1,)).fetchall()
        if len(rows) > LIMIT or any(not re.fullmatch("[a-f0-9]{64}", k) or not safe(v) for k, v in rows):
            raise ValueError("Invalid correction history")
        self.entries = dict(rows)

    def save(self, path):
        path.parent.mkdir(exist_ok=True)
        with database(path, "learning", write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS preferences (
                dimension TEXT PRIMARY KEY, score INTEGER NOT NULL CHECK(score BETWEEN -2 AND 2))""")
            db.execute("CREATE TABLE IF NOT EXISTS corrections (fingerprint TEXT PRIMARY KEY, answer TEXT NOT NULL)")
            db.execute("DELETE FROM corrections")
            db.executemany("INSERT INTO corrections VALUES (?, ?)", self.entries.items())

    def command(self, argument, path):
        if argument == "issues":
            counts = ", ".join(f"{name} {count}" for name, count in sorted(self.failures.items()))
            lines = ["Session failures: " + (counts or "none")]
            if self.key:
                lines.append("Current question ID: " + self.key[:12])
            lines.append("Corrections (question ID | answer)")
            lines.extend(f"{key[:12]} | {text}" for key, text in self.entries.items())
            return "\n".join(lines)
        if argument == "save-corrections":
            try:
                self.save(path)
            except Exception:
                return "Unable to save corrections. Session changes retained."
            return f"Saved {len(self.entries)} corrections in the encrypted vault."
        action, _, text = argument.partition(" ")
        if action == "remove":
            matches = [k for k in self.entries if k[:12] == text]
            if len(matches) != 1:
                return "Use a question ID from /learn issues."
            del self.entries[matches[0]]
            self.flag(matches[0])
            return "Correction removed. Use /learn save-corrections to keep the change."
        if not self.key:
            return "Ask a short, non-sensitive /local question first."
        if argument == "mistake":
            if self.key in self.flagged and self.flagged[self.key] == self.answer_hash:
                return "Already flagged for a fresh answer."
            removed = self.entries.pop(self.key, None)
            self.flag(self.key, self.answer_hash)
            self.failure("reported")
            if removed:
                return "Correction removed for this session. Use /learn save-corrections to keep the change."
            return "Flagged for a fresh answer. Use /learn correct <answer> to supply a replacement."
        text = text.strip()
        if action != "correct" or not safe(text):
            return "Use /learn correct <plain answer> up to 500 characters without sensitive details."
        if self.expected is not None and text != str(self.expected):
            return f"Enter the calculated result as digits: {self.expected}."
        if len(self.entries) >= LIMIT and self.key not in self.entries:
            return "Correction limit reached. Remove an entry with /learn remove <ID>."
        self.entries[self.key] = text
        self.flagged.pop(self.key, None)
        return f"Correction {self.key[:12]} set for this session. Use /learn save-corrections to keep it."
