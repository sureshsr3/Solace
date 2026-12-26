"""Voice review and verified execution of local desktop goals."""
import re
import time
from pathlib import Path

import desktop
import goal_agent
import permissions
from privacy import sensitive
import security_audit as audit
import window_control as windows


def visible(paths):
    approved = dict(paths)
    root = Path(desktop.shell.SHGetFolderPath(0, desktop.shellcon.CSIDL_PROGRAM_FILES, 0, 0)) / "WindowsApps"
    for proc in windows.psutil.process_iter(["name"]):
        name = (proc.info["name"] or "").lower()
        key = {"calculatorapp.exe": "calculator", "notepad.exe": "notepad"}.get(name)
        if key is None or key not in paths.values():
            continue
        try:
            path = Path(proc.exe())
            rel = path.relative_to(root).as_posix().lower()
        except (windows.psutil.Error, OSError, ValueError):
            continue
        if re.fullmatch(r"microsoft\.windows" + key + r"_[0-9.]+_(?:x64|arm64|x86)__8wekyb3d8bbwe/"
                        + ("calculatorapp.exe" if key == "calculator" else r"(?:notepad/)?notepad\.exe"), rel):
            approved[path] = key
    return windows.available(approved), approved


def canon(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def named_apps(text):
    for key, app in desktop.APPLICATIONS.items():
        if any(re.search(r"\b" + re.escape(label) + r"\b", text)
               for label in (key, app.label.lower(), *app.aliases)):
            yield key


def direct(text, previous):
    steps = []
    verb = None
    for piece in re.split(r"\s*(?:,?\s+and(?: then)?\s+|,?\s+then\s+|,\s*)", text):
        piece = piece.strip()
        if not piece:
            continue
        piece = re.sub(r"^(?:bring up|pull up|fire up|run|start up) ", "open ", piece)
        piece = re.sub(r"^(?:bring|put) (.+?) (?:to the front|in front)$", r"focus \1", piece)
        piece = re.sub(r"^make (.+?) (?:full screen|bigger|maximized)$", r"maximize \1", piece)
        piece = re.sub(r"^go (?:back )?to ", "switch to ", piece)
        cmd, _, name = desktop.normalize_request(piece).partition(" ")
        if cmd in ("/open", "/switch", "/maximize", "/minimize", "/restore"):
            verb = cmd
        elif verb == "/open":
            name = piece
        else:
            return []
        name = name.removeprefix("the ").removesuffix(" window")
        if name in ("it", "that", "that one") and previous:
            key = previous
        else:
            matches = [k for k,a in desktop.APPLICATIONS.items()
                       if canon(name) in {canon(x) for x in (k, a.label, *a.aliases)}]
            if len(matches) != 1:
                return []
            key = matches[0]
        steps.append(verb + " " + key)
        previous = key
    return steps


class DesktopGoals:
    def __init__(self):
        self.reset()

    def reset(self):
        self.last = None

    def handle(self, question, authorize):
        text = " ".join(question.lower().split()).strip(" .?!")
        if sensitive(text) or len(text) > 500:
            return None
        text = re.sub(r"^(?:(?:and )?now |then )?(?:(?:can|could|would|will) you |i (?:want|need) you to )?(?:please )?", "", text)
        if text in {"what apps can you open", "list apps", "show apps"}:
            return "I can check for " + ", ".join(app.label for k,app in desktop.APPLICATIONS.items() if desktop._enabled(k))
        if not re.match(r"^(?:open|launch|start|run|bring|put|pull up|fire up|go to|go back to|focus|switch to|maximi[sz]e|minimi[sz]e|restore|make|arrange|set up|show me|i need|i want)\b", text):
            return None
        text = text.replace("maximise", "maximize").replace("minimise", "minimize")
        apps = list(named_apps(text))
        steps = direct(text, self.last)
        if not steps and not apps:
            return None
        if not steps:
            if not permissions.route_allowed("local"):
                return "Local planning is disabled."
            try:
                proposal = goal_agent.propose(text, apps)
                steps = desktop._decode_proposal(proposal, text)
            except Exception:
                return "I couldn't plan that. Tell me which app to open or change."
        else:
            apps = [step.split()[1] for step in steps]
        if not 1 <= len(steps) <= 8:
            return "Please ask for up to eight window changes."
        try:
            required = goal_agent.conditions(steps, apps)
        except ValueError:
            return "Those window changes conflict or aren't supported."
        if not required or any(k == "chrome" and a == "/open" for a,k in required):
            return "Ask me to open Chrome separately so you can choose the profile."
        try:
            targets = self.check(required, authorize)
        except Exception:
            return "I couldn't verify all those apps or permissions. Nothing opened."
        last = steps[-1].split()[1]
        try:
            result = self.execute(required, targets, authorize)
            self.last = last
            return result
        except goal_agent.Blocked as exc:
            audit.record("goal", "blocked", "/goal")
            return "I stopped. " + str(exc)
        except Exception:
            audit.record("goal", "failed", "/goal")
            return "I couldn't verify the desktop. Check which windows changed."

    @staticmethod
    def check(required, authorize):
        authorize()
        if permissions.WINDOWS.get("/windows") is not permissions.Decision.ALLOW:
            raise goal_agent.Blocked("Window access is disabled.")
        result = {}
        for action,key in required:
            if not desktop._enabled(key) or (action != "/open" and
                    permissions.WINDOWS.get(action) is not permissions.Decision.CONFIRM):
                raise goal_agent.Blocked("Desktop access changed.")
            result[key] = desktop._target(desktop.APPLICATIONS[key])
        return result

    def execute(self, required, targets, authorize):
        agent = goal_agent.GoalRun(required)
        paths = {t.path:k for k,t in targets.items()}
        for _ in range(len(required)+1):
            if self.check(required, authorize) != targets:
                raise goal_agent.Blocked("An app changed.")
            found, approved = visible(paths)
            step = agent.decide(found)
            if step is None:
                audit.record("goal", "success", "/goal")
                return "Done. I checked the windows."
            action,key = step
            agent.attempted.add(step)
            audit.record("desktop.permission", "allowed", key)
            authorize()
            if action == "/open":
                desktop._launch(targets[key].path)
                for _ in range(25):
                    time.sleep(.2)
                    authorize()
                    if any(w.key == key for w in visible(paths)[0]):
                        break
            elif not windows.apply(action, agent.bound[key], approved):
                raise goal_agent.Blocked("Windows didn't confirm the change.")
        raise goal_agent.Blocked("I couldn't verify all changes.")
