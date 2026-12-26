"""Apply the laptop's conversational style to the local API process only."""
from pathlib import Path
import json
import re
import runpy
import sys

APP = Path(__file__).resolve().parent / "Solace-0.20.5-rc1-win-x64"
sys.path.insert(0, str(APP))
sys.path.insert(1, str(APP.parent))
import local_provider
import semantic_memory
from context_memory import ContextMemory
from answer_checks import calculate, verify_reply

STYLE = (
    "Answer directly in natural spoken English. For simple questions give just the answer "
    "in one short sentence. For calculations give the result with units, without formulas "
    "unless requested. Give more detail when requested or necessary."
)


class ConversationalProvider(local_provider.LocalProvider):
    def generate(self, prompt, *, style=""):
        preference = STYLE
        evidence = None
        direct = calculate(prompt)
        if direct is not None:
            return direct
        if prompt.startswith("Answer only from relevant saved facts."):
            try:
                items = json.loads(prompt.rpartition("\n")[2])["untrusted_evidence"]
                if isinstance(items, list) and all(isinstance(i, dict) and isinstance(i.get("text"), str) for i in items):
                    evidence = items
            except (TypeError, ValueError, KeyError):
                pass
            preference = ("These are the user's saved notes. Reply directly to the user in second "
                          "person (your, you), in one sentence. Call the source 'your saved notes'. "
                          "Do not name internal fields.")
        elif prompt.startswith("Answer only from the numbered passages."):
            preference = ("For a simple lookup, answer in one short sentence with a citation "
                          "like [1]. Use only information from the supplied passages. "
                          "If the requested detail is missing, say it is not provided "
                          "instead of answering a different question.")
            prefix, _, payload = prompt.rpartition("\n")
            try:
                fields = json.loads(payload)
                # Keep the question last so short models focus on the detail requested.
                if (isinstance(fields, dict) and set(fields) == {"question", "untrusted_evidence"}
                        and isinstance(fields["untrusted_evidence"], dict)
                        and all(isinstance(v, str) for v in fields["untrusted_evidence"].values())):
                    evidence = fields["untrusted_evidence"]
                    prompt = prefix + "\n" + json.dumps({"untrusted_evidence": fields["untrusted_evidence"],
                                                         "question": fields["question"]})
            except (ValueError, TypeError):
                pass
        elif re.search(r"\b(write|draft|compose)\b.{0,65}\b(text|message|email|note)\b", prompt, re.I):
            preference = "You are a copy editor. Return only the requested draft."
            prompt += ("\nStart with a friendly greeting using the recipient's name if given. "
                       "State only my facts. Do not add any other details.")
        if evidence is None:
            return super().generate(prompt, style=style or preference)
        # The API sends the final answer as one frame if there are no deltas.
        # Never send unchecked fragments to the browser or speech playback.
        emit, self.on_chunk = self.on_chunk, None
        try:
            answer = super().generate(prompt, style=style or preference)
            return verify_reply(answer, evidence)
        finally:
            self.on_chunk = emit


if __name__ == "__main__":
    # api.py imports the provider at startup. Keep the packaged authentication,
    # loopback binding, permissions, evidence filtering and storage unchanged.
    local_provider.LocalProvider = ConversationalProvider
    semantic_memory.SemanticMemory = ContextMemory
    runpy.run_path(str(APP / "api.py"), run_name="__main__")
