"""Read and control visible, independent Windows application windows."""
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from hashlib import blake2s
from pathlib import Path
import secrets
import time

import psutil
import win32con
import win32gui
import win32process

from privacy import sensitive

_ID_KEY = secrets.token_bytes(16)
_SHOW = ctypes.WinDLL("user32").ShowWindowAsync
_SHOW.argtypes = (wintypes.HWND, ctypes.c_int)
_SHOW.restype = wintypes.BOOL
_ATTRIBUTE = ctypes.WinDLL("dwmapi").DwmGetWindowAttribute
_ATTRIBUTE.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
_ATTRIBUTE.restype = ctypes.c_long
DWMWA_CLOAKED = 14
STATES = {"/minimize": ("minimized", win32con.SW_MINIMIZE),
          "/maximize": ("maximized", win32con.SW_MAXIMIZE),
          "/restore": ("normal", win32con.SW_RESTORE)}


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    started: float
    thread: int
    kind: str
    key: str
    title: str

    @property
    def code(self):
        # Independent of enumeration order. A new title requires a new selection.
        return "#" + blake2s(repr(self).encode("utf-8", "surrogatepass"),
                             key=_ID_KEY, digest_size=4).hexdigest()

    def describe(self):
        caption = "[private title]" if sensitive(self.title) else ascii(self.title[:96])
        return f"{self.code}  {self.key}  {state(self.hwnd)}  {caption}"


def state(hwnd):
    if win32gui.IsIconic(hwnd):
        return "minimized"
    if win32gui.GetWindowPlacement(hwnd)[1] == win32con.SW_SHOWMAXIMIZED:
        return "maximized"
    return "normal"


def inspect(hwnd, approved):
    try:
        if (not win32gui.IsWindowVisible(hwnd) or not win32gui.IsWindowEnabled(hwnd)
                or win32gui.GetWindow(hwnd, win32con.GW_OWNER)
                or win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE) &
                (win32con.WS_EX_TOOLWINDOW | win32con.WS_EX_NOACTIVATE)):
            return None
        cloaked = wintypes.DWORD()
        if _ATTRIBUTE(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) or cloaked.value:
            return None
        thread, pid = win32process.GetWindowThreadProcessId(hwnd)
        process = psutil.Process(pid)
        key = approved.get(Path(process.exe()))
        if not key:
            return None
        title = win32gui.GetWindowText(hwnd)
        if not title.strip():
            return None
        return Window(hwnd, pid, process.create_time(), thread, win32gui.GetClassName(hwnd), key, title)
    except (win32gui.error, psutil.Error, OSError, ValueError):
        return None


def available(approved):
    handles = []
    win32gui.EnumWindows(lambda hwnd, _: handles.append(hwnd) or True, None)
    return [w for hwnd in handles if (w := inspect(hwnd, approved)) is not None]


def _wait(condition):
    for _ in range(25):
        if condition():
            return True
        time.sleep(0.04)
    return False


def apply(action, window, approved):
    """Verify identity before each change and report only observed outcomes."""
    hwnd = window.hwnd
    if inspect(hwnd, approved) != window:
        return False
    if action == "/switch":
        if win32gui.IsIconic(hwnd):
            if not _SHOW(hwnd, win32con.SW_RESTORE) or not _wait(lambda: not win32gui.IsIconic(hwnd)):
                return False
            if inspect(hwnd, approved) != window:
                return False
        if win32gui.GetForegroundWindow() != hwnd:
            win32gui.SetForegroundWindow(hwnd)
        return _wait(lambda: win32gui.GetForegroundWindow() == hwnd)
    wanted, flag = STATES[action]
    if state(hwnd) == wanted:
        return True
    if not _SHOW(hwnd, flag):
        return False
    # A minimized window can remember a maximized placement.
    if action == "/restore" and _wait(lambda: not win32gui.IsIconic(hwnd)):
        if state(hwnd) == "maximized" and inspect(hwnd, approved) == window:
            _SHOW(hwnd, flag)
    return _wait(lambda: state(hwnd) == wanted)
