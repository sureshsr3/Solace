"""Resolve explicit Memory questions against current records, never old answers."""
import re

from evidence import WITHHELD, memory_prompt, suspicious
from memory_reranker import ALIASES
from privacy import sensitive
from semantic_memory import SemanticMemory


LOOKUP = re.compile(
    r"(?:please )?(?:what(?:'s| is| was| about)|which is|how about|"
    r"do you remember|tell me|remind me of|remind me about|recall) my "
    r"([a-z0-9][a-z0-9 _-]{0,79}?)(?: again)?[?.!]*$", re.I)
REPEAT = re.compile(
    r"(?:(?:can|could|would) you )?(?:please )?(?:repeat (?:that|it)|"
    r"what(?:'s| is| was) (?:that|it)(?: again)?|say that again|"
    r"remind me again|tell me again)(?: please)?[?.!]*$", re.I)
REFERENCE = re.compile(
    r"\b(?:(?:that|this|it|those|these|them)(?:[?!.]*$| (?:again|instead|for|with|in|on|at|to|as)\b)"
    r"|(?:based on|using|given) (?:that|this|it|those|these|them)\b)", re.I)
CLARIFY = "Which saved preference do you mean? Ask for it by name."
MISSING = "I couldn't find that saved preference. Please name the topic again."


def words(text):
    return tuple(re.findall(r"[a-z0-9]+", text.lower()))


def canonical(text):
    return tuple(part for word in words(text) for part in ALIASES.get(word, word).split())


def matches(topic, keys):
    literal = [key for key in keys if words(topic) == words(key)]
    if literal:
        return literal
    wanted = canonical(topic)
    equivalent = [key for key in keys if canonical(key) == wanted]
    if equivalent:
        return equivalent
    if not wanted or wanted == ("favorite",):
        return []
    without_favorite = tuple(word for word in wanted if word != "favorite")
    related = [key for key in keys
               if tuple(w for w in canonical(key) if w != "favorite") == without_favorite]
    if related:
        return related
    partial = [key for key in keys if set(wanted) < set(canonical(key))]
    return partial if len(partial) > 1 else []


def previous_topic(history):
    # context() already limits this to four exchanges in the selected mode.
    for turn in reversed(history):
        if turn["role"] != "user":
            continue
        text = " ".join(turn["content"].replace("’", "'").split())
        if REPEAT.fullmatch(text) or (not LOOKUP.fullmatch(text) and REFERENCE.search(text)):
            continue
        match = LOOKUP.fullmatch(text)
        return match.group(1) if match else None
    return None


class ContextMemory(SemanticMemory):
    def ask_local(self, question, local_provider):
        text = " ".join(question.replace("’", "'").split())
        lookup = LOOKUP.fullmatch(text)
        repeat = bool(REPEAT.fullmatch(text))
        reference = not lookup and bool(REFERENCE.search(text))
        prior = previous_topic(local_provider.history) if repeat or reference else None
        if repeat and not prior:
            return CLARIFY
        if lookup or prior:
            topic = lookup.group(1) if lookup else prior
            keys = self.memory.list_keys()
            candidates = matches(topic, keys)
            if reference and not repeat:
                # An explicitly named different field takes priority over a pronoun.
                named = [k for k in keys if set(canonical(k)) <= set(canonical(text))]
                if named:
                    return super().ask_local(question, local_provider)
            if len(candidates) > 1:
                return CLARIFY
            if candidates:
                key = candidates[0]
                value = self.memory.recall(key)
                if value is None:
                    return MISSING
                label = " ".join(words(key))
                # A field ending in "system" followed by a colon looks like a role marker.
                record = {"key": key, "text": f"{label} = {value}"}
                if suspicious(record) or sensitive(record["text"]):
                    return WITHHELD
                if lookup or repeat:
                    # Use exact values for direct lookups without model paraphrasing.
                    if len(record["text"]) <= 800:
                        display = topic.lower().replace("_", " ").replace("-", " ")
                        if display in ("ide", "os"):
                            display = display.upper()
                        if "favorite" in canonical(topic) and "favorite" not in canonical(key):
                            display = label
                        return f"Your {display} is {value}" + ("" if value.endswith((".", "!", "?")) else ".")
                prompt = memory_prompt(question, [record])
                if not prompt:
                    return WITHHELD
                return self._grounded(prompt, local_provider)
            if prior:
                return MISSING
        # Ordinary semantic search keeps the existing relevance and injection checks.
        return super().ask_local(question, local_provider)

    @staticmethod
    def _grounded(prompt, provider):
        history = provider.history
        try:
            provider.history = ()
            return provider.generate(prompt)
        finally:
            provider.history = history
