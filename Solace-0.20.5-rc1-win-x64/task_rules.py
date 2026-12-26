"""Session rules for task outcomes. The Tasks lock serializes changes and delivery."""
from dataclasses import dataclass

from permissions import BACKGROUND

USAGE = ("Use /rules add <completed|failed> <any|command> <1-9> <notify|queue|resources>, "
         "/rules test <outcome> <command>, /rules list, /rules remove <id> or /rules clear.")
SOURCES = frozenset(BACKGROUND) | {"/mission"}


@dataclass
class Rule:
    outcome: str
    source: str
    threshold: int
    action: str
    streak: int = 0
    pending: int = 0

    def accepts(self, source):
        return self.source in {"any", source}

    def describe(self):
        return f"{self.outcome} {self.source} {self.threshold} {self.action}"


class TaskRules:
    LIMIT = 8

    def __init__(self):
        self.rules = {}
        self.next_id = 1

    def command(self, argument):
        parts = argument.split()
        if parts == ["clear"]:
            self.rules.clear()
            return "Session rules cleared."
        if parts == ["list"]:
            return "\n".join(f"{key} | {rule.describe()} | progress {rule.streak}/{rule.threshold}"
                             for key, rule in self.rules.items()) or "No session rules."
        if len(parts) == 2 and parts[0] == "remove":
            return "Rule removed." if self.rules.pop(parts[1], None) else "Unknown rule."
        if len(parts) >= 3 and parts[1] in {"completed", "failed"}:
            operation, outcome, source = parts[:3]
            if operation == "test" and len(parts) == 3 and source in SOURCES:
                return "\n".join(f"Rule {key} would trigger {rule.action}."
                                 for key, rule in self.rules.items()
                                 if rule.accepts(source) and rule.outcome == outcome
                                 and rule.streak + 1 == rule.threshold) or "No rule would trigger."
            if (operation == "add" and len(parts) == 5 and source in SOURCES | {"any"}
                    and parts[3] in set("123456789") and parts[4] in {"notify", "queue", "resources"}):
                rule = Rule(outcome, source, int(parts[3]), parts[4])
                if any(r.describe() == rule.describe() for r in self.rules.values()):
                    return "Rule already exists."
                if len(self.rules) >= self.LIMIT:
                    return "Session rule limit reached."
                key = str(self.next_id)
                self.next_id += 1
                self.rules[key] = rule
                return f"Rule {key} enabled for this session. {rule.describe()}"
        return USAGE

    def publish(self, source, outcome):
        for rule in self.rules.values():
            if rule.accepts(source):
                rule.streak = rule.streak + 1 if rule.outcome == outcome else 0
                if rule.streak == rule.threshold:
                    rule.pending += 1
                    rule.streak = 0

    def drain(self):
        lines = []
        actions = set()
        for key, rule in self.rules.items():
            if rule.pending:
                count = "once" if rule.pending == 1 else f"{rule.pending} times"
                lines.append(f"Rule {key} triggered {count} | {rule.describe()}")
                actions.add(rule.action)
                rule.pending = 0
        return lines, actions
