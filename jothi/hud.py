"""Ultra-minimal Dynamic Island HUD and Settings dialog for Jothi.

Displays only:
- The animated live interaction icon (click to Go Live / Stop)
- A smooth audio wave animation that expands horizontally while speaking

Everything else (Pause, Mic, Act/Guide, Demo, Chat Drawer, Settings, Quit) is
hidden by default and accessible anytime via right-click menu or global hotkeys
(`Ctrl+Shift+Space` to toggle Live, `ESC` to pause/take over).
"""

from __future__ import annotations

import datetime
import html
import math

from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from jothi.config import JothiConfig
from jothi.screen import ScreenCapturer

DARK_STYLE = """
QWidget {
    color: #e2e8f0;
    font-family: "Segoe UI Variable", "Segoe UI", system-ui, sans-serif;
    font-size: 12px;
}
QMenu {
    background-color: rgba(9, 13, 22, 246);
    border: 1px solid rgba(255, 255, 255, 28);
    border-radius: 12px;
    padding: 6px;
    color: #e2e8f0;
}
QMenu::item {
    padding: 6px 14px;
    border-radius: 8px;
}
QMenu::item:selected {
    background-color: rgba(56, 189, 248, 42);
    color: #ffffff;
}
QMenu::separator {
    height: 1px;
    background: rgba(255, 255, 255, 18);
    margin: 4px 8px;
}
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: rgba(15, 23, 42, 215);
    border: 1px solid rgba(148, 163, 184, 52);
    border-radius: 10px;
    padding: 6px 10px;
    color: #f8fafc;
    selection-background-color: #0284c7;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid rgba(56, 189, 248, 190);
    background-color: rgba(15, 23, 42, 245);
}
QTextBrowser#islandFeed {
    background-color: rgba(9, 13, 22, 185);
    border: 1px solid rgba(148, 163, 184, 32);
    border-radius: 12px;
    padding: 6px;
    color: #e2e8f0;
}
QPushButton {
    background-color: rgba(255, 255, 255, 16);
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 10px;
    padding: 0px 10px;
    min-height: 26px;
    max-height: 26px;
    font-weight: 600;
    font-size: 11px;
    color: #e2e8f0;
}
QPushButton:hover {
    background-color: rgba(255, 255, 255, 30);
    border: 1px solid rgba(255, 255, 255, 42);
    color: #ffffff;
}
QPushButton#primaryBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0ea5e9, stop:1 #6366f1);
    border: 1px solid rgba(125, 211, 252, 160);
    color: #ffffff;
}
QPushButton#primaryBtn:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #38bdf8, stop:1 #818cf8);
}
QPushButton#iconBtn {
    background-color: rgba(255, 255, 255, 12);
    border: 1px solid rgba(255, 255, 255, 18);
    border-radius: 12px;
    padding: 0px;
    min-height: 24px;
    max-height: 24px;
    font-size: 11px;
    color: #cbd5e1;
}
QPushButton#iconBtn:hover {
    background-color: rgba(255, 255, 255, 28);
    color: #ffffff;
}
QScrollBar:vertical {
    width: 6px;
    background: transparent;
    margin: 4px 1px;
}
QScrollBar::handle:vertical {
    background: rgba(148, 163, 184, 70);
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QCheckBox {
    spacing: 8px;
    color: #cbd5e1;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 1px solid rgba(148, 163, 184, 80);
    background: rgba(15, 23, 42, 220);
}
QCheckBox::indicator:checked {
    background: #0ea5e9;
    border: 1px solid #7dd3fc;
}
QDialog#settingsDialog {
    background-color: #060912;
}
QLabel#sectionLabel {
    color: #38bdf8;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.2px;
    padding-top: 6px;
}
"""

_STATE_PALETTES = {
    "idle": (QColor("#38bdf8"), QColor("#6366f1"), QColor("#94a3b8")),
    "connecting": (QColor("#a78bfa"), QColor("#38bdf8"), QColor("#c4b5fd")),
    "live": (QColor("#38bdf8"), QColor("#6366f1"), QColor("#2dd4bf")),
    "paused": (QColor("#fbbf24"), QColor("#f59e0b"), QColor("#fde68a")),
}


class VoiceOrb(QWidget):
    """Animated live interaction orb reacting smoothly to voice levels."""

    level_received = pyqtSignal(float)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(32, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._target_level = 0.0
        self._display_level = 0.0
        self._phase = 0.0
        self._state = "idle"  # idle | connecting | live | paused

        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_state(self, state: str) -> None:
        self._state = state
        self.update()

    def set_level(self, level: float) -> None:
        clamped = max(0.0, min(1.0, float(level)))
        self._target_level = clamped
        self.level_received.emit(clamped)

    def level(self) -> float:
        return self._display_level

    def _tick(self) -> None:
        if self._target_level > self._display_level:
            self._display_level += (self._target_level - self._display_level) * 0.45
        else:
            self._display_level += (self._target_level - self._display_level) * 0.16
        self._target_level *= 0.88

        speed = 0.15 if self._state in ("live", "connecting") else 0.055
        self._phase = (self._phase + speed) % (math.tau * 100.0)
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        c1, c2, c3 = _STATE_PALETTES.get(self._state, _STATE_PALETTES["idle"])
        breathe = 0.5 + 0.5 * math.sin(self._phase * (2.2 if self._state == "connecting" else 1.25))
        lv = self._display_level

        # Reactive glow halo
        halo_r = 10.5 + lv * 4.5 + (breathe * 1.6 if self._state != "idle" else breathe * 0.6)
        halo_grad = QRadialGradient(cx, cy, halo_r)
        hc = QColor(c1)
        hc.setAlpha(int((70 if self._state != "idle" else 34) + 95 * lv + 22 * breathe))
        halo_grad.setColorAt(0.0, hc)
        halo_grad.setColorAt(1.0, QColor(c1.red(), c1.green(), c1.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo_grad)
        p.drawEllipse(QRectF(cx - halo_r, cy - halo_r, halo_r * 2, halo_r * 2))

        # Core live interaction orb
        core_r = 8.4 + lv * 2.4 + (breathe * 0.5 if self._state != "idle" else 0.0)
        ox = math.cos(self._phase * 1.1) * (core_r * 0.45)
        oy = math.sin(self._phase * 0.9) * (core_r * 0.45)
        core_grad = QLinearGradient(cx - core_r + ox, cy - core_r + oy, cx + core_r, cy + core_r)
        core_grad.setColorAt(0.0, c1)
        core_grad.setColorAt(0.55, c2)
        core_grad.setColorAt(1.0, c3)
        p.setBrush(core_grad)
        p.drawEllipse(QRectF(cx - core_r, cy - core_r, core_r * 2, core_r * 2))

        # Specular glass highlight
        spec_r = core_r * 0.35
        spec = QRadialGradient(cx - core_r * 0.30, cy - core_r * 0.32, spec_r * 1.5)
        spec.setColorAt(0.0, QColor(255, 255, 255, 200 if self._state != "idle" else 135))
        spec.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(spec)
        p.drawEllipse(QRectF(cx - core_r * 0.62, cy - core_r * 0.64, spec_r * 2.2, spec_r * 2.2))

        # Subtle live sparkle dot in center when idle, rotating arc when connecting
        if self._state == "connecting":
            pen = QPen(QColor(224, 242, 254, 225), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            arc_r = core_r + 3.0
            start_deg = int(-math.degrees(self._phase * 3.0) * 16)
            p.drawArc(QRectF(cx - arc_r, cy - arc_r, arc_r * 2, arc_r * 2), start_deg, 115 * 16)
        elif self._state == "paused":
            p.setBrush(QColor(15, 23, 42, 220))
            p.drawRoundedRect(QRectF(cx - 2.6, cy - 3.2, 1.9, 6.4), 0.9, 0.9)
            p.drawRoundedRect(QRectF(cx + 0.7, cy - 3.2, 1.9, 6.4), 0.9, 0.9)


class WaveformBars(QWidget):
    """Smooth 7-bar Dynamic Island speaking wave animation."""

    def __init__(self, orb: VoiceOrb, parent=None) -> None:
        super().__init__(parent)
        self._orb = orb
        self._state = "idle"
        self._phase = 0.0
        self.setFixedSize(62, 26)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_state(self, state: str) -> None:
        self._state = state
        self.update()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.24) % (math.tau * 100.0)
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)

        c1, c2, c3 = _STATE_PALETTES.get(self._state, _STATE_PALETTES["idle"])
        lv = max(self._orb.level(), 0.22 if self._state == "connecting" else 0.14)
        cy = self.height() / 2.0
        bar_w = 3.2
        gap = 4.2
        count = 7
        total_w = count * bar_w + (count - 1) * gap
        start_x = (self.width() - total_w) / 2.0

        envelope = (0.38, 0.68, 0.92, 1.0, 0.92, 0.68, 0.38)
        for i, env in enumerate(envelope):
            wave = 0.5 + 0.5 * math.sin(self._phase * (1.15 + i * 0.18) + i * 0.95)
            h = 4.0 + (lv * 16.0 + wave * 6.0) * env
            h = min(self.height() - 2.0, h)
            x = start_x + i * (bar_w + gap)
            color = c1 if i % 3 == 0 else (c3 if i % 3 == 1 else c2)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(x, cy - h / 2.0, bar_w, h), bar_w / 2.0, bar_w / 2.0)


class SettingsDialog(QDialog):
    """Configuration modal for API key, model, voice, FPS, and safety settings."""

    def __init__(self, config: JothiConfig, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsDialog")
        self.setWindowTitle("Jothi Settings")
        self.setMinimumWidth(450)
        self.setStyleSheet(DARK_STYLE)
        self._config = config

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        header = QLabel("JOTHI  •  SETTINGS")
        header.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        header.setStyleSheet("color: #f8fafc; letter-spacing: 1.5px;")
        layout.addWidget(header)

        subtitle = QLabel("Configure your Gemini Live session, screen stream, and safety controls.")
        subtitle.setStyleSheet("color: #94a3b8; font-size: 11px;")
        layout.addWidget(subtitle)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: rgba(148, 163, 184, 35);")
        layout.addWidget(sep)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        model_hdr = QLabel("MODEL & VOICE")
        model_hdr.setObjectName("sectionLabel")
        form.addRow(model_hdr, QLabel(""))

        self.api_key_edit = QLineEdit(config.api_key)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("Uses GEMINI_API_KEY env var if left blank")
        form.addRow("Gemini API Key:", self.api_key_edit)

        self.model_edit = QLineEdit(config.model)
        form.addRow("Live Model:", self.model_edit)

        self.voice_combo = QComboBox()
        self.voice_combo.setEditable(True)
        self.voice_combo.addItems(["Puck", "Kore", "Charon", "Fenrir", "Aoede", "Leda", "Orus", "Zephyr"])
        self.voice_combo.setCurrentText(config.voice_name)
        form.addRow("Voice:", self.voice_combo)

        self.thinking_combo = QComboBox()
        self.thinking_combo.addItems(["minimal", "low", "medium", "high"])
        self.thinking_combo.setCurrentText(config.thinking_level)
        form.addRow("Reasoning Depth:", self.thinking_combo)

        screen_hdr = QLabel("VISION & DISPLAY")
        screen_hdr.setObjectName("sectionLabel")
        form.addRow(screen_hdr, QLabel(""))

        self.fps_spin = QDoubleSpinBox()
        self.fps_spin.setRange(0.25, 5.0)
        self.fps_spin.setSingleStep(0.25)
        self.fps_spin.setValue(config.fps)
        form.addRow("Screen FPS:", self.fps_spin)

        self.width_spin = QSpinBox()
        self.width_spin.setRange(640, 1920)
        self.width_spin.setSingleStep(160)
        self.width_spin.setValue(config.max_width)
        form.addRow("Max Frame Width:", self.width_spin)

        self.monitor_combo = QComboBox()
        try:
            monitors = ScreenCapturer().list_monitors()
            for m in monitors:
                label = f"Monitor {m['index']} ({m['width']}×{m['height']})"
                if m["index"] == 0:
                    label = f"All Monitors ({m['width']}×{m['height']})"
                self.monitor_combo.addItem(label, m["index"])
        except Exception:
            self.monitor_combo.addItem("Primary Monitor", 1)
        idx = self.monitor_combo.findData(config.monitor_index)
        if idx >= 0:
            self.monitor_combo.setCurrentIndex(idx)
        form.addRow("Target Monitor:", self.monitor_combo)

        behavior_hdr = QLabel("BEHAVIOR & SAFETY")
        behavior_hdr.setObjectName("sectionLabel")
        form.addRow(behavior_hdr, QLabel(""))

        self.proactive_chk = QCheckBox("Proactive video (speak when screen changes)")
        self.proactive_chk.setChecked(config.proactive_video)
        form.addRow("", self.proactive_chk)

        self.control_chk = QCheckBox("Allow mouse & keyboard control")
        self.control_chk.setChecked(config.allow_control)
        form.addRow("", self.control_chk)

        self.overlay_chk = QCheckBox("Show transparent on-screen overlay")
        self.overlay_chk.setChecked(config.overlay_enabled)
        form.addRow("", self.overlay_chk)

        self.extra_prompt = QPlainTextEdit(config.system_prompt_extra)
        self.extra_prompt.setMaximumHeight(68)
        self.extra_prompt.setPlaceholderText("Optional custom instructions for Jothi...")
        form.addRow("Custom Prompt:", self.extra_prompt)

        layout.addLayout(form)

        note = QLabel("Click orb: Go Live/Stop  •  Right-click pill: Menu  •  Ctrl+Shift+Space  •  ESC: Pause")
        note.setStyleSheet("color: #64748b; font-size: 10px;")
        note.setWordWrap(True)
        layout.addWidget(note)

        btns = QHBoxLayout()
        btns.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("primaryBtn")
        save_btn.clicked.connect(self._save)
        btns.addWidget(cancel_btn)
        btns.addWidget(save_btn)
        layout.addLayout(btns)

    def _save(self) -> None:
        self._config.api_key = self.api_key_edit.text().strip()
        self._config.model = self.model_edit.text().strip() or "gemini-4-live"
        self._config.voice_name = self.voice_combo.currentText().strip() or "Puck"
        self._config.thinking_level = self.thinking_combo.currentText()
        self._config.fps = float(self.fps_spin.value())
        self._config.max_width = int(self.width_spin.value())
        self._config.monitor_index = int(self.monitor_combo.currentData() or 1)
        self._config.proactive_video = self.proactive_chk.isChecked()
        self._config.allow_control = self.control_chk.isChecked()
        self._config.overlay_enabled = self.overlay_chk.isChecked()
        self._config.system_prompt_extra = self.extra_prompt.toPlainText().strip()
        self._config.save()
        self.accept()


class JothiHUD(QWidget):
    """Minimal obsidian-glass Dynamic Island HUD.

    - ``idle`` pill: just the glowing live interaction icon (orb)
    - ``speaking`` pill: smoothly expands to show the live wave animation
    - ``drawer`` (hidden by default; right-click menu → Show Chat & Controls)
    """

    toggle_live_requested = pyqtSignal()
    pause_requested = pyqtSignal()
    mic_toggled = pyqtSignal(bool)
    control_toggled = pyqtSignal(bool)
    text_submitted = pyqtSignal(str)
    settings_requested = pyqtSignal()
    demo_requested = pyqtSignal()
    quit_requested = pyqtSignal()

    _IDLE_W, _IDLE_H = 54, 44
    _SPEAK_W, _SPEAK_H = 128, 44
    _DRAWER_W, _DRAWER_H = 420, 300
    _SPEAK_THRESHOLD = 0.04

    def __init__(self, config: JothiConfig) -> None:
        super().__init__(None)
        self.config = config
        self._drag_offset: QPoint | None = None
        self._drag_moved = False
        self._state = "idle"
        self._status_detail = "Ready • Click orb to go live"
        self._mic_on = config.voice_enabled
        self._control_on = config.allow_control
        self._speaking = False
        self._drawer_open = False
        self._glow_phase = 0.0
        self._stats_text = ""

        self.setWindowTitle("Jothi")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(DARK_STYLE)
        self.setToolTip("Click: Go Live / Stop  •  Right-click: Menu  •  Double-click: Re-center")

        self._morph_anim = QVariantAnimation(self)
        self._morph_anim.setDuration(220)
        self._morph_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._morph_anim.valueChanged.connect(self._apply_morph_rect)

        self._speak_hold_timer = QTimer(self)
        self._speak_hold_timer.setSingleShot(True)
        self._speak_hold_timer.timeout.connect(self._end_speaking)

        self._glow_timer = QTimer(self)
        self._glow_timer.setInterval(40)
        self._glow_timer.timeout.connect(self._tick_glow)
        self._glow_timer.start()

        self._build_ui()
        self.orb.level_received.connect(self._on_audio_level)
        self.resize(self._IDLE_W, self._IDLE_H)
        self._sync_visibility()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 6)
        root.setSpacing(6)

        # ---- Ultra-minimal Dynamic Island Row ----
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        bar.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.orb = VoiceOrb()
        bar.addWidget(self.orb)

        self.waveform = WaveformBars(self.orb)
        bar.addWidget(self.waveform)

        root.addLayout(bar)

        # ---- Hidden Optional Drawer (opened only from right-click menu) ----
        self.drawer = QWidget()
        d_layout = QVBoxLayout(self.drawer)
        d_layout.setContentsMargins(0, 2, 0, 2)
        d_layout.setSpacing(6)

        drawer_hdr = QHBoxLayout()
        drawer_hdr.setSpacing(6)
        self.drawer_title = QLabel("Jothi")
        self.drawer_title.setStyleSheet("color: #f8fafc; font-weight: 700; font-size: 11px;")
        drawer_hdr.addWidget(self.drawer_title)
        drawer_hdr.addStretch()
        hide_btn = QPushButton("–")
        hide_btn.setObjectName("iconBtn")
        hide_btn.setFixedSize(24, 24)
        hide_btn.setToolTip("Hide drawer")
        hide_btn.clicked.connect(self.close_drawer)
        drawer_hdr.addWidget(hide_btn)
        d_layout.addLayout(drawer_hdr)

        self.feed = QTextBrowser()
        self.feed.setObjectName("islandFeed")
        self.feed.setOpenExternalLinks(False)
        self.feed.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        d_layout.addWidget(self.feed, stretch=1)

        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self.text_input = QLineEdit()
        self.text_input.setPlaceholderText("Type an instruction…")
        self.text_input.returnPressed.connect(self._submit_text)
        input_row.addWidget(self.text_input, stretch=1)

        send_btn = QPushButton("Send")
        send_btn.setObjectName("primaryBtn")
        send_btn.setMinimumWidth(54)
        send_btn.clicked.connect(self._submit_text)
        input_row.addWidget(send_btn)
        d_layout.addLayout(input_row)

        root.addWidget(self.drawer, stretch=1)

    # ---- Morphing State Logic ----

    def _target_size(self) -> tuple[int, int]:
        if self._drawer_open:
            return self._DRAWER_W, self._DRAWER_H
        if self._speaking or self._state == "connecting":
            return self._SPEAK_W, self._SPEAK_H
        return self._IDLE_W, self._IDLE_H

    def _sync_visibility(self) -> None:
        show_wave = self._speaking or self._state == "connecting" or self._drawer_open
        self.waveform.setVisible(show_wave)
        self.drawer.setVisible(self._drawer_open)

    def _morph_to_current_target(self) -> None:
        target_w, target_h = self._target_size()
        start_geo = self.geometry()
        if start_geo.width() == target_w and start_geo.height() == target_h:
            self._sync_visibility()
            return

        cx = start_geo.center().x()
        top_y = start_geo.top()
        target_x = cx - target_w // 2
        target_y = top_y

        screen = QApplication.screenAt(start_geo.center()) or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            target_x = max(avail.left() + 8, min(target_x, avail.right() - target_w - 8))
            target_y = max(avail.top() + 4, min(target_y, avail.bottom() - target_h - 8))

        end_geo = QRect(target_x, target_y, target_w, target_h)
        if target_w >= start_geo.width() or target_h >= start_geo.height():
            self._sync_visibility()

        self._morph_anim.stop()
        self._morph_anim.setStartValue(start_geo)
        self._morph_anim.setEndValue(end_geo)
        try:
            self._morph_anim.finished.disconnect()
        except TypeError:
            pass
        self._morph_anim.finished.connect(self._sync_visibility)
        self._morph_anim.start()

    def _apply_morph_rect(self, rect: QRect) -> None:
        self.setGeometry(rect)
        self.update()

    def _on_audio_level(self, level: float) -> None:
        if level >= self._SPEAK_THRESHOLD:
            self._speak_hold_timer.start(1000)
            if not self._speaking:
                self._speaking = True
                self._morph_to_current_target()

    def _end_speaking(self) -> None:
        if self._speaking:
            self._speaking = False
            self._morph_to_current_target()

    def open_drawer(self, force: bool = False) -> None:
        """Keep Dynamic Island minimal unless explicitly requested from menu."""
        if not force:
            return
        self._drawer_open = True
        self._morph_to_current_target()

    def close_drawer(self) -> None:
        self._drawer_open = False
        self._morph_to_current_target()

    def snap_to_top_center(self) -> None:
        screen = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        x = avail.left() + (avail.width() - self.width()) // 2
        y = avail.top() + 10
        self.move(x, y)

    # ---- Input & Context Menu ----

    def _submit_text(self) -> None:
        txt = self.text_input.text().strip()
        if not txt:
            return
        self.text_input.clear()
        self.text_submitted.emit(txt)

    def _toggle_mic(self) -> None:
        self._mic_on = not self._mic_on
        self.mic_toggled.emit(self._mic_on)

    def _toggle_control(self) -> None:
        self._control_on = not self._control_on
        self.control_toggled.emit(self._control_on)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        live_label = "Stop Live" if self._state in ("live", "paused", "connecting") else "Go Live"
        menu.addAction(live_label, self.toggle_live_requested.emit)

        if self._state in ("live", "paused"):
            pause_label = "Resume" if self._state == "paused" else "Pause"
            menu.addAction(pause_label, self.pause_requested.emit)

        menu.addSeparator()
        mic_label = "Mute Microphone" if self._mic_on else "Unmute Microphone"
        menu.addAction(mic_label, self._toggle_mic)

        ctrl_label = "Switch to Guide-only Mode" if self._control_on else "Enable Mouse/Keyboard Control"
        menu.addAction(ctrl_label, self._toggle_control)

        menu.addSeparator()
        if self._drawer_open:
            menu.addAction("Hide Chat & Controls", self.close_drawer)
        else:
            menu.addAction("Show Chat & Controls", lambda: self.open_drawer(force=True))
        menu.addAction("Run Demo", self.demo_requested.emit)
        menu.addAction("Settings…", self.settings_requested.emit)
        menu.addAction("Re-center Island", self.snap_to_top_center)
        menu.addSeparator()
        menu.addAction("Quit Jothi", self.quit_requested.emit)
        menu.exec(event.globalPos())

    # ---- Public API (compatible with run.py) ----

    def set_status(self, state: str, detail: str) -> None:
        self._state = state
        self._status_detail = detail
        self.orb.set_state(state)
        self.waveform.set_state(state)
        self.drawer_title.setText(detail)
        self.setToolTip(f"{detail}\nClick: Go Live / Stop  •  Right-click: Menu")
        if state == "idle":
            self._stats_text = ""
        self._morph_to_current_target()
        self.update()

    def set_stats(self, fps: float, latency_ms: int) -> None:
        self._stats_text = f"{fps:.1f}fps • {latency_ms}ms"
        self.setToolTip(f"{self._status_detail} ({self._stats_text})\nClick: Go Live / Stop  •  Right-click: Menu")

    def append_transcript(self, role: str, text: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        safe_text = html.escape(text).replace("\n", "<br>")
        if role == "user":
            badge_bg, badge_fg, label = "rgba(14,165,233,0.22)", "#7dd3fc", "YOU"
            msg_color = "#f1f5f9"
        elif role == "assistant":
            badge_bg, badge_fg, label = "rgba(99,102,241,0.24)", "#c4b5fd", "JOTHI"
            msg_color = "#e2e8f0"
        else:
            badge_bg, badge_fg, label = "rgba(148,163,184,0.16)", "#94a3b8", "SYSTEM"
            msg_color = "#94a3b8"

        snippet = (
            f"<div style='margin:3px 0; padding:5px 8px; background:rgba(255,255,255,0.035); "
            f"border-radius:8px; line-height:1.35;'>"
            f"<span style='background:{badge_bg}; color:{badge_fg}; font-size:9px; font-weight:700; "
            f"padding:1px 5px; border-radius:4px;'>{label}</span>"
            f" <span style='color:#64748b; font-size:9px;'>{ts}</span><br>"
            f"<span style='color:{msg_color}; font-size:11px;'>{safe_text}</span>"
            f"</div>"
        )
        self.feed.append(snippet)
        self._scroll_feed_to_bottom()

    def append_action(self, tool_name: str, summary: str, ok: bool) -> None:
        mark = "✓" if ok else "✕"
        accent = "#34d399" if ok else "#fb7185"
        bg = "rgba(16,185,129,0.10)" if ok else "rgba(244,63,94,0.12)"
        safe_tool = html.escape(tool_name)
        safe_summary = html.escape(summary)
        chip = (
            f"<div style='margin:2px 0 2px 10px; padding:3px 7px; background:{bg}; "
            f"border-left:2px solid {accent}; border-radius:4px; font-size:10px;'>"
            f"<span style='color:{accent}; font-weight:700;'>{mark} {safe_tool}</span>"
            f"<span style='color:#cbd5e1;'>({safe_summary})</span>"
            f"</div>"
        )
        self.feed.append(chip)
        self._scroll_feed_to_bottom()

    def _scroll_feed_to_bottom(self) -> None:
        sb = self.feed.verticalScrollBar()
        if sb is not None:
            sb.setValue(sb.maximum())

    # ---- Rendering ----

    def _tick_glow(self) -> None:
        if self._state in ("live", "connecting", "paused") or self._speaking:
            self._glow_phase = (self._glow_phase + 0.085) % math.tau
            if self.isVisible():
                self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        radius = min(rect.height() / 2.0, 22.0)

        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)

        bg = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
        bg.setColorAt(0.0, QColor(9, 13, 22, 245))
        bg.setColorAt(1.0, QColor(2, 4, 9, 250))
        p.fillPath(path, bg)

        # Glass top specular sheen
        p.save()
        p.setClipPath(path)
        sheen = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + 16)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 24))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 16), sheen)
        p.restore()

        if self._state in ("live", "connecting", "paused") or self._speaking:
            c1, c2, c3 = _STATE_PALETTES.get(self._state, _STATE_PALETTES["live"])
            shift = 0.5 + 0.5 * math.sin(self._glow_phase)
            b_grad = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.bottom())
            b1 = QColor(c1)
            b1.setAlpha(int(155 + 75 * shift))
            b2 = QColor(c2)
            b2.setAlpha(int(125 + 80 * (1.0 - shift)))
            b3 = QColor(c3)
            b3.setAlpha(int(145 + 70 * shift))
            b_grad.setColorAt(0.0, b1)
            b_grad.setColorAt(0.5, b2)
            b_grad.setColorAt(1.0, b3)
            p.setPen(QPen(b_grad, 1.5))
        else:
            p.setPen(QPen(QColor(255, 255, 255, 42), 1.1))

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    # ---- Dragging & Click ----

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_moved = False
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._drag_moved = True
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        was_click = self._drag_offset is not None and not self._drag_moved
        self._drag_offset = None
        self._drag_moved = False
        if was_click and event.button() == Qt.MouseButton.LeftButton and not self._drawer_open:
            self.toggle_live_requested.emit()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.snap_to_top_center()
            event.accept()
