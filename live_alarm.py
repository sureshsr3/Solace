"""One confirmed, local alarm per unlocked Live session."""
from datetime import datetime, timedelta
import re
import threading
import winsound

WORDS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()


def parse_time(text, now):
    for n, word in enumerate(WORDS):
        text = re.sub(r"\b" + word + r"\b", str(n), text)
    text = re.sub(r"(?<=[apm])\.", "", text.lower()).strip()
    rel = re.fullmatch(r"(?:for )?(?:in )?(\d{1,3}) (second|minute|hour)s?", text)
    if rel:
        seconds = int(rel[1]) * {"second": 1, "minute": 60, "hour": 3600}[rel[2]]
        if 0 < seconds <= 86400:
            return now + timedelta(seconds=seconds), f"in {rel[1]} {rel[2]}" + ("s" if rel[1] != "1" else "")
    clock = re.fullmatch(r"(?:(?:for|at) )?(\d{1,2})(?:[.: ]([0-5]\d))?\s*([ap])\s*m", text)
    if clock and 1 <= int(clock[1]) <= 12:
        hour = int(clock[1]) % 12 + (12 if clock[3] == "p" else 0)
        due = now.replace(hour=hour, minute=int(clock[2] or 0), second=0, microsecond=0)
        if due <= now:
            due += timedelta(days=1)
        return due, due.strftime("on %A at %I:%M %p")
    return None


class Alarm:
    def __init__(self, stop, unlocked):
        self.stop = stop
        self.unlocked = unlocked
        self.active = None
        self.reset()

    def reset(self):
        self.asking = False

    def ring(self):
        print("Solace alarm!", flush=True)
        for _ in range(8):
            if self.stop.is_set() or not self.unlocked():
                return
            winsound.Beep(880, 350)
            if self.stop.wait(.2):
                return

    def handle(self, question, authorize):
        text = " ".join(question.lower().split()).strip(" .?!")
        if text in ("cancel alarm", "cancel the alarm", "cancel my alarm"):
            self.reset()
            if self.active:
                self.active.cancel()
                self.active = None
            return "Alarm cleared."
        if self.asking and text in ("no", "cancel", "never mind", "nevermind"):
            self.reset()
            return "No alarm set."
        request = re.fullmatch(r"(?:(?:can|could|would|will) you )?(?:please )?set (?:me )?(?:(?:an|the|my) )?alarm(?: (.+))?", text)
        waiting = self.asking
        self.reset()
        if re.search(r"\bkeep an eye on (it|that|the time)\b", text):
            return "I'm not monitoring anything yet. Would you like to set an alarm? Say set an alarm and the time."
        if not request and not waiting:
            return None
        now = datetime.now()
        value = parse_time((request[1] or "") if request else text, now)
        if not request and not value and not re.search(r"\d|\b(?:am|pm|minutes?|hours?)\b", text):
            return None
        if self.active and self.active.is_alive():
            return "An alarm is running. Say cancel alarm before setting another."
        self.asking = True
        if not value:
            return "What time?"
        due, label = value
        self.reset()
        authorize()
        self.active = threading.Timer((due-now).total_seconds(), self.ring)
        self.active.daemon = True
        self.active.start()
        return f"Alarm set {label}. Keep Live open and Windows awake and unlocked."
