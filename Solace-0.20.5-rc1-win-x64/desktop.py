"""Direct, authenticated Windows desktop commands. No model or shell dispatch."""
from dataclasses import dataclass
from difflib import get_close_matches
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
from types import MappingProxyType

import win32api
import win32con
import win32process
from win32com.shell import shell, shellcon

import auth
from job_context import current_job
import permissions
from privacy import sensitive
import security_audit as audit
import window_control as windows
import desktop_input
import screen_reader
import workflow_store
import browser_control
import research_memory
import goal_agent
import tool_agent
import agent_context
import agent_team
import vision
import visual_memory


@dataclass(frozen=True)
class Application:
    label: str
    filename: str
    aliases: tuple[str, ...] = ()
    user_folder: str | None = None


WINDOW_COMMANDS = frozenset(permissions.WINDOWS)
COMMANDS = frozenset({"/apps", "/open", "/find-app", "/plan", "/ai-plan", "/goal", "/workflow",
                      "/browser", "/research", "/agent", "/context", "/team", "/vision"}) | WINDOW_COMMANDS
OFFICE = "Microsoft Office/root/Office16/"
APPLICATIONS = MappingProxyType({
    "calculator": Application("Calculator", "calc.exe", ("calc",)),
    "notepad": Application("Notepad", "notepad.exe", ("text editor", "editor")),
    "character-map": Application("Character Map", "charmap.exe", ("charmap",)),
    "chrome": Application("Google Chrome", "Google/Chrome/Application/chrome.exe", ("browser",), "AppData/Local"),
    "edge": Application("Microsoft Edge", "Microsoft/Edge/Application/msedge.exe", ("browser", "ms edge")),
    "brave": Application("Brave Browser", "BraveSoftware/Brave-Browser/Application/brave.exe", ("browser",), "AppData/Local"),
    "firefox": Application("Mozilla Firefox", "Mozilla Firefox/firefox.exe", ("browser",)),
    "vscode": Application("Visual Studio Code", "Microsoft VS Code/Code.exe",
                          ("vs code", "code", "editor", "code editor"), "AppData/Local/Programs"),
    "word": Application("Microsoft Word", OFFICE + "WINWORD.EXE", ("ms word", "office")),
    "excel": Application("Microsoft Excel", OFFICE + "EXCEL.EXE", ("ms excel", "office")),
    "powerpoint": Application("Microsoft PowerPoint", OFFICE + "POWERPNT.EXE", ("power point", "office")),
    "onenote": Application("Microsoft OneNote", OFFICE + "ONENOTE.EXE", ("one note", "office")),
})


@dataclass(frozen=True)
class Target:
    path: Path
    identity: tuple[int, int, int, int]

    def __str__(self):
        return str(self.path)


def _roots(app):
    if "/" not in app.filename:
        yield Path(win32api.GetSystemDirectory())
        return
    for folder in (shellcon.CSIDL_PROGRAM_FILES, shellcon.CSIDL_PROGRAM_FILESX86):
        yield Path(shell.SHGetFolderPath(0, folder, 0, 0))
    if app.user_folder:
        yield Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PROFILE, 0, 0)) / app.user_folder


def _target(app):
    relative = Path(app.filename)
    if relative.anchor or ".." in relative.parts or relative.suffix.lower() != ".exe":
        raise ValueError("Invalid desktop target")
    for root in _roots(app):
        path = root / relative
        try:
            info = path.lstat()
            if (not path.is_absolute() or not stat.S_ISREG(info.st_mode)
                    or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    or path.resolve(strict=True) != path):
                continue
        except (OSError, RuntimeError):
            continue
        return Target(path, (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns))
    raise FileNotFoundError


def normalize_request(line):
    """Translate direct app requests before the terminal considers any model route."""
    click = re.fullmatch(r"(?:(?:can|could|would) you )?(?:please )?click +(?:the +)?(.+)",
                         line, re.I | re.ASCII)
    if click:
        parts = re.fullmatch(r"(.+?) +(in|on) +(.+?)[.?!]?", click[1], re.I | re.ASCII)
        if not parts:
            return "/activate"
        label, _, app = parts.groups()
        exact, _ = _matches(app)
        if len(exact) == 1:
            app = exact[0]
        elif not re.fullmatch(r"#[0-9a-fA-F]{8}", app):
            return "/activate"
        if label.lower().endswith(" button"):
            label = "button:" + label[:-7].strip()
        return f"/activate {app} {label}"
    if line.lower() in {"list apps", "show apps", "list applications", "show installed apps"}:
        return "/apps"
    if line.lower() in {"list windows", "show windows", "show open windows", "list open windows"}:
        return "/windows"
    match = re.fullmatch(r"(?:(?:can|could|would) you )?(?:please )?"
                         r"(open|launch|start|find app|switch to|focus|minimize|maximize|restore)(?: +(.+))?",
                         line, re.I | re.ASCII | re.S)
    if not match:
        return line
    verb, argument = match.groups()
    action = {"find app": "/find-app", "switch to": "/switch", "focus": "/switch",
              "minimize": "/minimize", "maximize": "/maximize", "restore": "/restore"}.get(verb.lower(), "/open")
    argument = re.sub(r"(?:,? please)?[.?!]?$", "", argument or "", flags=re.I)
    return f"{action} {argument}".rstrip()


def _matches(argument):
    if not re.fullmatch(r"[a-zA-Z0-9 -]{1,64}", argument):
        return [], []
    query = " ".join(argument.lower().split())
    if not query:
        return [], []
    names = {key: (key, app.label.lower(), *app.aliases) for key, app in APPLICATIONS.items()}
    exact = [key for key, labels in names.items() if query in labels]
    related = [key for key, labels in names.items()
               if any(query in label for label in labels) or get_close_matches(query, labels, cutoff=0.76)]
    return exact, related


def _enabled(key):
    return permissions.DESKTOP.get(key) is permissions.Decision.CONFIRM


def catalog(keys=APPLICATIONS):
    lines = ["Use /open <app> and confirm in this terminal."]
    for key in keys:
        app = APPLICATIONS[key]
        status = "disabled"
        if _enabled(key):
            try:
                status = str(_target(app))
            except (OSError, ValueError, win32api.error):
                status = "unavailable"
        lines.append(f"{key} ({app.label}) - {status}")
    return "\n".join(lines)


def _launch(path):
    # Forward only desktop profile and Windows runtime variables, never assistant secrets.
    names = {"APPDATA", "LOCALAPPDATA", "USERPROFILE", "TEMP", "TMP", "PROGRAMDATA",
             "PROGRAMFILES", "PROGRAMFILES(X86)", "COMMONPROGRAMFILES", "SYSTEMDRIVE",
             "USERNAME", "USERDOMAIN", "COMPUTERNAME"}
    env = {k: v for k, v in os.environ.items() if k.upper() in names}
    windows = win32api.GetWindowsDirectory()
    env.update(SystemRoot=windows, WINDIR=windows, PATH=win32api.GetSystemDirectory())
    startup = win32process.STARTUPINFO()
    startup.dwFlags = win32con.STARTF_USESHOWWINDOW
    startup.wShowWindow = win32con.SW_SHOWNORMAL
    process, thread, _, _ = win32process.CreateProcess(
        str(path), f'"{path}"', None, None, False, win32con.CREATE_UNICODE_ENVIRONMENT,
        env, str(path.parent), startup)
    try:
        thread.Close()
    finally:
        process.Close()


def _interactive():
    return (current_job.get() is None and sys.stdin and sys.stdout
            and sys.stdin.isatty() and sys.stdout.isatty())


def _approved_paths():
    paths = {}
    for key, app in APPLICATIONS.items():
        if _enabled(key):
            try:
                paths[_target(app).path] = key
            except (OSError, ValueError, win32api.error):
                continue
    return paths


@dataclass(frozen=True)
class _Success:
    message: str
    window: windows.Window | None = None


def _window_command(action, argument):
    listing = action == "/windows"
    required = permissions.Decision.ALLOW if listing else permissions.Decision.CONFIRM
    sending = action in desktop_input.COMMANDS
    locating = action == "/visual"
    snapshot = action == "/snapshot"
    combining = snapshot or action == "/understand"
    comparing = False
    if snapshot:
        mode, _, argument = argument.partition(" ")
        slot = visual_memory.CURRENT.get()
        if not auth.session_active() or not _interactive() or slot is None:
            return "Window access denied."
        if mode == "clear" and not argument:
            slot.clear()
            audit.record("window.execution", "success", action)
            return "Window summary cleared."
        if mode == "show" and not argument:
            if permissions.WINDOWS.get(action) is not required:
                return "Window access denied."
            if not slot:
                return "No saved window summary."
            return f"Saved estimate for {slot['target'][0]}\n" + visual_memory.describe(slot["summary"], slot["labels"])
        if mode not in {"save", "compare"} or not argument or " -- " in argument:
            return visual_memory.USAGE
    visual = combining or locating or action == "/screen"
    reading = visual or action in screen_reader.PROMPTS
    activating = action == "/activate"

    def allowed():
        return (permissions.WINDOWS.get(action) is required and
                (not snapshot or permissions.WINDOWS.get("/understand") is required) and
                (not combining or all(permissions.WINDOWS.get(key) is permissions.Decision.CONFIRM
                                      for key in ("/screen", "/inspect", "/ocr"))) and
                (not locating or all(permissions.WINDOWS.get(key) is permissions.Decision.CONFIRM
                                     for key in ("/screen", "/inspect", "/click", "/activate"))) and
                (not visual or (permissions.VISION is permissions.Decision.CONFIRM
                                 and permissions.route_allowed("local") and auth.session_active()
                                 and _interactive())) and
                (not activating or all(permissions.WINDOWS.get(key) is permissions.Decision.CONFIRM
                                       for key in ("/inspect", "/click"))) and
                (not sending or permissions.WINDOWS.get("/switch") is permissions.Decision.CONFIRM))

    if (not auth.session_active() or not _interactive()
            or not allowed()):
        audit.record("window.permission", "denied", action)
        return "Window access denied."
    if visual:
        argument, sep, query = argument.partition(" -- ")
        try:
            if (sep or locating) and not query.strip():
                raise ValueError
            question = vision.screen_question(query)
        except ValueError:
            audit.record("window.permission", "invalid", action)
            return vision.SCREEN_USAGE
    if activating:
        argument, _, query = argument.partition(" ")
        button_only = query.lower().startswith("button:")
        query = (query[7:] if button_only else query).strip()
        if (not query or len(query) > 160 or not query.isprintable()
                or (argument.lower() not in APPLICATIONS and not re.fullmatch(r"#[0-9a-fA-F]{8}", argument))):
            audit.record("window.permission", "invalid", action)
            return "Use /activate <app key or window ID> <label or @control ID>."
    if sending:
        try:
            argument, operation = desktop_input.parse(action, argument)
        except ValueError as error:
            audit.record("window.permission", "invalid", action)
            return str(error)
        if argument not in APPLICATIONS and not re.fullmatch(r"#[0-9a-f]{8}", argument):
            audit.record("window.permission", "invalid", action)
            return "Use a single app key from /apps or an ID from /windows."
    try:
        approved = _approved_paths()
        items = windows.available(approved)
        if listing:
            audit.record("window.permission", "allowed", action)
            return _Success("\n".join(w.describe() for w in items) or "No supported windows found.")
        if re.fullmatch(r"#[0-9a-fA-F]{8}", argument):
            matches = [w for w in items if w.code == argument.lower()]
        else:
            exact, _ = _matches(argument)
            matches = [w for w in items if w.key in exact]
            if len(exact) > 1 and matches:
                audit.record("window.permission", "invalid", action)
                return "Choose an exact app name or window ID from /windows."
        if len(matches) != 1:
            audit.record("window.permission", "invalid", action)
            if matches:
                return "Choose one window ID:\n" + "\n".join(w.describe() for w in matches)
            return "No matching window. Refresh with /windows."
        selected = matches[0]
        if snapshot:
            question = "Briefly summarize the current window, visible task and status in under 100 words."
            if mode == "compare":
                if slot.get("target") != visual_memory.identity(selected):
                    return "Save a summary of this same window first."
                comparing = True
        verb = "Switch to" if action == "/switch" else action[1:].capitalize()
        prompt = screen_reader.PROMPTS.get(action, f"{verb} this window?")
        if visual:
            prompt = ("Send one client-area screenshot to local Moondream? "
                      "Visible private details may be read.\n" + question)
            if combining:
                prompt += "\nRead Windows OCR and controls and combine these with the visual estimate in local Qwen?"
            if snapshot:
                prompt += ("\nCompare local observations with the saved summary and labels?" if comparing else
                           "\nYou can review the summary before saving it.")
            if locating:
                prompt += "\nInspect controls for a matching label? Activation requires separate approval."
        if activating:
            prompt = "Inspect this window to find a control? Activation requires a separate approval."
        if (reading or activating) and windows.state(selected.hwnd) == "minimized":
            audit.record("window.permission", "invalid", action)
            return "Restore the window before reading it."
        if sending:
            try:
                point = desktop_input.position(selected, operation)
            except ValueError as error:
                audit.record("window.permission", "invalid", action)
                return str(error)
            prompt = f"Focus this window and perform one action?\n{operation.preview()}"
        try:
            reply = auth.terminal_input(f"{prompt}\n{selected.describe()}\nAllow once? [y/N] ")
        except auth.Locked:
            audit.record("window.permission", "cancelled", action)
            raise
        except (KeyboardInterrupt, EOFError):
            reply = ""
        if not permissions.confirmed(reply) or not _enabled(selected.key) or not allowed():
            audit.record("window.permission", "denied", action)
            return "Window action cancelled."
        audit.record("window.permission", "allowed", "/inspect" if activating else action)
        current = _approved_paths()
        if activating:
            if current != approved:
                return "Window selection changed. Refresh /windows."
            return _activate_control(selected, approved, query, button_only, allowed)
        if current == approved and reading:
            if visual:
                data = screen_reader.capture(selected, current)
                if locating:
                    label = vision.control_label(data, question, allowed) if data else None
                    if not label or not allowed() or _approved_paths() != approved:
                        audit.record("window.execution", "failed", action)
                        return "No reliable visual label. Nothing activated. Try /inspect."
                    audit.record("window.execution", "success", action)
                    return _activate_control(selected, approved, label, False, allowed, description=question)
                if combining and data and allowed():
                    labels = screen_reader.control_context(selected, current)
                    result = (vision.understand(data, question, labels, allowed, summary_only=snapshot) if labels is not None else None)
                    if result and not allowed():
                        result = None
                    if comparing and result:
                        result = visual_memory.compare(slot, result, labels)
                    elif snapshot and result:
                        try:
                            result = visual_memory.review(
                                slot, selected, result, labels, active=allowed,
                                ask=lambda prompt: permissions.confirmed(auth.terminal_input(prompt)))
                        except (EOFError, KeyboardInterrupt):
                            result = None
                        if not result:
                            audit.record("window.execution", "cancelled", action)
                            return "Summary not saved. Previous snapshot unchanged."
                elif combining:
                    result = None
                else:
                    result = vision.analyze_screen(data, question, allowed) if data else None
            else:
                result = screen_reader.read(action, selected, current)
            if result is not None:
                audit.record("window.execution", "success", action)
                return _Success(result)
        elif current == approved and sending:
            if desktop_input.perform(selected, current, operation, point):
                audit.record("window.execution", "success", action)
                return _Success(f"Input sent to {selected.key}.")
        elif current == approved and windows.apply(action, selected, current):
            audit.record("window.execution", "success", action)
            return _Success(f"{verb} {selected.key} succeeded.", selected)
    except (OSError, ValueError, win32api.error):
        pass
    audit.record("window.execution", "failed", action)
    if combining:
        return ("No combined estimate. Check window access, Windows OCR, Moondream and the configured chat model. "
                "Insufficient evidence or content filters can also prevent an answer.")
    if visual:
        return "No window estimate. Check capture support, vision dependencies, Ollama and content filters."
    if reading:
        return "Could not read this window. Check /windows and Windows OCR or accessibility support."
    if sending:
        return "Input could not be verified. Check the window before retrying."
    return "Window action could not be verified. Check /windows and try again."


def _activate_control(selected, approved, query, button_only, allowed, *, description=None):
    control, reason = screen_reader.choose(selected, approved, query, button_only)
    if control is None:
        audit.record("window.permission", "invalid", "/activate")
        return reason
    context = ""
    if description:
        if not allowed():
            return "Window access denied."
        context = f"Requested: {description}\nVisual match may be wrong. Verify the control below.\n"
    try:
        reply = auth.terminal_input(
            context + f"Window: {selected.describe()}\nControl: {screen_reader.describe(control)}\n"
            f"Allow {control['operation']} once? [y/N] ")
    except auth.Locked:
        audit.record("window.permission", "cancelled", "/activate")
        raise
    except (KeyboardInterrupt, EOFError):
        reply = ""
    if (not permissions.confirmed(reply) or not allowed() or not _interactive()
            or not _enabled(selected.key) or _approved_paths() != approved):
        audit.record("window.permission", "denied", "/activate")
        return "Control activation cancelled."
    audit.record("window.permission", "allowed", "/activate")
    done = screen_reader.activate(selected, approved, control)
    audit.record("window.execution", "success" if done else "failed", "/activate")
    return (_Success("Control action sent.") if done else
            "Could not verify activation. Check the app before retrying and refresh /inspect.")


def _plan_step(raw):
    parts = normalize_request(raw.strip()).split(maxsplit=1)
    if not parts:
        raise ValueError("Empty step.")
    name = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else ""
    if name in {"/screen", "/visual", "/understand", "/snapshot"} or name not in WINDOW_COMMANDS | {"/apps", "/open"} or permissions.authorize_command(name, arg):
        raise ValueError("Use a supported desktop action with its required arguments.")
    if name in {"/apps", "/windows"}:
        return name, ""
    if name in desktop_input.COMMANDS:
        target, _ = desktop_input.parse(name, arg)
    elif name == "/activate":
        target, _, query = arg.partition(" ")
        query = (query[7:] if query.lower().startswith("button:") else query).strip()
        if not query or len(query) > 160:
            raise ValueError("Specify a control label or ID.")
    else:
        target = arg
    if name == "/open" or not re.fullmatch(r"#[0-9a-fA-F]{8}", target):
        exact, _ = _matches(target)
        if len(exact) != 1 or not _enabled(exact[0]):
            raise ValueError("Use one enabled app from /apps or a valid window ID.")
        arg = exact[0] + arg[len(target):]
    return name, arg


def _propose(goal):
    from local_provider import LocalProvider

    apps = ", ".join(key for key in APPLICATIONS if _enabled(key))
    instructions = f"""Convert the user's desktop goal to a JSON array of 1 to 8 command strings.
Use the shortest complete sequence in order. Return [] for unclear or unsupported goals.
Do not add extra actions. Assume apps are already open. "Switch to" means /switch.
Only use /open when the user explicitly says open, launch or start.
Allowed app keys: {apps}.
Commands without arguments: /apps, /windows.
Commands taking one app key: /open, /switch, /maximize, /minimize, /restore,
/inspect (list controls), /ocr (read text).
/shortcut APP NAME where NAME is one of {', '.join(desktop_input.SHORTCUTS)}.
/activate APP LABEL and /type APP TEXT require an exact label or text from the goal.
No coordinates, shell, explanations or placeholders.
Always repeat the app key on every targeted step, even when it is the same app.
Focus Word and read its text => ["/switch word", "/ocr word"]
Switch to Word and type Meeting notes => ["/switch word", "/type word Meeting notes"]
Maximize Edge and click Settings => ["/maximize edge", "/activate edge Settings"]"""
    return LocalProvider().propose_steps(instructions, goal)


def _decode_proposal(response, goal):
    if not isinstance(response, str) or len(response) > 8192:
        raise ValueError
    steps = json.loads(response)
    if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
        raise ValueError
    for step in steps:
        if (not isinstance(step, str) or not step.isprintable() or "->" in step
                or sensitive(step)):
            raise ValueError
        name, _, arg = step.partition(" ")
        if name in {"/apps", "/windows"} and not arg:
            continue
        target, _, value = arg.partition(" ")
        if target not in APPLICATIONS:
            raise ValueError
        if name == "/open" and not re.search(r"\b(open|launch|start)\b", goal, re.I):
            raise ValueError
        if name in {"/type", "/activate"}:
            if not value or value not in goal or value.startswith("@") or value.lower().startswith("button:"):
                raise ValueError
        elif name == "/shortcut":
            if value not in desktop_input.SHORTCUTS:
                raise ValueError
        elif name not in {"/open", "/switch", "/maximize", "/minimize", "/restore",
                          "/inspect", "/ocr"} or value:
            raise ValueError
    return steps


def _preview(steps):
    return "\n".join(f"{i}. {name} {arg}".rstrip()
                     for i, (name, arg) in enumerate(steps, 1))


class _TargetUnavailable(ValueError):
    def __init__(self, target, matches):
        super().__init__("No unique app window")
        self.target = target
        self.matches = matches


def _recover_target(problem, steps):
    """Only resolve app keys before dispatch. Never replace an approved window ID."""
    if permissions.WINDOWS.get("/windows") is not permissions.Decision.ALLOW:
        raise ValueError
    target, matches = problem.target, problem.matches
    if not matches:
        reply = auth.terminal_input(
            f"No {target} window found. Make it available, then rescan once? [y/N] ")
        if not permissions.confirmed(reply):
            return None
        if not auth.session_active() or not _interactive():
            raise auth.Locked()
        matches = [w for w in windows.available(_approved_paths()) if w.key == target]
        if not matches:
            raise ValueError
    if len(matches) > 1:
        options = "\n".join(w.describe() for w in matches)
        choice = auth.terminal_input(
            f"Multiple {target} windows. Choose a listed #ID or Enter to cancel.\n{options}\nID: "
        ).strip().lower()
        if not choice:
            return None
        matches = [w for w in matches if w.code == choice]
        if len(matches) != 1:
            raise ValueError
    selected = matches[0]
    revised = list(steps)
    for i, (action, argument) in enumerate(steps):
        key, _, tail = argument.partition(" ")
        if key != target:
            continue
        if action == "/open":
            break
        revised[i] = action, f"{selected.code} {tail}".rstrip()
    return f"Proposed window for {target}\n{selected.describe()}", revised, None


def _observe_step(name, arg, launched):
    """Use only window metadata. Never interpret a command's display text."""
    if name not in WINDOW_COMMANDS or name == "/windows":
        return None
    target, _, tail = arg.partition(" ")
    if permissions.WINDOWS.get(name) is not permissions.Decision.CONFIRM:
        raise ValueError
    deadline = time.monotonic() + (3 if target in launched else 0)
    while True:
        if not auth.session_active() or not _interactive():
            raise ValueError
        matches = [w for w in windows.available(_approved_paths())
                   if target in (w.key, w.code)]
        if matches or time.monotonic() >= deadline:
            break
        time.sleep(0.2)
    launched.discard(target)
    if len(matches) != 1:
        if target in APPLICATIONS and _enabled(target):
            raise _TargetUnavailable(target, matches)
        raise ValueError
    window = matches[0]
    state = windows.state(window.hwnd)
    if name in windows.STATES and state == windows.STATES[name][0]:
        return f"{window.key} is already {state}. Skip {name}.", [], window
    if state == "minimized" and name in {"/inspect", "/ocr", "/activate"}:
        bound = f"{window.code} {tail}".rstrip()
        return (f"{window.key} is minimized. Restore it before {name}.",
                [("/restore", window.code), (name, bound)], None)
    return None


class _RevisionLimit(Exception):
    pass


def _pending_revision(steps, launched, revisions):
    name, arg = steps[0]
    try:
        change = _observe_step(name, arg, launched)
    except _TargetUnavailable as problem:
        if revisions >= 2:
            raise _RevisionLimit from problem
        recovery = _recover_target(problem, steps)
        if recovery is None:
            return "Window recovery cancelled. Remaining steps stopped."
        return recovery
    if change:
        if revisions >= 2:
            raise _RevisionLimit
        reason, replacement, satisfied = change
        return reason, replacement + steps[1:], satisfied
    return None


def _verify_goal(goal, expected, opened, review):
    """Check durable outcomes separately from the owner's assessment of the goal."""
    notes = []
    if expected or opened:
        try:
            deadline = time.monotonic() + 3
            while True:
                if not auth.session_active() or not _interactive():
                    raise auth.Locked()
                current = windows.available(_approved_paths())
                missing = opened - {w.key for w in current}
                if not missing or time.monotonic() >= deadline:
                    break
                time.sleep(0.2)
            for key in sorted(opened):
                if key in missing:
                    audit.record("goal", "unconfirmed", "/open")
                    return f"Goal unconfirmed. No visible {key} window found after launch."
                notes.append(f"{key} window available. A new instance is unverified.")
            for window, action in expected.items():
                wanted = windows.STATES[action][0]
                if window not in current or windows.state(window.hwnd) != wanted:
                    audit.record("goal", "unconfirmed", action)
                    return f"Goal unconfirmed. Could not verify the original {window.key} window is {wanted}."
                notes.append(f"Verified {window.key} {window.code} is {wanted}.")
        except (OSError, ValueError, win32api.error):
            audit.record("goal", "unconfirmed", "/ai-plan")
            return "Goal unconfirmed. Window state unavailable."
    if review:
        notes.append("Check the result in the app. Input delivery alone cannot confirm the effect of "
                     + ", ".join(sorted(review)) + ".")
    if not auth.session_active() or not _interactive():
        raise auth.Locked()
    for note in notes:
        print(note)
    reply = auth.terminal_input(f"Original goal: {goal}\nWas this goal met? [y/n, Enter to leave unconfirmed] ")
    if permissions.confirmed(reply):
        audit.record("goal", "success", "/ai-plan")
        return "Goal confirmed by you."
    if reply.strip().casefold() in {"n", "no"}:
        audit.record("goal", "failed", "/ai-plan")
        return "Goal marked incomplete. No actions repeated."
    audit.record("goal", "unconfirmed", "/ai-plan")
    return "Goal unconfirmed."


def _run_plan(argument, *, generated=False):
    if not auth.session_active() or not _interactive():
        audit.record("plan", "denied")
        return "Plans require an authenticated terminal."
    if generated:
        if (len(argument) > 800 or not argument.isprintable() or sensitive(argument)
                or not permissions.route_allowed("local")):
            audit.record("plan", "blocked", "/ai-plan")
            return "Use a non-sensitive goal of up to 800 printable characters with local AI enabled."
        try:
            response = _propose(argument)
        except Exception:
            audit.record("plan", "failed", "/ai-plan")
            return "Local planning failed. Check Ollama and the configured chat model or use /plan. Nothing ran."
        try:
            raw = _decode_proposal(response, argument)
        except (ValueError, RecursionError):
            audit.record("plan", "invalid", "/ai-plan")
            return "No valid desktop plan. Specify the apps and exact actions or use /plan. Nothing ran."
        if not auth.session_active() or not _interactive():
            audit.record("plan", "denied", "/ai-plan")
            return "Planning stopped. Terminal access lost."
    else:
        raw = argument.split("->")
    if not argument.isprintable() or len("->".join(raw)) > 2400 or (not generated and not 2 <= len(raw) <= 8):
        audit.record("plan", "invalid")
        return "Use 2 to 8 printable steps, e.g. /plan maximize chrome -> /inspect chrome."
    steps = []
    for index, part in enumerate(raw, 1):
        try:
            steps.append(_plan_step(part))
        except ValueError as error:
            audit.record("plan", "invalid")
            return f"Invalid step {index}. {error} Nothing ran."
    preview = _preview(steps)
    try:
        title = "AI proposal — check every step against your goal" if generated else "Desktop plan"
        reply = auth.terminal_input(f"{title}\n{preview}\nStart with individual approvals? [y/N] ")
        if not permissions.confirmed(reply):
            audit.record("plan", "cancelled")
            return "Plan cancelled. Nothing ran."
        audit.record("plan", "allowed")
        launched = set()
        expected = {}
        opened = set()
        review = set()
        completed = revisions = 0
        while steps:
            index = completed + 1
            name, arg = steps[0]
            if not auth.session_active() or not _interactive():
                audit.record("plan", "denied")
                return f"Plan stopped before step {index}. Terminal access lost."
            if generated:
                try:
                    change = _pending_revision(steps, launched, revisions)
                except _RevisionLimit:
                    audit.record("plan", "limited", name)
                    return "Plan stopped at the revision limit."
                except (ValueError, OSError, win32api.error):
                    audit.record("plan", "blocked", name)
                    return f"Plan stopped before {name}. Check access and choose one window with /windows."
                if isinstance(change, str):
                    audit.record("plan", "cancelled", name)
                    return change
                if change:
                    reason, remaining, satisfied = change
                    if completed + len(remaining) > 8:
                        audit.record("plan", "limited", name)
                        return "Plan stopped at the revision or action limit."
                    preview = _preview(remaining) or "No further steps."
                    reply = auth.terminal_input(
                        f"{reason}\nRevised remaining plan\n{preview}\nAccept revision? [y/N] ")
                    if not permissions.confirmed(reply):
                        audit.record("plan", "cancelled", name)
                        return "Revision declined. Remaining steps cancelled."
                    audit.record("plan", "recovered", name)
                    if satisfied is not None:
                        expected[satisfied] = name
                    revisions += 1
                    steps = remaining
                    continue
            print(f"Step {index}/{completed + len(steps)}  {name}")
            result = _execute(name, arg)
            if not isinstance(result, _Success):
                audit.record("plan", "failed", name)
                return f"Plan stopped at step {index}. {result}"
            print(result.message)
            if generated and name == "/switch":
                print("Focus was verified at the time of the switch.")
            elif generated and name in screen_reader.PROMPTS:
                print("Read completed. Check the output above for the information you wanted.")
            steps.pop(0)
            completed += 1
            if name == "/open":
                launched.add(arg)
                opened.add(arg)
            elif name in windows.STATES:
                expected[result.window] = name
            elif name in desktop_input.COMMANDS or name == "/activate":
                review.add(name)
    except auth.Locked:
        audit.record("plan", "cancelled")
        raise
    except (KeyboardInterrupt, EOFError):
        audit.record("plan", "cancelled")
        return "Plan interrupted. Check the desktop before retrying."
    audit.record("plan", "success")
    summary = f"Steps executed: {completed}. Revisions: {revisions}."
    if not generated:
        return "Plan completed. " + summary
    try:
        return summary + " " + _verify_goal(argument, expected, opened, review)
    except auth.Locked:
        audit.record("goal", "unconfirmed", "/ai-plan")
        raise
    except (KeyboardInterrupt, EOFError):
        audit.record("goal", "unconfirmed", "/ai-plan")
        return summary + " Goal unconfirmed."


def _template(body):
    if not body.isprintable() or len(body) > 2400 or sensitive(body):
        raise ValueError("Use printable, non-sensitive steps up to 2400 characters.")
    parts = body.split("->")
    if not 2 <= len(parts) <= 8:
        raise ValueError("Use 2 to 8 desktop steps separated by ->.")
    steps = []
    for part in parts:
        action, arg = _plan_step(part)
        target, _, value = arg.partition(" ")
        if target.startswith("#") or (action == "/activate" and value.lower().removeprefix("button:").strip().startswith("@")):
            raise ValueError("Use app names and control labels instead of temporary IDs.")
        if "{text}" in arg and not (action == "/type" and value == "{text}"):
            raise ValueError("Use {text} only as the entire text of a /type step.")
        steps.append((action, arg))
    canonical = " -> ".join(f"{action} {arg}".rstrip() for action, arg in steps)
    if len(canonical) > 2400 or sensitive(canonical):
        raise ValueError("Shorten the workflow or remove sensitive details.")
    return canonical


def _workflow(argument):
    if not auth.session_active() or not _interactive():
        audit.record("workflow", "denied", "/workflow")
        return "Workflows require an authenticated terminal."
    usage = "Use /workflow list, save <name> <steps>, show <name>, run <name> or delete <name>."
    verb, _, rest = argument.strip().partition(" ")
    key, _, body = rest.strip().partition(" ")
    verb, key = verb.lower(), key.lower()
    if not (verb == "list" and not rest):
        if (verb not in {"save", "show", "run", "delete"} or bool(body) != (verb == "save")
                or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", key) or sensitive(key)):
            return usage
    try:
        entries = workflow_store.entries()
    except Exception:
        audit.record("workflow", "failed", "/workflow")
        return "Could not read the workflow vault."
    if verb == "list":
        return "\n".join(entries) or "No saved workflows. " + usage
    old = entries.get(key)
    if old is None and verb != "save":
        return "Unknown workflow. Use /workflow list."
    try:
        template = None if verb == "delete" else _template(body if verb == "save" else old)
        if verb == "show":
            return template
        if verb == "run":
            if "{text}" in template:
                value = auth.terminal_input("Text for this run only (Enter cancels): ").strip()
                if not value or not value.isprintable() or "->" in value or sensitive(value):
                    return "Workflow cancelled. Use non-sensitive text without ->."
                template = template.replace("{text}", value)
            audit.record("workflow", "allowed", "/workflow")
            return _run_plan(template)
        operation = "Delete" if verb == "delete" else "Replace" if old else "Save"
        preview = f"Current: {old}\n" if old else ""
        if template:
            preview += f"New: {template}\n"
        reply = auth.terminal_input(f"{preview}{operation} workflow {key}? [y/N] ")
    except ValueError as error:
        audit.record("workflow", "invalid", "/workflow")
        return str(error)
    except (EOFError, KeyboardInterrupt):
        reply = ""
    if not permissions.confirmed(reply) or not auth.session_active() or not _interactive():
        audit.record("workflow", "cancelled", "/workflow")
        return "Workflow change cancelled."
    try:
        changed = workflow_store.change(key, old, template)
    except Exception:
        audit.record("workflow", "failed", "/workflow")
        return "Could not update the workflow vault."
    if not changed:
        return "Workflow changed elsewhere. Review it again."
    audit.record("workflow", "success", "/workflow")
    return "Workflow deleted." if template is None else "Workflow saved."


def _choose_link(source, snapshot, selector, follow):
    matches = browser_control.find_links(source, snapshot, selector)
    if not matches:
        return "No matching supported links. Try /browser links with a different filter."
    shown = matches[:15]
    listing = f"Untrusted links (showing {len(shown)} of {len(matches)} matches)\n"
    listing += "\n".join(link.describe(source) for link in shown)
    if not follow:
        return listing
    query = " ".join(selector.casefold().split())
    exact = [link for link in matches if query == (link.code if query.startswith("@") else link.label.casefold())]
    if len(exact) == 1:
        return exact[0]
    choice = auth.terminal_input(f"{listing}\nChoose a listed @ID or press Enter to cancel: ").strip().lower()
    selected = [link for link in matches if link.code == choice]
    if len(selected) != 1 or selected[0] not in shown:
        return "No unique listed link selected. Navigation cancelled."
    return selected[0]


def _library(argument):
    if not auth.session_active() or not _interactive():
        audit.record("research", "denied")
        return "Research memory requires an authenticated terminal."
    action, _, arg = argument.strip().partition(" ")
    arg = arg.strip()
    name, _, request = arg.partition(" ")
    name = name.lower()
    try:
        records = research_memory.entries()
        if action == "list" and not arg:
            return "\n".join(f"{key} | {row['saved']} | {row['question']}"
                             for key, row in records.items()) or "No saved research."
        if action in {"ask", "search"}:
            if not arg or len(arg) > 400 or not arg.isprintable() or not browser_control._clean(arg):
                return "Use a non-sensitive question or search phrase up to 400 characters."
            if action == "ask" and not permissions.route_allowed("local"):
                return "Local AI access denied."
            result = research_memory.retrieve(records, arg, action == "ask")
            if not auth.session_active() or not _interactive():
                raise auth.Locked()
            return result
        if not research_memory.valid_name(name):
            return research_memory.USAGE
        if action == "save" and request:
            if name in records:
                return "That research name already exists. Choose a new name."
            return _browser("research " + request, save_as=name)
        if action not in {"show", "delete"} or request:
            return research_memory.USAGE
        if name not in records:
            return "Unknown research name. Use /research list."
        record = records[name]
        header = f"{name} | {record['saved']} | {record['question']}"
        if action == "show":
            return f"{header}\n{record['report']}"
        reply = auth.terminal_input(f"{header}\nDelete this saved research? [y/N] ")
        if not permissions.confirmed(reply) or not auth.session_active() or not _interactive():
            audit.record("research", "cancelled")
            return "Deletion cancelled."
        if not research_memory.delete(name, record):
            return "Research changed. Review it again."
        audit.record("research", "removed")
        return "Saved research deleted."
    except (KeyboardInterrupt, EOFError):
        return "Research cancelled."
    except Exception:
        audit.record("research", "failed")
        return "Research unavailable. Check the local vault or Ollama for questions."


def _research(key, pages, question, target, allowed, save_as=None):
    def check():
        if not allowed() or not permissions.route_allowed("local") or _target(APPLICATIONS[key]) != target:
            raise ValueError

    for i, page in enumerate(pages, 1):
        check()
        reply = auth.terminal_input(
            f"Research page {i}/{len(pages)} with {key} and local Qwen?\n"
            f"{page.geturl()}\n{target}\nAllow one fetch after all approvals? [y/N] ")
        if not permissions.confirmed(reply):
            audit.record("browser", "denied", key)
            return "Research cancelled. No pages fetched."
    snapshots = []
    for i, page in enumerate(pages, 1):
        check()
        audit.record("browser", "allowed", key)
        try:
            body = browser_control.fetch(page)
            check()
            snapshots.append(browser_control.inspect_html(target.path, body, extract=True))
        except ImportError:
            raise
        except Exception:
            audit.record("browser", "failed", key)
            return f"Could not read research page {i}. Stopped without a partial comparison."
    check()
    try:
        result = browser_control.synthesize(pages, snapshots, question, structured=bool(save_as))
    except Exception:
        audit.record("browser", "failed", key)
        return "No validated comparison. Check local Ollama and the configured chat model or use /browser read."
    check()
    audit.record("browser", "success", key)
    if isinstance(result, browser_control.ResearchReport):
        print(result.text)
        reply = auth.terminal_input(
            f"Question: {question}\nSave this report, URLs and cited excerpts as {save_as} locally? [y/N] ")
        if not permissions.confirmed(reply):
            audit.record("research", "cancelled")
            return "Research not saved."
        check()
        try:
            if not research_memory.save(save_as, question, result):
                return "Name already used. Existing research preserved."
        except Exception:
            audit.record("research", "failed")
            return "Research not saved. Check privacy filters and vault availability."
        audit.record("research", "success")
        return f"Research saved. Review with /research show {save_as}."
    return result


def _browser(argument, *, save_as=None):
    research = argument.split()[:1] == ["research"]
    try:
        if research:
            key, pages, question = browser_control.parse_research(argument)
            ai = True
        else:
            key, parts = browser_control.parse(argument)
            mode, _, _, *extra = argument.split(maxsplit=3)
            ai = mode in {"summarize", "ask"}
    except ValueError:
        audit.record("browser", "invalid", "/browser")
        return browser_control.RESEARCH_USAGE if research else browser_control.USAGE

    def allowed():
        return (auth.session_active() and _interactive() and _enabled(key)
                and permissions.BROWSER is permissions.Decision.CONFIRM)

    if not allowed() or (ai and not permissions.route_allowed("local")):
        audit.record("browser", "denied", key)
        return "Browser access denied."
    try:
        target = _target(APPLICATIONS[key])
        if research:
            return _research(key, pages, question, target, allowed, save_as)
        purpose = {"inspect": "inspect offline", "read": "extract text",
                   "links": "list links", "follow": "find a link for separate approval"}.get(
            mode, "analyze filtered text with local Qwen")
        reply = auth.terminal_input(
            f"Fetch this public page once and {purpose} using {key}?\n"
            f"{parts.geturl()}\n{target}\nAllow once? [y/N] ")
        if not permissions.confirmed(reply) or not allowed() or _target(APPLICATIONS[key]) != target:
            audit.record("browser", "denied", key)
            return "Browser inspection cancelled."
        audit.record("browser", "allowed", key)
        body = browser_control.fetch(parts)
        if not allowed() or _target(APPLICATIONS[key]) != target:
            raise ValueError
        if mode in {"links", "follow"}:
            snapshot = browser_control.inspect_html(target.path, body, links=True)
            if not allowed():
                raise auth.Locked()
            result = _choose_link(parts, snapshot, extra[0] if extra else "", mode == "follow")
            if isinstance(result, browser_control.Link):
                reply = auth.terminal_input(
                    f"Read this untrusted destination once using {key}?\n"
                    f"{result.describe(parts)}\nAllow once? [y/N] ")
                if not permissions.confirmed(reply) or not allowed() or _target(APPLICATIONS[key]) != target:
                    audit.record("browser", "denied", key)
                    return "Navigation cancelled."
                audit.record("browser", "allowed", key)
                destination = browser_control.parse(f"read {key} {result.url}")[1]
                document = browser_control.fetch(destination)
                if not allowed() or _target(APPLICATIONS[key]) != target:
                    raise ValueError
                result = browser_control.inspect_html(target.path, document, read=True)
            elif mode == "follow":
                audit.record("browser", "cancelled", key)
                return result
        elif ai:
            snapshot = browser_control.inspect_html(target.path, body, extract=True)
            if not allowed() or not permissions.route_allowed("local"):
                raise auth.Locked()
            try:
                result = browser_control.analyze(snapshot, extra[0] if extra else "")
            except Exception:
                audit.record("browser", "failed", key)
                return "No validated local answer. Check Ollama and the configured chat model or try /browser read."
        else:
            result = browser_control.inspect_html(target.path, body, read=mode == "read")
        if not allowed():
            raise auth.Locked()
    except auth.Locked:
        audit.record("browser", "cancelled", key)
        raise
    except (KeyboardInterrupt, EOFError):
        audit.record("browser", "cancelled", key)
        return "Browser inspection cancelled."
    except ImportError:
        audit.record("browser", "missing", key)
        return "Install requirements-browser.txt to inspect pages."
    except Exception:
        audit.record("browser", "failed", key)
        return "Inspection failed. Check the browser and direct public HTTPS HTML address."
    audit.record("browser", "success", key)
    return result


def command(name, argument=""):
    result = _execute(name, argument)
    return result.message if isinstance(result, _Success) else result


def _execute(name, argument, *, goal_action=False):
    error = permissions.authorize_command(name, argument)
    if error:
        return error
    if name == "/vision":
        return vision.run(argument, active=lambda: auth.session_active() and _interactive())
    if name == "/team":
        return agent_team.run(argument, active=lambda: auth.session_active() and _interactive())
    if name in {"/context", "/agent"}:
        def desktop_read(action):
            if action not in {"/windows", "/apps"}:
                raise PermissionError
            result = _execute(action, "")
            if not isinstance(result, _Success):
                raise PermissionError
            return result.message

        handler = tool_agent.run if name == "/agent" else tool_agent.context_command
        return handler(argument, active=lambda: auth.session_active() and _interactive(),
                       desktop_read=desktop_read)
    if name == "/goal":
        return goal_agent.run(
            argument, apps=[key for key in APPLICATIONS if _enabled(key)], decode=_decode_proposal,
            active=lambda: auth.session_active() and _interactive(),
            scan=lambda: windows.available(_approved_paths()),
            dispatch=lambda action, target: isinstance(_execute(action, target, goal_action=True), _Success))
    if name == "/research":
        return _library(argument)
    if name == "/browser":
        return _browser(argument)
    if name == "/workflow":
        return _workflow(argument)
    if name in {"/plan", "/ai-plan"}:
        return _run_plan(argument, generated=name == "/ai-plan")
    if name in WINDOW_COMMANDS:
        return _window_command(name, argument)
    if name == "/apps":
        return _Success(catalog())
    exact, related = _matches(argument)
    if name == "/find-app":
        return catalog(exact or related) if related else "No matching apps. Use /apps."
    if name != "/open" or len(exact) != 1:
        audit.record("desktop.permission", "invalid")
        if related:
            return "Choose an exact app name. Nothing launched.\n" + catalog(exact or related)
        return "Unknown desktop action. Use /apps to see available names."
    key = exact[0]
    app = APPLICATIONS[key]
    if not _enabled(key) or not _interactive():
        audit.record("desktop.permission", "denied", key)
        return "Desktop launch denied. Check /permissions and use a private terminal."
    try:
        target = _target(app)
    except (OSError, ValueError, win32api.error):
        audit.record("desktop.permission", "missing", key)
        return f"{app.label} is unavailable."
    try:
        reply = auth.terminal_input(f"Open {app.label} now?\n{target}\nAllow once? [y/N] ")
    except auth.Locked:
        audit.record("desktop.permission", "cancelled", key)
        raise
    except (EOFError, KeyboardInterrupt):
        reply = ""
    if not permissions.confirmed(reply) or not _enabled(key):
        audit.record("desktop.permission", "denied", key)
        return "Launch cancelled."
    audit.record("desktop.permission", "allowed", key)
    try:
        if _target(app) != target:
            raise ValueError("Desktop target changed")
        if goal_action and (not auth.session_active() or not _interactive()
                            or permissions.WINDOWS.get("/windows") is not permissions.Decision.ALLOW
                            or any(w.key == key for w in windows.available(_approved_paths()))):
            audit.record("desktop.execution", "cancelled", key)
            return "Launch conditions changed."
        _launch(target.path)
    except (OSError, ValueError, win32api.error):
        audit.record("desktop.execution", "failed", key)
        return f"Could not launch {app.label}."
    audit.record("desktop.execution", "success", key)
    return _Success(f"Launch requested for {app.label}.")


def main():
    """A standalone terminal for owners who don't need the language models."""
    audit.start()
    identity = auth.authenticate()
    with auth.session(identity):
        print(catalog())
        print("Use /windows, then /switch, /minimize, /maximize or /restore with a name or ID.")
        print("Input: /type <id> <text>, /shortcut <id> find, /move <id> X Y, /click <id> X Y")
        print("Read a window: /ocr <app or ID> for text, /inspect <app or ID> for controls.")
        print("Plan: /plan maximize chrome -> /inspect chrome")
        print("Templates: /workflow list, save, show, run or delete")
        print(browser_control.USAGE)
        print(research_memory.USAGE)
        print("AI plan: /ai-plan Maximize Chrome and list its controls")
        print("Window goal: /goal Maximize Chrome and minimize Notepad")
        print(tool_agent.USAGE)
        print(agent_context.USAGE)
        print(agent_team.USAGE)
        print(vision.USAGE)
        print(vision.SCREEN_USAGE)
        print(visual_memory.USAGE)
        print("Controls: /activate <app key or window ID> <label or @control ID>")
        try:
            while True:
                line = auth.terminal_input("\nDesktop (/apps, /open <app>, /lock, exit): ").strip()
                if not line:
                    continue
                if line.lower() == "exit":
                    break
                parts = normalize_request(line).split(maxsplit=1)
                name = parts[0].lower()
                if name not in COMMANDS:
                    print("Use /apps or /windows to see supported targets.")
                    continue
                print(command(name, parts[1] if len(parts) > 1 else ""))
        except (auth.Locked, EOFError, KeyboardInterrupt):
            print("Desktop session closed.")


if __name__ == "__main__":
    main()
