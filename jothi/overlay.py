"""Transparent click-through Windows overlay for Tara visual guidance.

Renders:
- Smoothly interpolated AI cursor with label pill
- Animated click ripple rings
- Glowing highlight boxes with captions
- Animated pointer arrows
- Floating annotation callouts & transient action toasts
- Subtle edge glow while Live session is active
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PyQt6.QtWidgets import QWidget

try:
    import win32con
    import win32gui

    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False


@dataclass
class Ripple:
    x: float
    y: float
    color: str
    created: float = field(default_factory=time.monotonic)
    duration: float = 0.65


@dataclass
class HighlightBox:
    x: float
    y: float
    w: float
    h: float
    label: str
    color: str
    created: float = field(default_factory=time.monotonic)
    duration: float = 4.0


@dataclass
class ArrowItem:
    x1: float
    y1: float
    x2: float
    y2: float
    label: str
    color: str
    created: float = field(default_factory=time.monotonic)
    duration: float = 4.0


@dataclass
class AnnotationItem:
    x: float
    y: float
    text: str
    created: float = field(default_factory=time.monotonic)
    duration: float = 5.0


@dataclass
class ToastItem:
    text: str
    created: float = field(default_factory=time.monotonic)
    duration: float = 2.0


class JothiOverlay(QWidget):
    """Full-screen transparent click-through overlay canvas."""

    def __init__(self, monitor_left: int = 0, monitor_top: int = 0, width: int = 1920, height: int = 1080) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setGeometry(monitor_left, monitor_top, width, height)

        self._origin_x = monitor_left
        self._origin_y = monitor_top

        self.live_active = False
        self.paused = False
        self.overlay_enabled = True

        # Smooth AI cursor state
        self._cursor_x = width / 2.0
        self._cursor_y = height / 2.0
        self._target_x = width / 2.0
        self._target_y = height / 2.0
        self._cursor_label = ""
        self._cursor_visible_until = 0.0

        self._ripples: list[Ripple] = []
        self._highlights: list[HighlightBox] = []
        self._arrows: list[ArrowItem] = []
        self._annotations: list[AnnotationItem] = []
        self._toasts: list[ToastItem] = []

        self._font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        self._small_font = QFont("Segoe UI", 9, QFont.Weight.Medium)

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # ~60 FPS
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_win32_click_through()

    def _apply_win32_click_through(self) -> None:
        if not HAS_WIN32:
            return
        try:
            hwnd = int(self.winId())
            ex_style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
            ex_style |= (
                win32con.WS_EX_LAYERED
                | win32con.WS_EX_TRANSPARENT
                | win32con.WS_EX_TOPMOST
                | win32con.WS_EX_NOACTIVATE
                | win32con.WS_EX_TOOLWINDOW
            )
            win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, ex_style)
        except Exception:
            pass

    def set_monitor_geometry(self, left: int, top: int, width: int, height: int) -> None:
        self._origin_x = left
        self._origin_y = top
        self.setGeometry(left, top, width, height)

    def handle_event(self, event: dict[str, Any]) -> None:
        """Process an overlay event dict (physical desktop coordinates -> logical Qt pixels)."""
        etype = event.get("type", "")
        now = time.monotonic()
        dpr = max(1.0, float(self.devicePixelRatioF()))

        def to_local(px: float, py: float) -> tuple[float, float]:
            return (float(px) / dpr) - self._origin_x, (float(py) / dpr) - self._origin_y

        if etype == "clear":
            self._ripples.clear()
            self._highlights.clear()
            self._arrows.clear()
            self._annotations.clear()
            self._toasts.clear()
            self._cursor_visible_until = 0.0
            self.update()
            return

        if etype == "cursor":
            self._target_x, self._target_y = to_local(event["x"], event["y"])
            self._cursor_label = str(event.get("label", ""))
            self._cursor_visible_until = now + 4.0
        elif etype == "ripple":
            lx, ly = to_local(event["x"], event["y"])
            self._target_x, self._target_y = lx, ly
            self._cursor_label = str(event.get("label", ""))
            self._cursor_visible_until = now + 4.0
            self._ripples.append(Ripple(x=lx, y=ly, color=str(event.get("color", "#38bdf8"))))
        elif etype == "highlight":
            lx, ly = to_local(event["x"], event["y"])
            self._highlights.append(
                HighlightBox(
                    x=lx,
                    y=ly,
                    w=float(event["w"]) / dpr,
                    h=float(event["h"]) / dpr,
                    label=str(event.get("label", "")),
                    color=str(event.get("color", "#38bdf8")),
                    duration=float(event.get("duration", 4.0)),
                )
            )
        elif etype == "arrow":
            x1, y1 = to_local(event["x1"], event["y1"])
            x2, y2 = to_local(event["x2"], event["y2"])
            self._arrows.append(
                ArrowItem(
                    x1=x1,
                    y1=y1,
                    x2=x2,
                    y2=y2,
                    label=str(event.get("label", "")),
                    color=str(event.get("color", "#f59e0b")),
                    duration=float(event.get("duration", 4.0)),
                )
            )
        elif etype == "annotation":
            lx, ly = to_local(event["x"], event["y"])
            self._annotations.append(
                AnnotationItem(
                    x=lx,
                    y=ly,
                    text=str(event.get("text", "")),
                    duration=float(event.get("duration", 5.0)),
                )
            )
        elif etype == "toast":
            self._toasts.append(ToastItem(text=str(event.get("text", ""))))
            if len(self._toasts) > 3:
                self._toasts.pop(0)
        self.update()

    def _tick(self) -> None:
        now = time.monotonic()
        dirty = False

        # Smooth exponential cursor interpolation
        dx = self._target_x - self._cursor_x
        dy = self._target_y - self._cursor_y
        if abs(dx) > 0.3 or abs(dy) > 0.3:
            self._cursor_x += dx * 0.28
            self._cursor_y += dy * 0.28
            dirty = True

        for lst in (self._ripples, self._highlights, self._arrows, self._annotations, self._toasts):
            before = len(lst)
            lst[:] = [item for item in lst if (now - item.created) < item.duration]
            if before > 0 or len(lst) != before:
                dirty = True

        if self.live_active or now < self._cursor_visible_until:
            dirty = True

        if dirty:
            self.update()

    def paintEvent(self, event) -> None:
        if not self.overlay_enabled:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        now = time.monotonic()

        # Subtle glowing screen border when Live session is active
        if self.live_active:
            pulse = 0.55 + 0.45 * math.sin(now * 2.8)
            base_color = QColor("#f59e0b") if self.paused else QColor("#38bdf8")
            base_color.setAlpha(int(45 + 45 * pulse))
            pen = QPen(base_color, 4)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.rect().adjusted(2, 2, -2, -2))

        # Highlight boxes
        for box in self._highlights:
            t = (now - box.created) / box.duration
            alpha = 1.0 if t < 0.78 else max(0.0, (1.0 - t) / 0.22)
            col = QColor(box.color)
            fill = QColor(col)
            fill.setAlphaF(0.10 * alpha)
            stroke = QColor(col)
            stroke.setAlphaF(0.92 * alpha)

            rect = QRectF(box.x, box.y, box.w, box.h)
            painter.setBrush(fill)
            painter.setPen(QPen(stroke, 2.5))
            painter.drawRoundedRect(rect, 10, 10)

            if box.label:
                self._draw_pill(painter, box.x, max(6.0, box.y - 30.0), box.label, col, alpha)

        # Pointer arrows
        for arr in self._arrows:
            t = (now - arr.created) / arr.duration
            alpha = 1.0 if t < 0.78 else max(0.0, (1.0 - t) / 0.22)
            col = QColor(arr.color)
            col.setAlphaF(0.95 * alpha)
            pen = QPen(col, 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawLine(QPointF(arr.x1, arr.y1), QPointF(arr.x2, arr.y2))

            # Arrowhead
            angle = math.atan2(arr.y2 - arr.y1, arr.x2 - arr.x1)
            head_len = 15.0
            p1 = QPointF(
                arr.x2 - head_len * math.cos(angle - math.pi / 6),
                arr.y2 - head_len * math.sin(angle - math.pi / 6),
            )
            p2 = QPointF(
                arr.x2 - head_len * math.cos(angle + math.pi / 6),
                arr.y2 - head_len * math.sin(angle + math.pi / 6),
            )
            painter.setBrush(col)
            painter.drawPolygon(QPolygonF([QPointF(arr.x2, arr.y2), p1, p2]))

            if arr.label:
                mx = (arr.x1 + arr.x2) / 2.0
                my = (arr.y1 + arr.y2) / 2.0 - 26.0
                self._draw_pill(painter, mx, my, arr.label, QColor(arr.color), alpha)

        # Floating annotations
        for ann in self._annotations:
            t = (now - ann.created) / ann.duration
            alpha = 1.0 if t < 0.80 else max(0.0, (1.0 - t) / 0.20)
            self._draw_pill(painter, ann.x, ann.y, ann.text, QColor("#0ea5e9"), alpha, dark=True)

        # Click ripples
        for rip in self._ripples:
            t = (now - rip.created) / rip.duration
            radius = 8.0 + 44.0 * (1.0 - (1.0 - t) ** 2)
            col = QColor(rip.color)
            col.setAlphaF(max(0.0, (1.0 - t) * 0.9))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(col, 3.0))
            painter.drawEllipse(QPointF(rip.x, rip.y), radius, radius)

            inner = QColor(rip.color)
            inner.setAlphaF(max(0.0, (1.0 - t) * 0.35))
            painter.setBrush(inner)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(rip.x, rip.y), radius * 0.35, radius * 0.35)

        # AI cursor
        if now < self._cursor_visible_until:
            fade = min(1.0, (self._cursor_visible_until - now) / 0.6)
            self._draw_ai_cursor(painter, self._cursor_x, self._cursor_y, self._cursor_label, fade)

        # Transient action toasts (top-center)
        if self._toasts:
            y = 26.0
            for toast in self._toasts:
                t = (now - toast.created) / toast.duration
                alpha = 1.0 if t < 0.7 else max(0.0, (1.0 - t) / 0.3)
                painter.setFont(self._small_font)
                fm = painter.fontMetrics()
                tw = fm.horizontalAdvance(toast.text)
                x = (self.width() - (tw + 26)) / 2.0
                self._draw_pill(painter, x, y, toast.text, QColor("#6366f1"), alpha, dark=True)
                y += 34.0

    def _draw_ai_cursor(self, painter: QPainter, x: float, y: float, label: str, alpha: float) -> None:
        # Soft halo
        halo = QColor("#38bdf8")
        halo.setAlphaF(0.28 * alpha)
        painter.setBrush(halo)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(x, y), 18, 18)

        # Vector pointer shape
        path = QPainterPath()
        path.moveTo(x, y)
        path.lineTo(x + 2, y + 22)
        path.lineTo(x + 8, y + 16)
        path.lineTo(x + 17, y + 15)
        path.closeSubpath()

        grad = QLinearGradient(x, y, x + 18, y + 22)
        c1 = QColor("#38bdf8")
        c2 = QColor("#8b5cf6")
        c1.setAlphaF(alpha)
        c2.setAlphaF(alpha)
        grad.setColorAt(0.0, c1)
        grad.setColorAt(1.0, c2)

        border = QColor("#ffffff")
        border.setAlphaF(0.95 * alpha)
        painter.setBrush(grad)
        painter.setPen(QPen(border, 1.8))
        painter.drawPath(path)

        if label:
            self._draw_pill(painter, x + 20, y + 14, label, QColor("#38bdf8"), alpha, dark=True)

    def _draw_pill(
        self,
        painter: QPainter,
        x: float,
        y: float,
        text: str,
        accent: QColor,
        alpha: float,
        dark: bool = False,
    ) -> None:
        painter.setFont(self._font)
        fm = painter.fontMetrics()
        text_w = fm.horizontalAdvance(text)
        w = text_w + 22.0
        h = 26.0
        x = max(6.0, min(self.width() - w - 6.0, x))
        y = max(6.0, min(self.height() - h - 6.0, y))

        bg = QColor(15, 23, 42) if dark else QColor(accent)
        bg.setAlphaF((0.90 if dark else 0.92) * alpha)
        border = QColor(accent)
        border.setAlphaF(0.95 * alpha)
        painter.setBrush(bg)
        painter.setPen(QPen(border, 1.3))
        painter.drawRoundedRect(QRectF(x, y, w, h), 8, 8)

        fg = QColor("#f8fafc")
        fg.setAlphaF(alpha)
        painter.setPen(fg)
        painter.drawText(QRectF(x, y, w, h), Qt.AlignmentFlag.AlignCenter, text)


# Primary Tara alias (preserves JothiOverlay for backward compatibility)
TaraOverlay = JothiOverlay
