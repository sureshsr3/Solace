"""One confirmed keyboard or pointer action against a selected desktop window."""
import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
import re
from types import MappingProxyType

import win32api
import win32con as wc
import win32gui as gui

from privacy import sensitive
import window_control as windows

COMMANDS = frozenset({"/type", "/shortcut", "/move", "/click"})
SHORTCUTS = MappingProxyType({
    "next-tab": (wc.VK_CONTROL, wc.VK_TAB),
    "previous-tab": (wc.VK_CONTROL, wc.VK_SHIFT, wc.VK_TAB),
    "find": (wc.VK_CONTROL, ord("F")),
    "select-all": (wc.VK_CONTROL, ord("A")),
    "page-up": (wc.VK_PRIOR,),
    "page-down": (wc.VK_NEXT,),
    "home": (wc.VK_HOME,),
    "end": (wc.VK_END,),
})


@dataclass(frozen=True)
class Action:
    command: str
    value: str
    point: tuple[int, int] | None = None

    def preview(self):
        if self.command == "/type":
            return f"Type {ascii(self.value)} into the focused field (no Enter)"
        if self.command == "/shortcut":
            return f"Send the {self.value} shortcut"
        verb = "Move pointer to" if self.command == "/move" else "Left-click"
        return f"{verb} client position {self.point}"


def parse(command, argument):
    target, space, value = argument.partition(" ")
    value = value.strip(" ")
    if not space or not value or not argument.isprintable():
        raise ValueError("Specify a window ID or app key followed by the input.")
    if command == "/type":
        if len(value) > 256 or sensitive(value):
            raise ValueError("Use at most 256 printable characters without sensitive details.")
    elif command == "/shortcut":
        value = value.lower()
        if value not in SHORTCUTS:
            raise ValueError("Choose a shortcut: " + ", ".join(SHORTCUTS))
    elif command in {"/move", "/click"}:
        if not re.fullmatch(r"[0-9]{1,5} +[0-9]{1,5}", value):
            raise ValueError("Specify X Y in client pixels, for example 120 80.")
        x, y = map(int, value.split())
        return target.lower(), Action(command, value, (x, y))
    else:
        raise ValueError("Unknown input command.")
    return target.lower(), Action(command, value)


class _Keyboard(ct.Structure):
    _fields_ = [("vk", wt.WORD), ("scan", wt.WORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("extra", ct.c_size_t)]


class _Mouse(ct.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG), ("data", wt.DWORD),
                ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ct.c_size_t)]


class _Data(ct.Union):
    _fields_ = [("keyboard", _Keyboard), ("mouse", _Mouse)]


class _Input(ct.Structure):
    _fields_ = [("kind", wt.DWORD), ("data", _Data)]


class _ThreadInfo(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("flags", wt.DWORD),
                ("active", wt.HWND), ("focus", wt.HWND), ("capture", wt.HWND),
                ("menu", wt.HWND), ("moving", wt.HWND), ("caret", wt.HWND),
                ("rect", wt.RECT)]


_user = ct.WinDLL("user32")
_send = _user.SendInput
_send.argtypes = (wt.UINT, ct.POINTER(_Input), ct.c_int)
_send.restype = wt.UINT
_info = _user.GetGUIThreadInfo
_info.argtypes = (wt.DWORD, ct.POINTER(_ThreadInfo))
_info.restype = wt.BOOL


def _key(vk=0, scan=0, flags=0):
    return _Input(1, _Data(keyboard=_Keyboard(vk, scan, flags)))


def _events(action):
    if action.command == "/click":
        return [_Input(0, _Data(mouse=_Mouse(flags=flag)))
                for flag in (wc.MOUSEEVENTF_LEFTDOWN, wc.MOUSEEVENTF_LEFTUP)]
    if action.command == "/type":
        # Windows Unicode input expects one down/up pair per UTF-16 code unit.
        units = memoryview(action.value.encode("utf-16-le")).cast("H")
        return [_key(scan=unit, flags=0x0004 | up)
                for unit in units for up in (0, wc.KEYEVENTF_KEYUP)]
    keys = SHORTCUTS[action.value]
    extended = wc.KEYEVENTF_EXTENDEDKEY if len(keys) == 1 else 0
    return ([_key(vk=k, flags=extended) for k in keys] +
            [_key(vk=k, flags=extended | wc.KEYEVENTF_KEYUP) for k in reversed(keys)])


def _idle():
    # Never combine the requested input with held modifiers, buttons or Escape.
    return not any(win32api.GetAsyncKeyState(key) & 0x8000 for key in (
        wc.VK_SHIFT, wc.VK_CONTROL, wc.VK_MENU, wc.VK_LWIN, wc.VK_RWIN,
        wc.VK_LBUTTON, wc.VK_RBUTTON, wc.VK_MBUTTON, wc.VK_ESCAPE))


def _ready(window, approved, keyboard):
    hwnd = window.hwnd
    if windows.inspect(hwnd, approved) != window or gui.IsIconic(hwnd):
        return False
    info = _ThreadInfo(size=ct.sizeof(_ThreadInfo))
    if not _info(window.thread, ct.byref(info)) or info.active != hwnd:
        return False
    if info.capture or info.menu or info.moving:
        return False
    if keyboard:
        focus = info.focus
        if not focus or (focus != hwnd and not gui.IsChild(hwnd, focus)):
            return False
        if ("edit" in gui.GetClassName(focus).lower()
                and gui.GetWindowLong(focus, wc.GWL_STYLE) & wc.ES_PASSWORD):
            return False
    return _idle() and gui.GetForegroundWindow() == hwnd


def position(window, action):
    if action.point is None:
        return None
    x, y = action.point
    left, top, right, bottom = gui.GetClientRect(window.hwnd)
    if gui.IsIconic(window.hwnd) or not (left <= x < right and top <= y < bottom):
        raise ValueError("Restore the window and choose a point inside its client area.")
    return gui.ClientToScreen(window.hwnd, action.point)


def _hit(hwnd, point):
    hit = gui.WindowFromPoint(point)
    return bool(hit and (hit == hwnd or gui.IsChild(hwnd, hit)))


def perform(window, approved, action, point):
    if not _idle() or not windows.apply("/switch", window, approved):
        return False
    if point is not None:
        if (not _ready(window, approved, False) or position(window, action) != point
                or not _hit(window.hwnd, point)):
            return False
        win32api.SetCursorPos(point)
        if action.command == "/move":
            return win32api.GetCursorPos() == point
    events = _events(action)
    batch = (_Input * len(events))(*events)
    if not _ready(window, approved, point is None):
        return False
    if point is not None and (position(window, action) != point or not _hit(window.hwnd, point)
                              or win32api.GetCursorPos() != point):
        return False
    return _send(len(batch), batch, ct.sizeof(_Input)) == len(batch)
