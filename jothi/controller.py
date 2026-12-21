"""Safe Windows desktop input controller with human-in-the-loop takeover detection."""

from __future__ import annotations

import math
import subprocess
import time
from typing import Callable

import pyautogui
import pyperclip

from jothi.screen import MonitorRect, norm_box_to_screen, norm_to_screen

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.02

# Map common app names to safe launch commands on Windows
COMMON_APPS: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "files": "explorer.exe",
    "cmd": "cmd.exe",
    "terminal": "wt.exe",
    "powershell": "powershell.exe",
    "settings": "ms-settings:",
    "chrome": "chrome",
    "edge": "msedge",
    "browser": "msedge",
}

KEY_ALIASES: dict[str, str] = {
    "return": "enter",
    "control": "ctrl",
    "cmd": "win",
    "command": "win",
    "super": "win",
    "windows": "win",
    "option": "alt",
    "escape": "esc",
    "del": "delete",
    "bksp": "backspace",
    "spacebar": "space",
    "pgup": "pageup",
    "pgdn": "pagedown",
}


def normalize_key_name(key: str) -> str:
    k = key.strip().lower()
    return KEY_ALIASES.get(k, k)


class DesktopController:
    """Executes real mouse/keyboard actions while respecting pause & user takeover."""

    def __init__(
        self,
        get_rect: Callable[[], MonitorRect],
        on_overlay_event: Callable[[dict], None] | None = None,
        allow_control: bool = True,
        takeover_sensitivity_px: int = 38,
        action_delay_ms: int = 60,
    ) -> None:
        self._get_rect = get_rect
        self._on_overlay_event = on_overlay_event
        self.allow_control = allow_control
        self.takeover_sensitivity_px = takeover_sensitivity_px
        self.action_delay_ms = action_delay_ms
        self.paused = False
        self._last_agent_pos: tuple[int, int] | None = None
        self._last_agent_ts: float = 0.0
        self.last_click_norm: tuple[float, float] | None = None

    def _emit_overlay(self, event: dict) -> None:
        if self._on_overlay_event:
            self._on_overlay_event(event)

    def _check_ready(self) -> str | None:
        if self.paused:
            return "Paused by user. Wait until resumed."
        if not self.allow_control:
            return "Control mode is disabled (Guide-only mode). Use visual overlay tools instead."
        return None

    def check_user_takeover(self) -> bool:
        """Return True if the user appears to have grabbed the mouse."""
        if self._last_agent_pos is None:
            return False
        if time.monotonic() - self._last_agent_ts > 2.0:
            return False
        try:
            cx, cy = pyautogui.position()
        except Exception:
            return False
        dist = math.hypot(cx - self._last_agent_pos[0], cy - self._last_agent_pos[1])
        return dist > self.takeover_sensitivity_px

    def _move_cursor_smooth(self, x: int, y: int, label: str = "") -> tuple[int, int]:
        self._emit_overlay({"type": "cursor", "x": x, "y": y, "label": label})
        pyautogui.moveTo(x, y, duration=0.14)
        # Verify cursor actually landed at target (guards against Windows acceleration/rounding)
        try:
            ax, ay = pyautogui.position()
            if abs(ax - x) > 1 or abs(ay - y) > 1:
                pyautogui.moveTo(x, y, duration=0.0)
                ax, ay = pyautogui.position()
        except Exception:
            ax, ay = x, y
        self._last_agent_pos = (ax, ay)
        self._last_agent_ts = time.monotonic()
        return ax, ay

    def move_mouse(self, x_norm: float, y_norm: float, label: str = "") -> dict:
        if err := self._check_ready():
            return {"ok": False, "error": err}
        x, y = norm_to_screen(x_norm, y_norm, self._get_rect())
        ax, ay = self._move_cursor_smooth(x, y, label=label)
        return {
            "ok": True,
            "x": ax,
            "y": ay,
            "x_norm": round(max(0.0, min(1000.0, float(x_norm))), 1),
            "y_norm": round(max(0.0, min(1000.0, float(y_norm))), 1),
        }

    def click(
        self,
        x_norm: float,
        y_norm: float,
        button: str = "left",
        clicks: int = 1,
        label: str = "",
    ) -> dict:
        if err := self._check_ready():
            return {"ok": False, "error": err}
        btn = button.lower() if button.lower() in ("left", "right", "middle") else "left"
        clicks = max(1, min(3, int(clicks)))
        x_n = max(0.0, min(1000.0, float(x_norm)))
        y_n = max(0.0, min(1000.0, float(y_norm)))
        x, y = norm_to_screen(x_n, y_n, self._get_rect())
        ax, ay = self._move_cursor_smooth(x, y, label=label)
        # Brief hover settle so menus, tooltips, and Electron/web buttons register cursor entry
        time.sleep(0.05)
        color = "#38bdf8" if btn == "left" else "#a78bfa"
        self._emit_overlay({"type": "ripple", "x": ax, "y": ay, "color": color, "label": label})
        for i in range(clicks):
            pyautogui.mouseDown(x=ax, y=ay, button=btn)
            time.sleep(0.025)
            pyautogui.mouseUp(x=ax, y=ay, button=btn)
            if i + 1 < clicks:
                time.sleep(0.06)
        self.last_click_norm = (x_n, y_n)
        self._last_agent_pos = (ax, ay)
        self._last_agent_ts = time.monotonic()
        time.sleep(self.action_delay_ms / 1000.0)
        return {
            "ok": True,
            "action": "click",
            "button": btn,
            "clicks": clicks,
            "x": ax,
            "y": ay,
            "x_norm": round(x_n, 1),
            "y_norm": round(y_n, 1),
            "cursor_offset_px": round(math.hypot(ax - x, ay - y), 1),
        }

    def drag(
        self,
        from_x: float,
        from_y: float,
        to_x: float,
        to_y: float,
        duration_sec: float = 0.35,
    ) -> dict:
        if err := self._check_ready():
            return {"ok": False, "error": err}
        rect = self._get_rect()
        x1, y1 = norm_to_screen(from_x, from_y, rect)
        x2, y2 = norm_to_screen(to_x, to_y, rect)
        self._emit_overlay({"type": "arrow", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "label": "Drag"})
        self._move_cursor_smooth(x1, y1, label="Drag start")
        pyautogui.dragTo(x2, y2, duration=max(0.15, min(2.0, float(duration_sec))), button="left")
        self._emit_overlay({"type": "cursor", "x": x2, "y": y2, "label": ""})
        self._last_agent_pos = (x2, y2)
        self._last_agent_ts = time.monotonic()
        return {"ok": True, "action": "drag", "from": [x1, y1], "to": [x2, y2]}

    def scroll(
        self,
        x_norm: float = 500,
        y_norm: float = 500,
        amount: int = -400,
    ) -> dict:
        if err := self._check_ready():
            return {"ok": False, "error": err}
        x, y = norm_to_screen(x_norm, y_norm, self._get_rect())
        self._move_cursor_smooth(x, y, label="Scroll")
        # pyautogui scroll positive = up, negative = down
        clicks = int(max(-1500, min(1500, int(amount))))
        pyautogui.scroll(clicks, x=x, y=y)
        self._last_agent_pos = (x, y)
        self._last_agent_ts = time.monotonic()
        return {"ok": True, "action": "scroll", "amount": clicks, "x": x, "y": y}

    def type_text(self, text: str, press_enter: bool = False) -> dict:
        if err := self._check_ready():
            return {"ok": False, "error": err}
        if not text:
            return {"ok": False, "error": "Empty text"}
        # Use clipboard paste for reliable Unicode typing, preserving prior clipboard
        old_clip = ""
        try:
            old_clip = pyperclip.paste()
        except Exception:
            pass
        try:
            pyperclip.copy(text)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.05)
        except Exception:
            pyautogui.write(text, interval=0.015)
        finally:
            if old_clip:
                try:
                    time.sleep(0.05)
                    pyperclip.copy(old_clip)
                except Exception:
                    pass
        if press_enter:
            pyautogui.press("enter")
        self._emit_overlay({"type": "toast", "text": f"Typed: {text[:40]}"})
        return {"ok": True, "action": "type_text", "length": len(text), "press_enter": press_enter}

    def press_key(self, key: str) -> dict:
        if err := self._check_ready():
            return {"ok": False, "error": err}
        norm = normalize_key_name(key)
        pyautogui.press(norm)
        self._emit_overlay({"type": "toast", "text": f"Key: {norm.upper()}"})
        return {"ok": True, "action": "press_key", "key": norm}

    def hotkey(self, keys: list[str]) -> dict:
        if err := self._check_ready():
            return {"ok": False, "error": err}
        norm_keys = [normalize_key_name(k) for k in keys if k.strip()]
        if not norm_keys:
            return {"ok": False, "error": "No keys provided"}
        pyautogui.hotkey(*norm_keys)
        self._emit_overlay({"type": "toast", "text": "Hotkey: " + "+".join(k.upper() for k in norm_keys)})
        return {"ok": True, "action": "hotkey", "keys": norm_keys}

    def open_app(self, app_name: str) -> dict:
        if err := self._check_ready():
            return {"ok": False, "error": err}
        key = app_name.strip().lower()
        target = COMMON_APPS.get(key)
        if not target:
            return {
                "ok": False,
                "error": f"App '{app_name}' not in quick-launch list. Use Windows search (hotkey win) instead.",
            }
        try:
            if target.startswith("ms-"):
                subprocess.Popen(["cmd", "/c", "start", "", target], shell=False)
            else:
                subprocess.Popen([target], shell=False)
            self._emit_overlay({"type": "toast", "text": f"Opening {app_name}..."})
            return {"ok": True, "action": "open_app", "app": app_name}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def highlight_region(
        self,
        x_norm: float,
        y_norm: float,
        w_norm: float,
        h_norm: float,
        label: str = "",
        color: str = "#38bdf8",
        duration_sec: float = 4.0,
    ) -> dict:
        x, y, w, h = norm_box_to_screen(x_norm, y_norm, w_norm, h_norm, self._get_rect())
        self._emit_overlay(
            {
                "type": "highlight",
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "label": label,
                "color": color,
                "duration": max(1.0, min(15.0, float(duration_sec))),
            }
        )
        return {"ok": True, "action": "highlight_region", "rect": [x, y, w, h], "label": label}

    def draw_pointer_arrow(
        self,
        from_x: float,
        from_y: float,
        to_x: float,
        to_y: float,
        label: str = "",
        color: str = "#f59e0b",
        duration_sec: float = 4.0,
    ) -> dict:
        rect = self._get_rect()
        x1, y1 = norm_to_screen(from_x, from_y, rect)
        x2, y2 = norm_to_screen(to_x, to_y, rect)
        self._emit_overlay(
            {
                "type": "arrow",
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "label": label,
                "color": color,
                "duration": max(1.0, min(15.0, float(duration_sec))),
            }
        )
        return {"ok": True, "action": "draw_pointer_arrow", "from": [x1, y1], "to": [x2, y2]}

    def show_annotation(
        self,
        x_norm: float,
        y_norm: float,
        text: str,
        duration_sec: float = 5.0,
    ) -> dict:
        x, y = norm_to_screen(x_norm, y_norm, self._get_rect())
        self._emit_overlay(
            {
                "type": "annotation",
                "x": x,
                "y": y,
                "text": text,
                "duration": max(1.5, min(20.0, float(duration_sec))),
            }
        )
        return {"ok": True, "action": "show_annotation", "text": text}

    def clear_overlays(self) -> dict:
        self._emit_overlay({"type": "clear"})
        return {"ok": True, "action": "clear_overlays"}
