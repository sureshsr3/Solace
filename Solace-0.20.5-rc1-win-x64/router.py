import re
from contextlib import nullcontext
from learning import Learning
from session_cache import CURRENT, using_cache

from tools import execute_tool
from local_provider import LocalProvider
from memory_retrieval import MemoryRetriever
from permissions import route_allowed
from recovery import CircuitOpen
from privacy import PrivacyError, check


def asks_about_memory(prompt):
    """Recognize personal recall without treating every 'I' as a memory request."""
    text = " ".join(prompt.lower().replace("’", "'").split())
    return bool(
        re.search(r"\b(?:do you remember|what do you know about me|remind me of)\b", text)
        or re.search(r"\b(?:what|which|who|where|when)\b.*\bmy\b", text)
        or re.search(r"\b(?:what|which|who|where|when)\b.*\b(?:am i|did i|have i|i'm)\b", text)
        or re.search(r"\b(?:what|which|where|when)\b.*\bdo i\b", text)
        or re.search(r"^(?:do i|am i|have i)\b", text)
        or re.search(r"\b(?:tell me|remind me|based on|using|given)\b.*\bmy\b", text)
        or re.search(r"\bmy (?:favorite|favourite|preferred|preferences|current project|saved)\b", text)
    )


class RequestRouter:

    def __init__(self, agent, semantic=None):
        self.agent = agent
        self.learning = Learning()
        self.local = LocalProvider()
        self.semantic = semantic
        self.retriever = MemoryRetriever(semantic.memory) if semantic is not None else None

        self.stats = {
            "python": 0,
            "local": 0,
            "cloud": 0,
            "memory": 0
        }

    def classify(self, prompt):

        normalized = prompt.lower().strip().rstrip("?!.")

        if normalized in {
            "what is the time",
            "what is time",
            "what time is it",
            "what is the time right now",
            "what time is it right now",
            "current time",
            "time"
        }:
            return "time"

        if normalized in {
            "list files",
            "list my files",
            "list workspace files",
            "what files are in my workspace"
        }:
            return "files"

        if prompt.lower().startswith("/local "):
            return "local"

        if normalized in {
            "hello",
            "hi",
            "hey",
            "how are you"
        }:
            return "local"

        if self.semantic is not None and (
            normalized.startswith("/ask-memory ")
            or (not normalized.startswith("/") and asks_about_memory(normalized))
        ):
            return "memory"

        if normalized.startswith("/"):
            return "denied"
        return "cloud"

    def run(self, prompt):

        self.learning.begin_request()
        prompt = prompt.strip()
        route = self.classify(prompt)
        if not route_allowed(route):
            return "Permission denied"

        if route == "memory":
            self.stats["memory"] += 1
            if prompt.lower().startswith("/ask-memory "):
                prompt = prompt.split(" ", 1)[1].strip()
            else:
                direct = self.retriever.answer_directly(prompt, exact_only=True)
                if direct is not None:
                    print("[Route: Persistent Memory]")
                    return direct

            print("[Route: Hybrid Memory RAG]")
            try:
                return self.semantic.ask_local(prompt, self.local)
            except Exception as error:
                return f"Local memory answer unavailable: {type(error).__name__}. Check Ollama."

        if route == "time":

            self.stats["python"] += 1

            print("[Route: Python]")

            result = execute_tool(
                "get_current_time", {}
            )

            return result.get(
                "result",
                result.get("error")
            )

        if route == "files":

            self.stats["python"] += 1

            print("[Route: Python]")

            result = execute_tool(
                "list_files", {}
            )

            if result.get("status") != "success":
                return result.get("error")

            files = result["result"]

            if not files:
                return "Your workspace is empty."

            return "\n".join(
                ascii(name) for name in files
            )

        if route == "local":

            self.stats["local"] += 1

            explicit = prompt.lower().startswith("/local ")
            if explicit:
                prompt = prompt[7:].strip()

            feedback = self.learning.corrections if explicit and self.learning.enabled else None
            if feedback:
                corrected = feedback.lookup(prompt)
                if corrected:
                    print("[Route: Local correction]")
                    return corrected
            print("[Route: Local LLM]")
            refresh = feedback and feedback.key in feedback.flagged
            try:
                style = self.learning.instructions() if explicit else ""
                with using_cache(CURRENT.get(), fresh=True) if refresh else nullcontext():
                    answer = self.local.generate(prompt, style=style) if style else self.local.generate(prompt)
                if feedback:
                    warning = feedback.check_answer(answer)
                    if warning:
                        return warning
                if explicit and isinstance(answer, str) and answer.strip():
                    self.learning.answered()
                return answer

            except CircuitOpen as error:
                if feedback:
                    feedback.failure("unavailable")
                return str(error)
            except Exception as error:
                if feedback:
                    feedback.failure("unavailable")
                return (
                    f"Local model unavailable: "
                    f"{type(error).__name__}. "
                    "Check whether Ollama is running."
                )

        if route != "cloud":
            return "Permission denied"
        try:
            check(prompt)
            self.stats["cloud"] += 1
            print("[Route: Gemini Cloud]")
            return self.agent.run(prompt)

        except (PrivacyError, CircuitOpen) as error:
            return str(error)
        except Exception as error:

            if getattr(error, "code", None) == 429:
                return (
                    "Gemini API quota or rate limit reached. "
                    "Use /local followed by your question "
                    "for an offline answer."
                )

            raise

    def get_stats(self):
        return self.stats.copy()
