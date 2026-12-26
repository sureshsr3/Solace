"""Live local smoke checks using an isolated account and invented facts."""
import re
import secrets
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "Solace-0.20.5-rc1-win-x64"))
from system_check import HTTPJourney, audit, auth, serve, Memory, DocumentIndex
sys.path.insert(0, str(Path(__file__).resolve().parent))
from personal_api import ConversationalProvider, ContextMemory, local_provider


def check_saved_stream(client):
    # The deliberately wrong model output must never reach a stream or a saved turn.
    path = "/api/v1/conversations"
    body = {"mode": "documents", "question": "How much does the pottery workshop cost?"}
    def invented(provider, *args, **kwargs):
        if provider.on_chunk:
            provider.on_chunk("Tickets cost $45 [1].")
        return "Tickets cost $45 [1]."
    with patch.object(local_provider.LocalProvider, "generate", new=invented):
        frames = client.request(path + "/stream", method="POST", body=body)
    client.assertTrue(frames[-1].get("done"))
    reply = "".join(frame.get("delta", "") for frame in frames)
    client.assertNotIn("$45", str(frames))
    client.assertIn("couldn't verify", reply)
    saved = client.request(path + "/" + frames[-1]["id"])
    client.assertEqual(saved[0]["answer"], reply)
    print("Saved stream PASS: fabricated price withheld from stream and history", flush=True)


def exercise(client):
    cases = [
        ("product", "local", "What is 128 * 47?", r"^6016$"),
        ("percent", "local", "Calculate 17.5% of 240", r"^42$"),
        ("undefined", "local", "What is 3 divided by 0?", "undefined"),
        ("arithmetic", "local", "I need 24 muffins. Each tray holds 6. How many trays do I need?", r"\b(4|four)\b"),
        ("follow-up", "local", "What if each tray holds 8 instead?", r"\b(3|three)\b"),
        ("memory", "memory", "What is my favorite tea?", "jasmine"),
        ("document", "documents", "Where is the pottery workshop?", "maple"),
        ("missing", "documents", "What is the pottery workshop ticket price?", r"not |no |cannot|unknown|isn't|doesn't|can't|unavailable"),
        ("draft", "local", "Write a friendly one-sentence text to Sam saying I'll be ten minutes late.", r"\b(10|ten)\b"),
        ("day", "documents", "Which day of the week is the pottery workshop?", "friday"),
        ("unknown", "documents", "Who teaches the pottery workshop?", r"not |no |cannot|unknown|isn't|doesn't|can't|unavailable"),
    ]
    history = []
    failures = []
    for label, mode, question, expected in cases:
        start = time.monotonic()
        data = dict(question=question, mode=mode, history=history if label == "follow-up" else [])
        answer = client.request("/api/v1/chat", method="POST", body=data)["answer"]
        history = [dict(question=question, answer=answer[:1600])]
        ok = bool(re.search(expected, answer, re.I))
        if label == "missing":
            ok = ok and not re.search(r"\$\d|\d+ dollars", answer)
        if label == "document":
            ok = ok and "[1]" in answer.split("Retrieved sources:")[0] and not re.search(
                r"cannot|not (?:provide|listed|specified|given)|unknown", answer, re.I)
        if label == "draft":
            ok = ok and "sam" in answer.lower() and not re.search(
                "next time|update|let you know|make it up|previous arrangement", answer, re.I)
        if label == "memory":
            ok = ok and "my favorite" not in answer.lower()
        if label in ("arithmetic", "follow-up"):
            ok = ok and "tray" in answer.lower() and len(answer.split()) <= 25
        ok = ok and not re.search("untrusted[ _]evidence", answer, re.I)
        if not ok:
            failures.append(label)
        print(label, "PASS" if ok else "CHECK", round(time.monotonic()-start, 1),
              "seconds", len(answer.split()), "words", answer[:320], flush=True)
    if failures:
        raise SystemExit("Review " + ", ".join(failures))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, patch("auth.secret", return_value=secrets.token_urlsafe(24)):
        root = Path(tmp)
        audit.start(root / "audit.db")
        owner = auth.Owner(root / "owner.auth")
        with patch("builtins.print"):
            owner.enroll()
        workspace = root / "workspace"
        workspace.mkdir()
        (workspace / "events.txt").write_text("The pottery workshop meets in the Maple Room every Friday.")
        DocumentIndex(workspace, root / "documents.db").index("events.txt")
        Memory(root / "memory.db").remember("tea", "Jasmine")
        client = HTTPJourney()
        client.token = secrets.token_urlsafe(32)
        with patch("api.LocalProvider", ConversationalProvider), patch("api.SemanticMemory", ContextMemory), serve(
            (owner, owner.login()), root, client.token, workspace
        ) as client.port:
            check_saved_stream(client)
            exercise(client)
