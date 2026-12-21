"""Jothi — Desktop entry point.

Launches:
- Transparent click-through screen overlay (AI cursor, highlights, arrows, annotations)
- Floating glassmorphic HUD control dock
- Global keyboard hotkeys (Ctrl+Shift+Space toggle Live, ESC pause/takeover)
- Gemini Live API (`gemini-4-live`) real-time video + voice + text computer-use agent
"""

from __future__ import annotations

import ctypes
import sys

from pynput import keyboard
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication

from jothi.agent import JothiAgent
from jothi.config import JothiConfig
from jothi.demo import DemoRunner
from jothi.hud import SettingsDialog, JothiHUD
from jothi.overlay import JothiOverlay


class HotkeyBridge(QObject):
    """Thread-safe bridge from pynput global hotkey thread to Qt UI thread."""

    toggle_live = pyqtSignal()
    emergency_pause = pyqtSignal()


def enable_windows_dpi_awareness() -> None:
    """Ensure accurate pixel coordinate mapping on high-DPI Windows displays."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor DPI aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def main() -> int:
    enable_windows_dpi_awareness()

    app = QApplication(sys.argv)
    app.setApplicationName("Jothi")
    app.setQuitOnLastWindowClosed(False)

    config = JothiConfig.load()
    agent = JothiAgent(config)
    rect = agent.capturer.get_monitor_rect()

    screen_geo = app.primaryScreen().geometry()

    overlay = JothiOverlay(screen_geo.left(), screen_geo.top(), screen_geo.width(), screen_geo.height())
    overlay.overlay_enabled = config.overlay_enabled
    overlay.show()

    hud = JothiHUD(config)
    # Anchor Dynamic Island at top-center in logical screen coordinates (DPI-safe)
    hud.snap_to_top_center()
    hud.show()
    hud.raise_()
    hud.activateWindow()

    demo = DemoRunner(get_rect=agent.capturer.get_monitor_rect)

    # Wire agent -> UI/overlay
    agent.overlay_event.connect(overlay.handle_event)
    agent.transcript_received.connect(hud.append_transcript)
    agent.action_logged.connect(hud.append_action)
    agent.stats_updated.connect(hud.set_stats)
    agent.mic_level.connect(lambda lv: hud.orb.set_level(lv))
    agent.speaker_level.connect(lambda lv: hud.orb.set_level(lv) if lv > 0.02 else None)

    def on_status(state: str, detail: str) -> None:
        hud.set_status(state, detail)
        overlay.live_active = state in ("live", "paused")
        overlay.paused = state == "paused"
        overlay.update()

    def on_error(msg: str) -> None:
        print(f"[Jothi ERROR] {msg}", flush=True)
        hud.open_drawer(force=True)
        hud.append_transcript("system", f"⚠ {msg}")

    agent.status_changed.connect(on_status)
    agent.error_occurred.connect(on_error)

    # Wire demo -> UI/overlay
    demo.overlay_event.connect(overlay.handle_event)
    demo.transcript_received.connect(hud.append_transcript)
    demo.action_logged.connect(hud.append_action)
    demo.finished.connect(lambda: on_status("idle", "Demo finished — Ready"))

    # Actions
    def toggle_live() -> None:
        if demo.is_running:
            demo.stop()
        if agent.is_running:
            agent.stop()
        else:
            hud.open_drawer()
            agent.start()

    def toggle_pause() -> None:
        if demo.is_running:
            demo.stop()
            return
        if agent.is_running:
            agent.set_paused(not agent.is_paused)

    def emergency_pause() -> None:
        if demo.is_running:
            demo.stop()
            return
        if agent.is_running and not agent.is_paused:
            agent.set_paused(True)
            hud.append_transcript("system", "ESC pressed — paused for manual takeover.")

    def open_settings() -> None:
        dlg = SettingsDialog(config, parent=hud)
        if dlg.exec():
            agent.update_config(config)
            overlay.overlay_enabled = config.overlay_enabled
            new_rect = agent.capturer.get_monitor_rect()
            overlay.set_monitor_geometry(new_rect.left, new_rect.top, new_rect.width, new_rect.height)
            overlay.update()
            hud.append_transcript("system", "Settings saved.")

    def start_demo() -> None:
        if agent.is_running:
            agent.stop()
        hud.open_drawer()
        on_status("live", "Demo Mode — live overlay preview")
        demo.start()

    def handle_text(text: str) -> None:
        hud.open_drawer()
        if not agent.is_running:
            agent.send_text(text)
            agent.start()
        else:
            agent.send_text(text)

    def quit_app() -> None:
        demo.stop()
        agent.stop()
        try:
            hotkeys.stop()
        except Exception:
            pass
        overlay.close()
        hud.close()
        app.quit()

    hud.toggle_live_requested.connect(toggle_live)
    hud.pause_requested.connect(toggle_pause)
    hud.mic_toggled.connect(agent.set_mic_enabled)
    hud.control_toggled.connect(agent.set_control_enabled)
    hud.text_submitted.connect(handle_text)
    hud.settings_requested.connect(open_settings)
    hud.demo_requested.connect(start_demo)
    hud.quit_requested.connect(quit_app)

    # Global hotkeys
    hk_bridge = HotkeyBridge()
    hk_bridge.toggle_live.connect(toggle_live)
    hk_bridge.emergency_pause.connect(emergency_pause)

    hotkeys = keyboard.GlobalHotKeys(
        {
            config.hotkeys.get("toggle_live", "<ctrl>+<shift>+<space>"): hk_bridge.toggle_live.emit,
            config.hotkeys.get("emergency_stop", "<esc>"): hk_bridge.emergency_pause.emit,
        }
    )
    hotkeys.start()

    hud.append_transcript("system", "Hi, I'm Jothi! I'm here to help — click 'Demo' for a quick tour, or 'Go Live' whenever you're ready to chat.")
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
