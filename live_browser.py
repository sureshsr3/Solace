"""Voice-confirmed Chrome launches and unsent Gmail compose links."""
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode

import desktop
from privacy import sensitive
from permissions import route_allowed
from personal_api import ConversationalProvider
import security_audit as audit

GMAIL = "https://mail.google.com/mail/u/0/"
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()


def profiles():
    root = Path(os.environ["LOCALAPPDATA"]) / "Google/Chrome/User Data"
    cache = json.loads((root / "Local State").read_text(encoding="utf8"))["profile"]["info_cache"]
    rows = []
    for folder, info in cache.items():
        if not re.fullmatch(r"Default|Profile [0-9]+", folder) or info.get("is_omitted"):
            continue
        if not (root / folder / "Preferences").is_file():
            continue
        name = " ".join(str(info.get("name", "")).split())[:45]
        rows.append((folder, name if name and not sensitive(name) else folder))
    return sorted(rows, key=lambda row: int(row[0].split()[-1]) if row[0] != "Default" else 0)


def address(value):
    text = value.lower().strip(" .?!")
    for word, symbol in (("at sign", "@"), ("at", "@"), ("dot", "."), ("underscore", "_"),
                         ("dash", "-"), ("plus", "+")):
        text = re.sub(r"\s+" + word + r"\s+", symbol, text)
    text = re.sub(r"\s*([@._+-])\s*", r"\1", text)
    if re.fullmatch(r"[a-z0-9_+-]+(?:\.[a-z0-9_+-]+)*@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,63}", text) and len(text) <= 254:
        return text
    return ""


def launch(folder, url):
    target = desktop._target(desktop.APPLICATIONS["chrome"])
    keys = {"APPDATA", "LOCALAPPDATA", "USERPROFILE", "TEMP", "TMP", "PROGRAMDATA",
            "PROGRAMFILES", "PROGRAMFILES(X86)", "SYSTEMDRIVE", "USERNAME", "USERDOMAIN",
            "SYSTEMROOT", "WINDIR", "COMPUTERNAME"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keys}
    args = [str(target.path), "--profile-directory=" + folder]
    if url:
        args.append(url)
    subprocess.Popen(args, cwd=target.path.parent, env=env, close_fds=True)


class Browser:
    def __init__(self):
        self.reset()

    def reset(self):
        self.profile = None
        self.options = []
        self.clear()

    def clear(self):
        self.stage = self.action = self.to = self.subject = self.body = ""
        self.duplicates = []
        self.misses = 0

    def hints(self):
        return [name for _,name in self.options if re.fullmatch(r"[\w -]{1,32}", name)][:20]

    def choose(self, value):
        self.duplicates = []
        key = " ".join(re.findall(r"\w+",value.casefold()))
        key = re.sub(r"^(?:(?:open|use|select|choose|switch to|go with|i want) )?(?:the |my )?(?:chrome )?(?:profile |option )?(?:number )?", "", key)
        key = key.removesuffix(" please").removesuffix(" profile").strip()
        names = [" ".join(re.findall(r"\w+", name.casefold())) for _,name in self.options]
        if not key:
            return None
        hits = [i for i,name in enumerate(names,1) if key == name]
        if len(hits) == 1:
            return self.options[hits[0]-1]
        if hits:
            self.duplicates = hits
            return None
        ordinals = "zero first second third fourth fifth sixth seventh eighth ninth tenth".split()
        for i,name in enumerate(names,1):
            numbers = [str(i)]
            if i < len(NUMBERS):
                numbers.append(NUMBERS[i])
            if i < len(ordinals):
                numbers.extend([ordinals[i], ordinals[i]+" one"])
            if any(key in (n, n+" "+name, name+" "+n, n+" the "+name, n+" "+name+" profile") for n in numbers):
                return self.options[i-1]
        return None

    def prompt(self, authorize):
        if not self.profile:
            self.stage = "profile"
            if self.duplicates:
                return "Which one? " + " or ".join(map(str,self.duplicates)) + "?"
            return "Which Chrome profile? Say the name or number."
        number = self.options.index(self.profile) + 1
        label = f"profile {number}, {self.profile[1]}"
        if self.action == "draft":
            for field, question in [("to", "What's the recipient's email address?"),
                                    ("subject", "What's the subject?"), ("body", "Dictate the message, or say draft for me and describe it.")]:
                if not getattr(self, field):
                    self.stage = field
                    return question
            self.stage = "confirm"
            spoken = self.to.replace("@", " at ").replace(".", " dot ").replace("_", " underscore ")
            return (f"Gmail, {label}. To {spoken}. Subject, {self.subject}. Message, {self.body}. "
                    "Say open draft, change recipient, change subject, change message, or cancel.")
        return self.open_selected(authorize)

    def handle(self, text, authorize):
        raw = " ".join(text.split())
        key = raw.casefold().strip(" .?!")
        key = re.sub(r"^(?:now |and now |and then |then )?(?:(?:could|would|can) you )?(?:please )?", "", key)
        key = re.sub(r"\bg[ -]mail\b", "gmail", key)
        if key in ("cancel", "never mind", "nevermind", "no", "stop") and self.stage:
            self.clear()
            return "Cancelled."
        if key in ("send", "send it", "send mail", "send the email", "send the mail", "send it now", "send this email"):
            return "I can open a draft. You decide when to send it in Gmail."
        if self.stage == "profile":
            if key in {"list", "list profiles", "which profiles", "show profiles"}:
                return ". ".join(f"{i}, {p[1]}" for i,p in enumerate(self.options,1))
            self.profile = self.choose(key)
            if not self.profile and not self.duplicates:
                self.misses += 1
                if self.misses >= 2:
                    self.clear()
                    return "I couldn't match a profile. I've stopped."
                return "Try just the profile number, or say list profiles."
            return self.prompt(authorize)
        if self.stage in ("to", "subject", "body"):
            if self.stage == "to":
                self.to = address(raw)
            elif sensitive(raw) or len(raw) > 600:
                return "Please dictate a shorter version without sensitive details."
            elif self.stage == "body" and key.startswith("draft for me "):
                if not route_allowed("local"):
                    return "Local writing is disabled. Please dictate the message."
                draft = ConversationalProvider().generate(
                    "Subject: " + self.subject + "\nRequest: " + raw,
                    style="Write only a short email body in plain language. Use only supplied facts. No placeholders or signature.")
                if not draft.strip() or sensitive(draft) or len(draft) > 600:
                    return "Please dictate the message instead."
                self.body = draft.strip()
            else:
                setattr(self, self.stage, raw)
            return self.prompt(authorize)
        if self.stage == "confirm":
            if self.action == "draft":
                field = {"change recipient":"to", "change subject":"subject", "change message":"body"}.get(key)
                if field:
                    setattr(self, field, "")
                    return self.prompt(authorize)
                if key != "open draft":
                    return "Say open draft or cancel."
            return self.open_selected(authorize)
        compose = re.search(r"\b(?:write|draft|compose|create|send) (?:me )?(?:(?:an?|new) )*(?:e[ -]?)?mail\b(?: to (.+))?", key)
        chrome = re.match(r"(?:open|launch|start|switch to) (?:the |my )?(?:google )?chrome\b", key)
        gmail = re.search(r"\b(?:open|launch|go to) (?:a |my |the )?gmail\b", key)
        switch = re.fullmatch(r"(?:open|use|switch to) (?:my |the )?(?:profile .+|.+ profile)", key)
        if not (compose or chrome or gmail or switch):
            return None
        if not desktop._enabled("chrome"):
            return "Chrome access is disabled."
        self.options = profiles()
        if not self.options:
            return "I couldn't find an existing Chrome profile."
        self.action = "draft" if compose else "Gmail" if gmail else "Chrome"
        if compose and compose[1]:
            self.to = address(compose[1])
        if chrome or switch or self.profile not in self.options or "profile" in key:
            hint = re.split(r"\b(?:and|then)\b", key)[0].strip()
            if chrome:
                hint = re.sub(r"^(?:with |using |in )?", "", hint[chrome.end():].strip())
            self.profile = self.choose(hint)
            if len(self.options) == 1 and not hint:
                self.profile = self.options[0]
        return self.prompt(authorize)

    def open_selected(self, authorize):
        authorize()
        if self.profile not in profiles() or not desktop._enabled("chrome"):
            self.reset()
            return "Chrome access or the profile changed. Please start again."
        url = "" if self.action == "Chrome" else GMAIL
        if self.action == "draft":
            url += "?" + urlencode(dict(view="cm", fs="1", to=self.to, su=self.subject, body=self.body))
        draft = self.action == "draft"
        self.clear()
        audit.record("desktop.permission", "allowed", "chrome")
        launch(self.profile[0], url)
        audit.record("desktop.execution", "success", "chrome")
        return "Opening an unsent Gmail draft. Check the sender and recipient." if draft else "Opening it."
