"""Windows UI and window-state inspection using stdlib ctypes (with optional UIA hook)."""

from __future__ import annotations

import ctypes
import sys
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class WindowInfo:
    """Metadata for a visible top-level desktop window."""

    hwnd: int
    title: str
    pid: int = 0
    left: int = 0
    top: int = 0
    width: int = 0
    height: int = 0
    is_active: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


def _win_user32():
    if sys.platform != "win32":
        return None
    return ctypes.windll.user32


def _read_window_info(user32: Any, hwnd: int, active_hwnd: int = 0) -> WindowInfo | None:
    if not hwnd:
        return None
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return None
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    title = buf.value.strip()
    if not title:
        return None

    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

    rect = _RECT()
    left = top = width = height = 0
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        left = int(rect.left)
        top = int(rect.top)
        width = max(0, int(rect.right - rect.left))
        height = max(0, int(rect.bottom - rect.top))

    return WindowInfo(
        hwnd=int(hwnd),
        title=title,
        pid=int(pid.value),
        left=left,
        top=top,
        width=width,
        height=height,
        is_active=(int(hwnd) == int(active_hwnd)),
    )


def get_active_window_info() -> WindowInfo | None:
    """Return metadata for the current Windows foreground window (or None on non-Windows)."""
    user32 = _win_user32()
    if user32 is None:
        return None
    try:
        hwnd = int(user32.GetForegroundWindow())
        return _read_window_info(user32, hwnd, active_hwnd=hwnd)
    except Exception:
        return None


def list_open_windows(limit: int = 30) -> list[WindowInfo]:
    """Enumerate visible top-level desktop windows with non-empty titles."""
    user32 = _win_user32()
    if user32 is None:
        return []
    active_hwnd = int(user32.GetForegroundWindow())
    results: list[WindowInfo] = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if len(results) >= limit:
            return False
        if not user32.IsWindowVisible(hwnd):
            return True
        info = _read_window_info(user32, int(hwnd), active_hwnd=active_hwnd)
        if info is not None and info.width > 0 and info.height > 0:
            results.append(info)
        return True

    try:
        user32.EnumWindows(EnumWindowsProc(_callback), 0)
    except Exception:
        return results
    return results


def focus_window_by_title(title_contains: str) -> WindowInfo | None:
    """Bring the first visible window matching `title_contains` to the foreground."""
    user32 = _win_user32()
    if user32 is None:
        return None
    needle = title_contains.strip().lower()
    if not needle:
        return None
    for win in list_open_windows(limit=80):
        if needle in win.title.lower():
            try:
                SW_RESTORE = 9
                if user32.IsIconic(win.hwnd):
                    user32.ShowWindow(win.hwnd, SW_RESTORE)
                user32.SetForegroundWindow(win.hwnd)
                return win
            except Exception:
                return None
    return None
