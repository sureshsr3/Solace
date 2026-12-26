"""One foreground window at a time; observations are never action instructions."""
from pathlib import Path
import re
import subprocess
import time

import desktop
import desktop_input
import permissions
import screen_reader as reader
import security_audit as audit
import vision
import window_control as windows
from evidence import suspicious
from privacy import sensitive

YES = {"yes", "yes please", "yes, please", "go ahead", "confirm"}
BLOCKED = re.compile(r"\b(send|post|publish|submit|delete|remove|erase|pay|buy|order|purchase|transfer|install|allow|accept|agree|authorize|approve|confirm|share|sign|login|password|checkout|subscribe|unsubscribe|discard|reset|upload|download|run|execute)\b", re.I)
WORDS = "zero one two three four five six seven eight nine ten".split()
PRIVATE = re.compile(r"\b(?:inbox|gmail|outlook|messages|whatsapp|bank\w*|payment|checkout|"
                     r"passwords?|billing|medical|health record|private|incognito|account security|"
                     r"tax return|payroll|wallet|login|sign in|one.time code)\b", re.I)
REVIEW = re.compile(r"\b(?:yes|ok|continue|agree|apply|save|close|exit|cancel|clear|block|"
                    r"enable|disable|turn on|turn off|trust|connect|join|leave|invite|reply|forward|"
                    r"book|reserve|update|change|start trial|complete|finish|sync|report|archive|"
                    r"trash|move|overwrite|replace|unsubscribe|grant|revoke|unlock|redeem|merge|"
                    r"commit|push|deploy|restart|shut down|log out|settings|permissions?)\b", re.I)


def private_window(win):
    title = getattr(win, "title", "")
    return bool(PRIVATE.search(win.key + " " + title) or sensitive(title))


def foreground():
    hwnd = windows.win32gui.GetForegroundWindow()
    _, pid = windows.win32process.GetWindowThreadProcessId(hwnd)
    path = Path(windows.psutil.Process(pid).exe())
    key = path.stem.lower()
    if not re.fullmatch(r"[\w .-]{1,64}", key) or key in {
            "consent", "credentialuibroker", "logonui", "keepass", "keepassxc",
            "1password", "bitwarden", "lockapp"}:
        raise ValueError
    for name, app in desktop.APPLICATIONS.items():
        if Path(app.filename).name.lower() == path.name.lower():
            key = name
            if not desktop._enabled(key):
                raise ValueError
    approved = {path: key}
    win = windows.inspect(hwnd, approved)
    if not win or windows.win32gui.IsIconic(hwnd):
        raise ValueError
    return win, approved


def focused(win):
    shell = Path(desktop.win32api.GetSystemDirectory()) / "WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-File",
                             str(Path(__file__).with_name("Live-Focus.ps1")), str(win.hwnd)],
                            capture_output=True, timeout=6, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode or not re.fullmatch(rb"-?\d+(,-?\d+)+", result.stdout):
        raise ValueError
    return result.stdout


def parse(raw):
    text = re.sub(r"^(?:now |then )?(?:(?:can|could|would|will) you )?(?:please )?", "", raw.strip(), flags=re.I)
    key = text.casefold().strip(" .?!")
    tab = re.fullmatch(
        r"(?:(?:switch|change|move|go|jump|select|show|open)(?: (?:the |this |my )?(?:browser )?tabs?)? (?:to )?)?"
        r"(?:the )?(next|previous|prior|left|right)(?: (?:browser )?(?:tab|one))?"
        r"(?: in (?:chrome|edge|firefox|brave))?(?:,? please)?", key)
    if tab and re.search(r"\btabs?\b", key):
        return "tab", "next-tab" if tab[1] in ("next","right") else "previous-tab"
    if key in {"scroll down", "page down", "scroll up", "page up", "go to the top", "go to the bottom"}:
        return "scroll", {"go to the top":"home", "go to the bottom":"end"}.get(key, "page-" + key.split()[-1])
    if key in {"list buttons", "show buttons", "what can i click", "list controls", "what buttons are there", "list links"}:
        return "list", ""
    if key in {"read this", "read this screen", "read the screen", "read my screen", "read this page", "read this window", "read what's on my screen"}:
        return "read", ""
    if key in {"what's on my screen", "what’s on my screen", "what is on my screen",
               "what's on the screen", "what is on the screen", "what am i looking at"}:
        return "overview", ""
    if key.startswith(("type ", "dictate ")):
        return "type", text.split(maxsplit=1)[1]
    match = re.fullmatch(r"(?:click|press|select|tap|activate)(?: on)? (?:the )?(.+?)(?: button| link| tab)?", key)
    if match:
        return "click", match[1]
    if re.search(r"\b(?:my screen|on screen|the screen|this screen|this page|this window|this website|this error|this image|this dialog|this chart|this webpage|this web page)\b", key) or key in {
            "what am i looking at", "what do you see", "what can you see", "explain this", "summarize this"}:
        return "see", text
    return None


def permitted(kind):
    actions = {"overview":("/ocr","/inspect"),"see": ("/screen","/inspect","/understand","/ocr"), "list":("/inspect",),
               "read":("/ocr",), "click":("/inspect","/activate"), "type":("/type","/switch"),
               "tab":("/shortcut","/switch"), "scroll":("/shortcut","/switch")}[kind]
    return (permissions.WINDOWS.get("/windows") is permissions.Decision.ALLOW
            and all(permissions.WINDOWS.get(a) is permissions.Decision.CONFIRM for a in actions)
            and (kind != "see" or (permissions.VISION is permissions.Decision.CONFIRM
                                   and permissions.route_allowed("local"))))


def normalized(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


class Screen:
    def __init__(self):
        self.reset()

    def reset(self):
        self.pending = None
        self.menu = None
        self.private = False

    def handle(self, raw, authorize):
        self.private = False
        try:
            return self.process(raw, authorize)
        except Exception:
            self.reset()
            return "I couldn't verify that window or input field. Please keep it in front and try again."

    def process(self, raw, authorize):
        if not self.pending:
            request = parse(raw)
            if not request:
                return None
            kind, value = request
            if sensitive(value) or suspicious(value) or not value.isprintable() or len(value) > 256:
                return "Please use a shorter request without sensitive details."
            if kind == "click" and BLOCKED.search(value):
                return "Please handle that control yourself."
            authorize()
            if not permitted(kind):
                return "Screen access is disabled for that action."
            win, paths = foreground()
            if kind == "tab" and win.key not in {"chrome","edge","brave","firefox"}:
                return "Bring the browser window to the front first."
            if kind == "type" and win.key in {"cmd","powershell","pwsh","windowsterminal","conhost","wezterm-gui","mintty"}:
                return "I won't dictate into a command terminal."
            field = focused(win) if kind == "type" else None
            start, row = time.monotonic(), None
            self.private = True
            if ((kind in {"overview","read","see","list","type"} and private_window(win))
                    or (kind == "type" and PRIVATE.search(value))):
                self.pending = (start, win, paths, kind, value, field, None)
                verb = f"Type {value}" if kind == "type" else "Read potentially private content aloud"
                return f"{verb} in {win.key}? Say yes or cancel."
        else:
            start, win, paths, kind, value, field, row = self.pending
            self.pending = None
            self.private = True
            if raw.casefold().strip(" .?!") not in YES:
                return "Cancelled."

        def active():
            authorize()
            return permitted(kind) and foreground() == (win, paths)

        if time.monotonic()-start > 60 or not active():
            return "The window changed or the request expired. Please ask again."
        audit.record("window.permission", "allowed", "/inspect" if kind in ("list","click") and not row else
                     {"overview":"/ocr","read":"/ocr","see":"/understand","type":"/type","scroll":"/shortcut","tab":"/shortcut","click":"/activate"}.get(kind))
        if kind in ("scroll","type","tab"):
            action = desktop_input.Action("/type" if kind=="type" else "/shortcut", value)
            if kind == "type" and focused(win) != field:
                return "The input field changed. I stopped."
            if active() and desktop_input.perform(win, paths, action, None):
                if kind == "tab":
                    self.menu = None
                    for _ in range(10):
                        time.sleep(.08)
                        current, _ = foreground()
                        if current.hwnd != win.hwnd or current.pid != win.pid:
                            break
                        if current.title != win.title:
                            return "Switched tabs."
                    return "I sent the shortcut, but couldn't verify a tab change."
                return "Input sent."
            return "I couldn't verify the input."
        if kind == "see":
            image = reader.capture(win, paths)
            if image and active():
                labels = reader.control_context(win, paths) or []
                result = vision.understand(image, vision.screen_question(value), labels, active, summary_only=True)
                if result and active():
                    return result
            if not active():
                return "The window changed."
            return "I couldn't interpret that window. Try read this page or list buttons."
        if kind in ("read","overview"):
            data = reader._snapshot("/ocr", win, paths)
            if not active():
                return "I couldn't read the window."
            lines = [r["text"] for r in (data or {}).get("rows",[]) if reader._label(r["text"]) != "[withheld]"]
            if kind == "overview":
                labels = reader.control_context(win,paths) or []
                if not active():
                    return "The window changed."
                return (f"You're in {win.key}. " + (" ".join(lines)[:200] or "No readable text.") +
                        (". Controls include " + ", ".join(labels[:4]) if labels else ""))
            return " ".join(lines)[:750] or "No readable public text found."
        if row:
            return self.activate(win, paths, row, active)
        for attempt in range(2):
            data = reader._snapshot("/inspect", win, paths)
            if not data or not active():
                return "Windows didn't expose those controls."
            rows = [r for r in data["rows"] if reader._code(r) and not BLOCKED.search(r["text"])]
            if (attempt or win.key not in {"chrome","edge","brave"} or
                    any(r["text"] not in {"Minimize","Maximize","Restore","Close"} for r in rows)):
                break
            time.sleep(.4)
        if kind == "list":
            self.menu = (win, rows[:10])
            return ". ".join(f"{i}, {r['text'][:65]}" for i,r in enumerate(rows[:10],1)) or "No supported controls found."
        number = re.fullmatch(r"(?:number |button )?(\w+)", value)
        numbered = False
        if number and self.menu and self.menu[0] == win:
            token = number[1]
            index = WORDS.index(token) if token in WORDS else int(token) if token.isdecimal() else 0
            if 1 <= index <= len(self.menu[1]):
                wanted = self.menu[1][index-1]
                rows = [r for r in rows if r == wanted]
                numbered = True
            else:
                rows = [r for r in rows if normalized(r["text"]) == normalized(value)]
        else:
            rows = [r for r in rows if normalized(r["text"]) == normalized(value)]
        if len(rows) != 1 or (data.get("limited") and not numbered):
            return "I couldn't identify one control. Say list buttons."
        row = rows[0]
        if not (REVIEW.search(row["text"]) or PRIVATE.search(row["text"]) or
                row["operation"] == "toggle" or private_window(win)):
            return self.activate(win, paths, row, active)
        self.pending = (time.monotonic(), win, paths, kind, value, field, row)
        return f"Activate {row['kind']} {row['text']} in {win.key}? Say yes or cancel."

    def activate(self, win, paths, row, active):
        if not active() or BLOCKED.search(row["text"]):
            return "The target changed or needs manual review."
        self.menu = None
        if reader.activate(win, paths, row):
            audit.record("window.execution", "success", "/activate")
            return "Control activated."
        return "I couldn't confirm activation. Check the window."

