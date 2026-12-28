"""Offline interactive Demo Mode for Jothi 2.0 (no API key required).

Demonstrates the transparent click-through overlay, smooth animated AI cursor,
ripple clicks, highlight boxes, pointer arrows, and floating annotations.
"""

from __future__ import annotations

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from jothi.screen import MonitorRect, norm_box_to_screen, norm_to_screen


class DemoRunner(QObject):
    """Plays a scripted visual walkthrough directly over the user's desktop."""

    overlay_event = pyqtSignal(dict)
    transcript_received = pyqtSignal(str, str)
    action_logged = pyqtSignal(str, str, bool)
    finished = pyqtSignal()

    def __init__(self, get_rect) -> None:
        super().__init__()
        self._get_rect = get_rect
        self._timers: list[QTimer] = []
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        _rect: MonitorRect = self._get_rect()

        steps = [
            (0, lambda: self._say("assistant", "Hi! I'm Jothi 2.0 — let's take a quick tour! Watch my cursor and live overlays on your screen.")),
            (300, lambda: self._cursor(220, 220, "Scanning screen...")),
            (
                900,
                lambda: (
                    self._highlight(180, 160, 260, 140, "Detected Window Area", "#38bdf8", 4.0),
                    self._say("assistant", "I can highlight regions on your screen in real time — even in Guide-only mode."),
                ),
            ),
            (
                2000,
                lambda: (
                    self._arrow(440, 230, 620, 420, "Next step", "#f59e0b", 3.5),
                    self._cursor(620, 420, "Clicking target"),
                ),
            ),
            (
                3100,
                lambda: (
                    self._ripple(620, 420, "#22c55e", "Demo Click"),
                    self._action("click", "(620, 420) left [demo]", True),
                ),
            ),
            (
                3900,
                lambda: (
                    self._annotation(520, 490, "Press ESC anytime to pause & take back control!", 4.0),
                    self._say("assistant", "Select an installed local Ollama model in Settings (no cloud API key required) to start working together!"),
                ),
            ),
            (
                6800,
                lambda: self.stop(),
            ),
        ]

        for delay_ms, fn in steps:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(fn)
            t.start(delay_ms)
            self._timers.append(t)

    def stop(self) -> None:
        for t in self._timers:
            t.stop()
            t.deleteLater()
        self._timers.clear()
        if self._running:
            self._running = False
            self.overlay_event.emit({"type": "clear"})
            self.finished.emit()

    def _say(self, role: str, text: str) -> None:
        self.transcript_received.emit(role, text)

    def _action(self, tool: str, summary: str, ok: bool) -> None:
        self.action_logged.emit(tool, summary, ok)

    def _cursor(self, x_n: float, y_n: float, label: str) -> None:
        x, y = norm_to_screen(x_n, y_n, self._get_rect())
        self.overlay_event.emit({"type": "cursor", "x": x, "y": y, "label": label})

    def _ripple(self, x_n: float, y_n: float, color: str, label: str) -> None:
        x, y = norm_to_screen(x_n, y_n, self._get_rect())
        self.overlay_event.emit({"type": "ripple", "x": x, "y": y, "color": color, "label": label})

    def _highlight(self, x_n: float, y_n: float, w_n: float, h_n: float, label: str, color: str, dur: float) -> None:
        x, y, w, h = norm_box_to_screen(x_n, y_n, w_n, h_n, self._get_rect())
        self.overlay_event.emit({"type": "highlight", "x": x, "y": y, "w": w, "h": h, "label": label, "color": color, "duration": dur})
        self._action("highlight_region", label, True)

    def _arrow(self, x1_n: float, y1_n: float, x2_n: float, y2_n: float, label: str, color: str, dur: float) -> None:
        rect = self._get_rect()
        x1, y1 = norm_to_screen(x1_n, y1_n, rect)
        x2, y2 = norm_to_screen(x2_n, y2_n, rect)
        self.overlay_event.emit({"type": "arrow", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "label": label, "color": color, "duration": dur})
        self._action("draw_pointer_arrow", label, True)

    def _annotation(self, x_n: float, y_n: float, text: str, dur: float) -> None:
        x, y = norm_to_screen(x_n, y_n, self._get_rect())
        self.overlay_event.emit({"type": "annotation", "x": x, "y": y, "text": text, "duration": dur})
        self._action("show_annotation", text[:28], True)
