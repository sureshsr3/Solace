"""One-window OCR, accessibility inspection and explicit control activation."""
from collections import Counter
import json
from pathlib import Path
import re
import subprocess

import win32api
import win32gui

import auth
from evidence import suspicious
from privacy import sensitive
import window_control as windows

PROMPTS = {
    "/ocr": "Read text from this window's client area using local OCR?",
    "/inspect": "List visible controls and labels in this window?",
}


def _worker(action, window, identifier=None):
    if identifier is not None and not re.fullmatch(r"[0-9a-f]{64}", identifier):
        raise ValueError("Invalid control identity")
    shell = Path(win32api.GetSystemDirectory()) / "WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(shell), "-NoProfile", "-NonInteractive", "-File",
         str(Path(__file__).with_name("screen_reader.ps1")), action[1:],
         str(window.hwnd), str(window.pid), str(window.thread)],
        input=(identifier or "").encode("ascii"), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if action == "/screen":
        return result.stdout
    return json.loads(result.stdout.decode("utf-8-sig"))


def _label(text):
    # Untrusted window content is never parsed as a command or sent to a model.
    compact = re.sub(r"\s*([@.])\s*", r"\1", text)
    if sensitive(text) or sensitive(compact) or suspicious(text):
        return "[withheld]"
    return repr(text[:240] + ("..." if len(text) > 240 else ""))


def _code(row):
    if (row.get("operation") not in {"press", "invoke", "select", "toggle"}
            or not re.fullmatch(r"[0-9a-f]{64}", row.get("id", ""))
            or row["kind"] not in {"Button", "Hyperlink", "TabItem", "CheckBox", "MenuItem"}
            or not row["text"].strip() or len(row["text"]) > 160
            or not row["text"].isprintable() or _label(row["text"]) == "[withheld]"):
        return ""
    return "@" + row["id"][:10]


def describe(row):
    code = _code(row)
    state = row.get("state", "")
    suffix = f" [{state}]" if state in {"On", "Off", "Indeterminate"} else ""
    return f"{code} ({row['x']}, {row['y']}) {row['kind']} {_label(row['text'])}{suffix}".strip()


def report(action, data):
    width, height, rows = data["width"], data["height"], data["rows"]
    if not (0 < width <= 10000 and 0 < height <= 10000 and len(rows) <= 100):
        raise ValueError("Invalid report")
    lines = []
    kinds = Counter()
    for row in rows:
        kind, x, y = row["kind"], row["x"], row["y"]
        if not re.fullmatch(r"[A-Za-z]{1,40}( disabled)?", kind):
            raise ValueError("Invalid control type")
        if not (0 <= x < width and 0 <= y < height):
            continue
        kinds[kind] += 1
        lines.append("  " + describe(row))
    if not lines:
        if action == "/ocr":
            return "No readable text found. The app may not support window capture."
        return "No supported controls reported by Windows accessibility."
    summary = ", ".join(f"{kind}: {count}" for kind, count in kinds.items())
    coords = "first word" if action == "/ocr" else "control center"
    header = f"Client area {width} x {height} | {summary} | Approximate {coords} (X, Y)"
    if len(rows) == 100 or data.get("limited"):
        lines.append("Result limit reached. Additional content may be present.")
    return "\n".join([header, *lines])


def _valid(window, approved):
    return (auth.session_active() and windows.inspect(window.hwnd, approved) == window
            and not win32gui.IsIconic(window.hwnd))


def _snapshot(action, window, approved):
    if action != "/screen" and action not in PROMPTS:
        return None
    try:
        if not _valid(window, approved):
            return None
        size = win32gui.GetClientRect(window.hwnd)
        result = _worker(action, window)
        if not _valid(window, approved) or win32gui.GetClientRect(window.hwnd) != size:
            return None
        return result
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError, win32api.error):
        return None


def capture(window, approved):
    return _snapshot("/screen", window, approved)


def control_context(window, approved):
    data = _snapshot("/inspect", window, approved)
    if data is None:
        return None
    labels = []
    for row in data["rows"]:
        text = row["text"].strip()
        if not text or not text.isprintable() or _label(text) == "[withheld]":
            continue
        labels.append(f"{row['kind']}: {text[:80]}")
        if len(labels) >= 10:
            break
    return labels


def read(action, window, approved):
    data = _snapshot(action, window, approved)
    if data is not None:
        try:
            return report(action, data)
        except (ValueError, KeyError, TypeError):
            return None


def choose(window, approved, query, button_only=False):
    """Return one supported control or a message. Never guess between labels."""
    data = _snapshot("/inspect", window, approved)
    if not data:
        return None, "Inspection failed. Refresh /windows."
    by_code = query.startswith("@")
    rows = [r for r in data["rows"] if not button_only or r["kind"].split()[0] == "Button"]
    matches = [r for r in rows if (_code(r) if by_code else r["text"].strip().casefold()) == query.casefold()]
    usable = [r for r in matches if _code(r)]
    if not usable:
        return None, "No enabled, supported match. Check /inspect for current control IDs."
    if len(matches) > 1 or (not by_code and data.get("limited")):
        return None, "Use a specific control ID. Nothing activated.\n" + "\n".join(map(describe, usable))
    return usable[0], None


def activate(window, approved, row):
    try:
        if not _code(row) or not _valid(window, approved):
            return False
        return _worker("/activate", window, row["id"]) == {"activated": True}
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError, win32api.error):
        return False
