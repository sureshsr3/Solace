"""Interactive, local wake mode. No network listener, recording files or transcript logging."""
from collections import deque
from datetime import datetime
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
from threading import Event, Thread
import time
from types import MappingProxyType
import winsound

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from personal_api import APP, ConversationalProvider
from live_alarm import Alarm
os.chdir(APP)
import auth
import desktop
from live_browser import Browser
from live_goals import DesktopGoals
from live_screen import Screen
import permissions
from evidence import evidence_prompt, suspicious
from permissions import route_allowed
from privacy import sensitive
import security_audit as audit
from tools import execute_tool
import win32service


def status(label):
    # Only the current phase, never an utterance or transcript.
    try:
        (ROOT / ".live-status").write_text(label, encoding="ascii")
    except OSError:
        pass


def unlocked():
    try:
        # PyHDESK owns its handle and closes it on finalization.
        return win32service.GetUserObjectInformation(
            win32service.OpenInputDesktop(0, False, 1), 2).casefold() == "default"
    except Exception:
        return False


def start_child(args):
    return subprocess.Popen(args, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)


class Audio:
    def __init__(self):
        self.ears = self.speaker = self.dictation = None
        self.stop = Event()
        self.alarm = Alarm(self.stop, unlocked)
        self.browser = Browser()
        self.goals = DesktopGoals()
        self.screen = Screen()
        self.reason = ""
        self.wakes = 0
        self.misses = 0
        self.settings = (0, 0, 1)
        try:
            saved = json.loads((ROOT / "desktop-preferences.json").read_text(encoding="utf-8-sig"))
            values = tuple(saved[name] for name in ("Speaker", "Delivery", "Pace"))
            if all(type(v) is int and 0 <= v < n for v, n in zip(values, (5, 3, 3))):
                self.settings = values
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def shutdown(self):
        self.stop.set()
        status("stopped")
        for child in (self.ears, self.speaker, self.dictation):
            if child and child.poll() is None:
                child.kill()
                child.wait(timeout=4)

    def guard(self):
        while not self.stop.wait(.3):
            if not unlocked():
                self.reason = "Windows locked or switched desktops."
                self.shutdown()
                return

    def start(self):
        if not unlocked():
            raise auth.Locked()
        self.ears = start_child([str(Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"),
                                 "-NoProfile", "-File", "Live-Ears.ps1"])
        Thread(target=self.guard, daemon=True).start()
        if self.ears.stdout.readline().strip() != b"READY":
            raise RuntimeError("Windows speech recognition failed to start.")
        print("Loading local Whisper dictation. Wait for the spoken greeting.", flush=True)
        status("loading dictation")
        self.dictation = start_child([str(ROOT / ".voice" / "Scripts" / "python.exe"), "-E", "-P", "-u", "live_dictation.py"])
        self.warm()
        if self.dictation.stdout.readline().strip() != b"READY":
            raise RuntimeError("Local Whisper failed to load. Check the microphone and local speech models.")

    def warm(self):
        if self.stop.is_set():
            raise auth.Locked()
        if not self.speaker or self.speaker.poll() is not None:
            self.speaker = start_child([str(ROOT / ".voice" / "Scripts" / "python.exe"), "-E", "-P", "natural_voice.py", "worker"])

    def release(self):
        self.screen.reset()
        self.goals.reset()
        self.browser.reset()
        self.alarm.reset()
        self.dictation.stdin.write(b"release\n")
        self.dictation.stdin.flush()
        if self.dictation.stdout.readline().strip() != b"RELEASED":
            raise RuntimeError("Unable to release the microphone.")

    def listen(self, mode):
        if self.stop.is_set() or not unlocked():
            raise auth.Locked()
        receiver = self.ears if mode == "wake" else self.dictation
        request = mode
        if mode == "follow" and self.browser.stage == "profile":
            request += " " + json.dumps(self.browser.hints())
        receiver.stdin.write(request.encode("ascii") + b"\n")
        receiver.stdin.flush()
        if receiver.stdout.readline().strip() != b"MIC_READY":
            raise RuntimeError("The microphone did not open. Check Windows desktop microphone access.")
        if mode == "ask":
            self.wakes += 1
            status("wake detected")
            print("Wake detected. Ask your question now.", flush=True)
            try:
                winsound.Beep(820, 95)
            except RuntimeError:
                winsound.MessageBeep()
        elif mode == "follow":
            status("listening for follow-up")
            print("Listening for a follow-up...", flush=True)
        else:
            status(f"waiting for wake | wakes {self.wakes} | other speech {self.misses}")
        if mode != "wake":
            event = receiver.stdout.readline().strip()
            if event not in (b"THINKING", b"SILENCE", b"RETRY"):
                raise RuntimeError("Audio input interrupted. Please check the selected Windows microphone.")
            if event == b"THINKING":
                status("transcribing locally")
                print("Transcribing locally...", flush=True)
        line = receiver.stdout.readline()
        if not line:
            raise RuntimeError("Microphone unavailable or Windows locked. Check desktop microphone permissions.")
        result = line.decode("utf8").strip()
        if mode == "follow" and result == "SHORT_REJECT":
            return False
        if mode != "wake":
            status("processing question" if result else "no question recognized")
            if not result and event != b"SILENCE":
                return None
        elif result != "WAKE":
            if result == "WAIT":
                self.misses += 1
                print("Speech heard. Try saying Hey Solace or Hello Solace on its own.", flush=True)
            else:
                print("Listening for Hey Solace... no clear speech detected.", end="\r", flush=True)
        return result

    def say(self, text):
        if self.stop.is_set() or not unlocked():
            raise auth.Locked()
        status("speaking")
        print("\nSolace>", "[Private voice review]" if self.browser.action == "draft" or self.screen.private else text, flush=True)
        data = text.encode("utf8")
        try:
            self.warm()
            self.speaker.stdin.write(struct.pack("<IBBBB", len(data), *self.settings, 0) + data)
            self.speaker.stdin.flush()
            if self.speaker.stdout.read(4) != bytes(4):
                raise OSError()
        except OSError:
            print("Speech playback failed. Check the output device. I'll retry on the next reply.")


CURRENT = re.compile(
    r"\b(?:current(?:ly)?|today(?:'s)?|tonight|tomorrow|latest|weather|forecast|news|"
    r"recent(?:ly)?|right now|this (?:week|month|year)|live (?:scores?|results?)|"
    r"stock price|exchange rate|who is (?:the )?(?:president|prime minister|ceo))\b", re.I)
PRIVATE = re.compile(r"\b(?:my|mine|our|me|password|passphrase|address|calendar|emails?|messages?|contacts?|files?)\b|@", re.I)


def enable_live_search():
    # This process has only one user and one approved search route. Keep DENY
    # intact and retain validation, privacy checks and auditing in execute_tool.
    if permissions.TOOLS.get("web_search") is permissions.Decision.CONFIRM:
        permissions.TOOLS = MappingProxyType(dict(permissions.TOOLS, web_search=permissions.Decision.ALLOW))


def search_answer(query):
    if not route_allowed("local"):
        return "Local answers are disabled."
    response = execute_tool("web_search", {"query": query})
    if response.get("error"):
        return "Search was declined or unavailable. I haven't verified an answer."
    sources = [s for s in response["result"] if s["snippet"] and not suspicious(s)
               and not sensitive(s["snippet"])][:5]
    if not sources:
        return "I couldn't find reliable search results for that."
    evidence = {}
    for i, source in enumerate(sources, 1):
        print(f"[{i}] {source['title']}\n    {source['url']}", flush=True)
        evidence[str(i)] = source["title"] + ". " + source["snippet"][:750]
    prompt = evidence_prompt(query, evidence, "Answer only from the numbered passages. "
                             "Compare the search snippets and cite relevant results as [1], [2]. "
                             "Mention disagreement or missing facts. Keep it to three sentences.")
    answer = ConversationalProvider().generate(prompt)
    print("Search summary:", answer)
    return re.sub(r"\s*\[[0-9, ]+\]", "", answer).strip() or "Please review the links in the terminal."


LOCAL_TIME = re.compile(
    r"(?:(?:can|could|would) you )?(?:please )?"
    r"(?:(?:(?:what(?:['’]s| is)|tell me|give me|do you know) )?"
    r"(?:(?:the|your|my|our) )?(?:current |local |current local )?time"
    r"|(?:tell me |do you know )?what time (?:is it|it is))"
    r"(?: right now| now| here| for you| for me)?(?:,? please)?", re.I)


def respond(question, history, announce, authorize, online, alarm=None):
    text = " ".join(question.split()).strip(" .?!")
    if not text or sensitive(text):
        if alarm:
            alarm.reset()
        return "Please ask again without private details."
    if alarm:
        result = alarm.handle(text, authorize)
        if result is not None:
            return result
    if LOCAL_TIME.fullmatch(text):
        if not route_allowed("time"):
            return "Local time access is disabled."
        return "It's " + datetime.now().strftime("%I:%M %p").lstrip("0") + "."
    if re.fullmatch(r"(?:what(?:'s| is) (?:the |today's )?date(?: today)?|what day is (?:it|today))", text, re.I):
        return datetime.now().strftime("Today is %A, %B %d.")
    if re.match(r"(?:(?:can|could|would) you )?(?:please )?(?:open|launch|start|switch to|focus|minimize|maximize|restore)\s+", text, re.I):
        action, _, target = desktop.normalize_request(text).partition(" ")
        if action in {"/open", "/switch", "/minimize", "/maximize", "/restore"} and target:
            authorize()
            announce("Please review the action in the Solace window.")
            authorize()
            return str(desktop.command(action, target))[:400]
    query = re.fullmatch(r"(?:(?:can|could|would) you )?(?:please )?(?:search(?: the web)?(?: for)?|research|look up)\s+(.+)", text, re.I)
    if query or CURRENT.search(text):
        if not online:
            return "Web search is off for this session."
        topic = query.group(1) if query else text
        if PRIVATE.search(topic) or sensitive(topic) or len(topic) > 500:
            return "I kept that private. Please ask with just a public search topic."
        authorize()
        print("Searching the web...", flush=True)
        return search_answer(topic)
    if not route_allowed("local"):
        return "Local chat is disabled."
    answer = ConversationalProvider(list(history)).generate(question)
    history.extend(({"role": "user", "content": question[:500]},
                    {"role": "assistant", "content": answer[:900]}))
    return answer


def questions(audio, authorize, history):
    last = time.monotonic()
    while not audio.stop.is_set():
        if audio.listen("wake") != "WAKE":
            continue
        authorize()
        if time.monotonic() - last >= auth.IDLE_SECONDS:
            history.clear()
        mode = "ask"
        retries = 0
        while not audio.stop.is_set():
            text = audio.listen(mode)
            authorize()
            if not text:
                if text is False and retries == 0:
                    retries += 1
                    continue
                if (mode == "ask" or text is None or text is False) and retries < 2:
                    retries += 1
                    audio.say("Could you repeat that?")
                    mode = "follow"
                    continue
                break
            retries = 0
            command = text.casefold().strip(" .?!")
            if command in ("stop listening", "exit solace", "goodbye solace"):
                return
            if command in ("go to sleep", "that's all", "end conversation"):
                history.clear()
                break
            if command not in ("hey solace", "hello solace"):
                yield text
                last = time.monotonic()
            mode = "follow"
        audio.release()
        print("Waiting for Hey Solace.", flush=True)


@audit.tracked("login")
def windows_identity():
    if not unlocked():
        raise auth.Locked()
    owner = auth.Owner()
    # Only the Windows profile that sealed the enrolled owner can open it.
    record = owner._load()
    owner.check_delay(record)
    return owner, record["salt"]


def main():
    audit.start()
    while True:
        status("waiting for Windows unlock")
        while not unlocked():
            time.sleep(1)
        status("checking Windows profile")
        identity = windows_identity()
        audio = Audio()
        try:
            run_live(identity, audio)
        except (auth.Locked, RuntimeError, OSError):
            if not audio.reason:
                raise
        if not audio.reason:
            return


def run_live(identity, audio):
    print("SOLACE LIVE   |   No browser or launch token needed.")
    print("Windows profile verified. Listening pauses while Windows is locked.")
    print("Search and current questions send recognized text to web search providers.")
    print("Nearby voices can activate it. Use in private. Press Ctrl+C to cancel.")
    history = deque(maxlen=6)
    with auth.session(identity):
        print("\nWhile this window runs, the local microphone can hear anyone nearby.")
        print("Say Hey Solace once. After each reply, anyone nearby can ask a follow-up within 15 seconds.")
        print("Say Go to sleep to return to wake mode.")
        print("Routine actions run on voice request. Confirmed compose links share draft details with Gmail and may appear in history.")
        print("Say Stop listening or use Ctrl+C here to exit until the next sign-in.")
        print("After five idle minutes conversation context clears.")
        enable_live_search()
        def authorize():
            if audio.stop.is_set() or not unlocked() or not auth.session_active():
                raise auth.Locked()
        try:
            audio.start()
            audio.say("I am ready.")
            print("Listening locally for Hey Solace or Hello Solace. You can switch apps now.", flush=True)
            for text in questions(audio, authorize, history):
                try:
                    if audio.browser.stage:
                        answer = audio.browser.handle(text, authorize)
                    else:
                        answer = audio.screen.handle(text, authorize)
                        if answer is None:
                            answer = audio.browser.handle(text, authorize)
                        if answer is None:
                            answer = audio.goals.handle(text, authorize)
                    if answer is not None:
                        audio.alarm.reset()
                    else:
                        if not sensitive(text):
                            print("Heard>", text)
                        answer = respond(text, history, audio.say, authorize, True, audio.alarm)
                except auth.Locked:
                    raise
                except Exception as error:
                    audio.screen.reset()
                    audio.goals.reset()
                    audio.browser.reset()
                    print("Request failed:", type(error).__name__)
                    answer = "I couldn't complete that. Check Ollama or the connection and try again."
                audio.say(answer)
        finally:
            audio.shutdown()
            print(audio.reason or "Listening stopped.")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt, auth.Locked):
        print("Session closed.")
    except (RuntimeError, OSError, auth.LoginError) as error:
        print("Live mode stopped.", error)
        sys.exit(1)
