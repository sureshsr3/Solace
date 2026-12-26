"""Read-only recommendations from local queue metadata, serialized by Tasks.lock."""
from collections import Counter

TOPICS = ("pressure", "failure", "queue", "storage", "saved", "session", "schedules")
USAGE = ("Use /suggest list, on, off, dismiss <topic>, restore, more <topic>, "
         "less <topic>, profile, save or forget.")


class Suggestions:
    def __init__(self):
        self.enabled = False
        self.shown = set()
        self.dismissed = set()
        self.saved = {}
        self.scores = {}

    def load(self, scores):
        self.saved = {k: v for k, v in scores.items()
                      if k in TOPICS and type(v) is int and -2 <= v <= 2 and v}
        self.scores = self.saved.copy()

    def ranked(self, tasks):
        tips = self.candidates(tasks)
        # Stable sort preserves the original urgency order for equal scores.
        return sorted(tips.items(), key=lambda pair: -self.scores.get(pair[0], 0))

    def profile(self):
        rows = ["Topic | current | saved | delivery"]
        for topic in TOPICS:
            score = self.scores.get(topic, 0)
            note = "manual only" if score == -2 else "eligible"
            rows.append(f"{topic} | {score:+d} | {self.saved.get(topic, 0):+d} | {note}")
        return "\n".join(rows)

    @staticmethod
    def candidates(tasks):
        # Priority order. Never inspect a prompt, result, exception or reminder body.
        states = {key: task.status() for key, task in tasks.jobs.items()}
        counts = Counter(states.values())
        tips = {}
        if counts["queued"] and tasks.monitor and tasks.monitor.worker_limit() == 0:
            tips["pressure"] = "Task starts are paused by resource limits. Check /resources before adding work."
        failures = [key for key, status in states.items() if status == "failed"]
        if failures:
            noun = "task" if len(failures) == 1 else "tasks"
            tips["failure"] = (f"{len(failures)} failed {noun} in history. "
                               f"Inspect /result {failures[-1]} before retrying.")
        active = sum(counts[state] for state in ("scheduled", "queued", "running"))
        if active >= tasks.MAX_ACTIVE:
            tips["queue"] = "The active task queue is full. Review /tasks for running or scheduled jobs."
        if tasks.store and sum(key.startswith("p") for key in states) >= tasks.store.LIMIT - 2:
            tips["storage"] = "Saved task history is nearly full. Review /tasks before saving more jobs."
        for name, group in (("saved", tasks.saved_reminders), ("session", tasks.reminders)):
            if len(group.items) >= group.LIMIT - 2:
                tips[name] = (f"{len(group.items)} of {group.LIMIT} {name} reminder slots used. "
                              "Review /remind list for reminders you can retire.")
        if counts["scheduled"] and tasks.events.mode == "off":
            tips["schedules"] = ("Scheduled tasks are waiting. Use /events failures to hear about "
                                 "background failures at the next regular prompt.")
        return tips

    def command(self, argument, tasks):
        if argument == "profile":
            return self.profile()
        if argument in {"save", "forget"}:
            if not tasks.store:
                return "Preference storage unavailable. Session scores unchanged."
            scores = self.scores if argument == "save" else {}
            try:
                tasks.store.save_scores(scores)
            except Exception:
                return "Preference update failed. Scores unchanged."
            self.load(scores)
            return ("Topic scores saved." if argument == "save" else
                    "Current and saved topic scores cleared.")
        action, _, topic = argument.partition(" ")
        if action in {"more", "less"} and topic in TOPICS:
            delta = 1 if action == "more" else -1
            score = max(-2, min(2, self.scores.get(topic, 0) + delta))
            if score:
                self.scores[topic] = score
            else:
                self.scores.pop(topic, None)
            note = " Manual review only." if score == -2 else ""
            return f"Session score for {topic}: {score:+d}.{note} Use /suggest save to keep it."
        if argument == "off":
            self.scores = self.saved.copy()
            self.enabled = False
            self.shown.clear()
            self.dismissed.clear()
            return "Automatic suggestions off."
        if argument == "on":
            self.enabled = True
            return "Automatic suggestions on for this session."
        if argument == "restore":
            self.dismissed.clear()
            self.shown.clear()
            return "Suggestion topics restored."
        if argument == "list":
            mode = "on" if self.enabled else "off"
            rows = [f"[{topic}] {text}" for topic, text in self.ranked(tasks) if topic not in self.dismissed]
            return f"Automatic suggestions {mode}.\n" + ("\n".join(rows) or "No current suggestions.")
        if action == "dismiss" and topic in (self.candidates(tasks).keys() | self.shown):
            self.dismissed.add(topic)
            return f"Dismissed {topic} for this session."
        return USAGE

    def notice(self, tasks):
        if not self.enabled:
            return ""
        tips = self.ranked(tasks)
        self.shown.intersection_update(topic for topic, _ in tips)
        for topic, text in tips:
            if self.scores.get(topic) == -2:
                continue
            if topic not in self.shown and topic not in self.dismissed:
                self.shown.add(topic)
                return f"Suggestion [{topic}] {text}"
        return ""
