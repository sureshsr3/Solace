"""Opt-in preferences and separately saved corrections for foreground /local answers."""
from fractions import Fraction

from corrections import Corrections
from learning_evaluation import Evaluation
from vault import DATA, database

PATH = DATA / "learning.db"
USAGE = ("Use /learn on, off, profile, ratings, analytics, recommend, adaptive on|off, undo, save or forget. After /local, use /learn "
         "helpful, unhelpful, shorter, "
         "longer, examples, fewer-examples, steps or prose.\n"
         "Corrections: /learn mistake, correct <answer>, issues, remove <ID> or save-corrections.")
VOTES = {
    "shorter": ("length", -1), "longer": ("length", 1),
    "examples": ("examples", 1), "fewer-examples": ("examples", -1),
    "steps": ("format", 1), "prose": ("format", -1),
}
GUIDANCE = {
    "length": ("Keep the answer to one or two sentences.", "Keep the answer brief.", "",
               "Explain the main reasoning.", "Explain in depth with supporting details."),
    "examples": ("Omit examples.", "Use examples sparingly.", "",
                 "Include a concrete example when helpful.", "Use two concrete examples when appropriate."),
    "format": ("Use continuous prose without lists.", "Prefer short paragraphs.", "",
               "Prefer numbered steps for procedures.", "Organize the answer as numbered steps."),
}


def _load():
    if not PATH.exists():
        return {}, {}
    with database(PATH, "learning") as db:
        scores = dict(db.execute("SELECT dimension, score FROM preferences"))
        ratings = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ratings'").fetchone():
            for a, b, c, yes, total in db.execute("SELECT length, examples, format, helpful, total FROM ratings"):
                if (any(type(n) is not int or not -2 <= n <= 2 for n in (a, b, c))
                        or type(yes) is not int or type(total) is not int or not 0 <= yes <= total or not total):
                    raise ValueError("Invalid rating counts")
                ratings[a, b, c] = (yes, total)
    if any(k not in GUIDANCE or type(v) is not int or not -2 <= v <= 2 for k, v in scores.items()):
        raise ValueError("Invalid learning profile")
    return scores, ratings


def _save(scores, ratings, *, forget=False):
    PATH.parent.mkdir(exist_ok=True)
    with database(PATH, "learning", write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS preferences (
            dimension TEXT PRIMARY KEY, score INTEGER NOT NULL CHECK(score BETWEEN -2 AND 2))""")
        db.execute("DELETE FROM preferences")
        if forget:
            db.execute("DROP TABLE IF EXISTS corrections")
        db.executemany("INSERT INTO preferences VALUES (?, ?)", scores.items())
        db.execute("""CREATE TABLE IF NOT EXISTS ratings (
            length INTEGER, examples INTEGER, format INTEGER, helpful INTEGER, total INTEGER,
            PRIMARY KEY(length, examples, format))""")
        db.execute("DELETE FROM ratings")
        db.executemany("INSERT INTO ratings VALUES (?, ?, ?, ?, ?)",
                       [(*style, *counts) for style, counts in ratings.items()])


class Learning:
    def __init__(self):
        self.reset()

    def reset(self):
        self.enabled = False
        self.adaptive = False
        self.scores = {}
        self.ratings = {}
        self.corrections = Corrections()
        self.evaluation = Evaluation()
        self.begin_request()

    def begin_request(self):
        self.corrections.begin()
        self.available = set()
        self.undo = []
        self.answer_style = None
        self.answer_adapted = False

    def answered(self):
        if self.enabled:
            self.available = set(GUIDANCE) | {"rating"}
            self.answer_style = self.style()
            self.answer_adapted = self.answer_style != self.manual_style()
            self.evaluation.record(self.answer_adapted)

    def manual_style(self):
        return tuple(self.scores.get(key, 0) for key in GUIDANCE)

    def recommendation(self):
        baseline = self.manual_style()
        ranked = sorted(
            ((Fraction(yes + 1, total + 2), style) for style, (yes, total) in self.ratings.items()
             if total >= 3), reverse=True)
        if len(ranked) < 2 or self.ratings.get(baseline, (0, 0))[1] < 3:
            return baseline, "Rate the manual style and another style at least three times each."
        score, best = ranked[0]
        yes, total = self.ratings[best]
        if Fraction(yes, total) < Fraction(7, 10) or score - ranked[1][0] < Fraction(1, 10):
            return baseline, "No clear lead in helpfulness. Keeping the manual style."
        if best == baseline:
            return baseline, "Your manual style already leads in helpfulness."
        base_yes, base_total = self.ratings[baseline]
        return best, (f"Recommended style received {yes}/{total} helpful ratings "
                      f"versus {base_yes}/{base_total} for the manual style.")

    def style(self):
        return self.recommendation()[0] if self.adaptive else self.manual_style()

    def explain(self):
        style, reason = self.recommendation()
        settings = ", ".join(f"{key} {value:+d}" for key, value in zip(GUIDANCE, style))
        mode = "on" if self.adaptive else "off"
        return f"Adaptive mode {mode}. {reason}\nSuggested settings: {settings}"

    def report(self):
        if not self.ratings:
            return "No ratings yet. Use /learn helpful or /learn unhelpful after /local."
        lines = ["Length | examples | format | helpful / rated"]
        current = self.style()
        for style, (yes, total) in sorted(self.ratings.items()):
            label = " | ".join(f"{n:+d}" for n in style)
            marker = " (current)" if style == current else ""
            lines.append(f"{label} | {yes}/{total} ({yes/total:.0%}){marker}")
        return "\n".join(lines)

    def instructions(self):
        if not self.enabled:
            return ""
        hints = [values[score + 2] for values, score in zip(GUIDANCE.values(), self.style())]
        text = " ".join(h for h in hints if h)
        return ("Default writing preferences, unless the user requests otherwise: " + text) if text else ""

    def command(self, argument):
        if argument == "analytics":
            if not self.enabled:
                return "Use /learn on first."
            return self.evaluation.report(self.corrections)
        if (argument in {"issues", "mistake", "save-corrections"}
                or argument.partition(" ")[0] in {"correct", "remove"}):
            if not self.enabled:
                return "Use /learn on first."
            return self.corrections.command(argument, PATH)
        if argument in {"recommend", "adaptive on", "adaptive off"}:
            if not self.enabled:
                return "Use /learn on first."
            if argument == "adaptive off":
                self.adaptive = False
                return "Adaptive mode off. Using manual preferences."
            if argument == "adaptive on":
                self.adaptive = True
            return self.explain()
        if argument == "undo":
            if not self.undo:
                return "No recent feedback to undo."
            key, previous = self.undo.pop()
            if key == "rating":
                previous, helpful = previous
                self.evaluation.rate(self.answer_adapted, helpful, delta=-1)
                if previous is None:
                    del self.ratings[self.answer_style]
                else:
                    self.ratings[self.answer_style] = previous
                self.available.add(key)
                return "Answer rating undone for this session."
            self.scores = previous
            self.available.add(key)
            return f"Restored manual preferences. {key} {self.scores.get(key, 0):+d}."
        if argument == "off":
            self.reset()
            return "Learning off. Unsaved feedback discarded."
        if argument in {"on", "profile", "save", "forget"}:
            try:
                if argument == "forget":
                    if PATH.exists():
                        _save({}, {}, forget=True)
                    self.reset()
                    return "Learning off. Preferences, ratings and corrections cleared."
                if argument == "save":
                    if not self.enabled:
                        return "Use /learn on first."
                    _save(self.scores, self.ratings)
                    return "Preference scores and rating totals saved in the encrypted vault."
                if argument == "on":
                    if not self.enabled:
                        scores, ratings = _load()
                        self.corrections.load(PATH)
                        self.scores, self.ratings = scores, ratings
                        self.evaluation = Evaluation(ratings)
                        self.enabled = True
                    return "Learning on for /local answers in this session."
                saved, _ = _load()
            except Exception:
                return "Learning vault unavailable. Preferences unchanged."
            lines = ["Learning " + ("on" if self.enabled else "off"), "Dimension | current | saved"]
            for key in GUIDANCE:
                lines.append(f"{key} | {self.scores.get(key, 0):+d} | {saved.get(key, 0):+d}")
            if self.adaptive:
                lines.append("Current scores are manual preferences. " + self.explain())
            return "\n".join(lines)
        if argument in {"ratings", "helpful", "unhelpful"}:
            if not self.enabled:
                return "Use /learn on first."
            if argument == "ratings":
                return self.report()
            if "rating" not in self.available:
                return "Ask another /local question before rating an answer."
            self.available.remove("rating")
            previous = self.ratings.get(self.answer_style)
            helpful = argument == "helpful"
            self.undo.append(("rating", (previous, helpful)))
            self.evaluation.rate(self.answer_adapted, helpful)
            yes, total = previous or (0, 0)
            self.ratings[self.answer_style] = (yes + int(helpful), total + 1)
            return "Answer rated. Use /learn ratings to review or /learn save to keep totals."
        if argument not in VOTES:
            return USAGE
        if not self.enabled:
            return "Use /learn on first."
        key, delta = VOTES[argument]
        if key not in self.available:
            return "Ask another /local question before rating this dimension."
        self.available.remove(key)
        self.undo.append((key, self.scores.copy()))
        was_adaptive = self.adaptive
        if was_adaptive:
            self.scores = dict(zip(GUIDANCE, self.answer_style))
            self.adaptive = False
        previous = self.scores.get(key, 0)
        score = max(-2, min(2, previous + delta))
        self.scores[key] = score
        guidance = GUIDANCE[key][score + 2] or "Use the default style."
        note = "Adaptive mode off. Adjusted the last answer's style. " if was_adaptive else ""
        return f"{note}{key} {score:+d} | {guidance} Use /learn save to keep changes."
