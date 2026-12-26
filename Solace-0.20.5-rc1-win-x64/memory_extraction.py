"""Local, opt-in capture of a single personal fact per turn."""

import re
import security_audit as audit
from dataclasses import dataclass
from privacy import check


RULES = (
    ("learning_topic", r"i(?: am|'m| (?:recently )?started| have started) (?:currently )?learning "),
    ("current_project", r"(?:i(?: am|'m) (?:currently )?working on|my current project is) "),
    ("favorite_language", r"my favou?rite (?:programming |coding )?language is "),
    ("preferred_editor", r"my (?:preferred|favou?rite) (?:code editor|editor|ide) is "),
    ("operating_system", r"my operating system is "),
    ("name", r"my name is "),
    ("favorite_food", r"my favou?rite food is "),
    ("favorite_color", r"my favou?rite colou?r is "),
)
SENSITIVE = re.compile(
    r"\b(?:password|passcode|pin|secret|token|api[ _-]?key|private key|"
    r"credit card|ssn|social security|credentials?)\b|\d{7,}|@|https?://",
    re.I,
)


@dataclass(frozen=True)
class Proposal:
    key: str
    value: str
    previous: str | None

    def prompt(self):
        label = self.key.replace("_", " ")
        if self.previous is not None:
            return f"Replace {label} {ascii(self.previous)} with {ascii(self.value)}? (yes/no)"
        return f"Remember {label} = {ascii(self.value)} locally? (yes/no)"


def propose(text, memory):
    """Return a proposal, a local notice, or None for ordinary routing."""
    if text.startswith("/"):
        return None
    if SENSITIVE.search(text) and re.match(r"^(?:my |i (?:am|started|recently|have) |i['’]m )", text, re.I):
        audit.record("privacy", "blocked", "memory")
        return "Possible sensitive information. I skipped saving and forwarding this message."
    sentence = text.replace("’", "'").strip().rstrip(".!")
    for key, pattern in RULES:
        match = re.match(pattern, sentence, re.I)
        if not match:
            continue
        value = sentence[match.end():].strip()
        if ("?" in value or re.search(r"[.;!]\s|\b(?:but|because|if|and i|and my)\b", value, re.I)
                or re.match(r"(?:not|no longer|never)\b", value, re.I)
                or not 1 <= len(value) <= 120 or not value.isprintable()):
            return None
        check({key: value})
        previous = memory.recall(key)
        if previous is not None:
            check(previous)
        if previous is not None and previous.casefold() == value.casefold():
            return "That memory is already saved."
        return Proposal(key, value, previous)
    return None
