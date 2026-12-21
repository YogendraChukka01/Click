"""Core automated tests for Jothi (safe to run headless)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from jothi.config import JothiConfig
from jothi.controller import DesktopController, normalize_key_name
from jothi.screen import (
    MonitorRect,
    ScreenCapturer,
    annotate_crop_grid,
    annotate_frame_grid,
    norm_box_to_screen,
    norm_to_screen,
    screen_to_norm,
)
from jothi.tools import build_function_declarations, dispatch_tool


class TestJothiCore(unittest.TestCase):
    def test_config_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.json"
            cfg = JothiConfig(model="gemini-4-live", fps=2.0, voice_name="Kore", allow_control=False)
            cfg.save(p)
            loaded = JothiConfig.load(p)
            self.assertEqual(loaded.model, "gemini-4-live")
            self.assertEqual(loaded.fps, 2.0)
            self.assertEqual(loaded.voice_name, "Kore")
            self.assertFalse(loaded.allow_control)

    def test_coordinate_mapping(self) -> None:
        rect = MonitorRect(left=0, top=0, width=1920, height=1080)
        self.assertEqual(norm_to_screen(0, 0, rect), (0, 0))
        self.assertEqual(norm_to_screen(1000, 1000, rect), (1919, 1079))
        self.assertEqual(norm_to_screen(500, 500, rect), (960, 540))
        # Clamping
        self.assertEqual(norm_to_screen(-50, 1200, rect), (0, 1079))
        # Box
        x, y, w, h = norm_box_to_screen(100, 200, 300, 400, rect)
        self.assertGreater(w, 500)
        self.assertGreater(h, 400)

    def test_function_declarations_non_blocking(self) -> None:
        decls = build_function_declarations()
        names = {d.name for d in decls}
        expected = {
            "click",
            "move_mouse",
            "drag",
            "scroll",
            "type_text",
            "press_key",
            "hotkey",
            "open_app",
            "highlight_region",
            "draw_pointer_arrow",
            "show_annotation",
            "zoom_region",
            "clear_overlays",
        }
        self.assertTrue(expected.issubset(names))
        for d in decls:
            self.assertEqual(str(d.behavior).split(".")[-1], "NON_BLOCKING")

    def test_controller_paused_and_guide_mode_blocks_input(self) -> None:
        events: list[dict] = []
        rect = MonitorRect(0, 0, 1920, 1080)
        ctrl = DesktopController(get_rect=lambda: rect, on_overlay_event=events.append, allow_control=False)
        # Input actions blocked in Guide-only mode
        res = dispatch_tool(ctrl, "click", {"x": 500, "y": 500})
        self.assertFalse(res["ok"])
        # Visual overlay actions still work!
        res_hl = dispatch_tool(ctrl, "highlight_region", {"x": 100, "y": 100, "width": 200, "height": 100, "label": "Look"})
        self.assertTrue(res_hl["ok"])
        self.assertEqual(events[-1]["type"], "highlight")

        # Paused mode blocks input even when allow_control=True
        ctrl.allow_control = True
        ctrl.paused = True
        res_paused = dispatch_tool(ctrl, "type_text", {"text": "hello"})
        self.assertFalse(res_paused["ok"])

    def test_key_normalization(self) -> None:
        self.assertEqual(normalize_key_name("Return"), "enter")
        self.assertEqual(normalize_key_name("Control"), "ctrl")
        self.assertEqual(normalize_key_name("Escape"), "esc")
        self.assertEqual(normalize_key_name("Command"), "win")

    def test_screen_capturer_list_monitors(self) -> None:
        cap = ScreenCapturer()
        monitors = cap.list_monitors()
        self.assertGreaterEqual(len(monitors), 1)

    def test_screen_to_norm_roundtrip(self) -> None:
        rect = MonitorRect(left=1920, top=0, width=1920, height=1080)
        for nx, ny in ((0, 0), (500, 500), (250, 750), (1000, 1000)):
            px, py = norm_to_screen(nx, ny, rect)
            rx, ry = screen_to_norm(px, py, rect)
            self.assertAlmostEqual(rx, nx, delta=1.0)
            self.assertAlmostEqual(ry, ny, delta=1.0)

    def test_grid_and_crop_annotation(self) -> None:
        img = Image.new("RGB", (640, 360), (20, 24, 32))
        gridded = annotate_frame_grid(img, show_grid=True, click_marker=(500, 500))
        self.assertEqual(gridded.size, img.size)
        self.assertEqual(gridded.mode, "RGB")
        # Crosshair center pixel should be modified from background
        self.assertNotEqual(gridded.getpixel((320, 180)), (20, 24, 32))

        cropped = annotate_crop_grid(img, 200.0, 200.0, 400.0, 400.0, steps=5)
        self.assertEqual(cropped.size, img.size)
        self.assertEqual(cropped.mode, "RGB")

    def test_zoom_region_dispatch_and_clamping(self) -> None:
        rect = MonitorRect(0, 0, 1920, 1080)
        ctrl = DesktopController(get_rect=lambda: rect, allow_control=False)
        res = dispatch_tool(ctrl, "zoom_region", {"x": 1200, "y": -10, "width": 10, "height": 9999})
        self.assertTrue(res["ok"])
        self.assertEqual(res["action"], "zoom_region")
        self.assertEqual(res["x"], 1000.0)
        self.assertEqual(res["y"], 0.0)
        self.assertEqual(res["width"], 50.0)
        self.assertEqual(res["height"], 800.0)

    def test_click_returns_verified_coordinates(self) -> None:
        events: list[dict] = []
        rect = MonitorRect(0, 0, 1920, 1080)
        ctrl = DesktopController(get_rect=lambda: rect, on_overlay_event=events.append, allow_control=True, action_delay_ms=0)
        with (
            patch("jothi.controller.pyautogui.moveTo") as mock_move,
            patch("jothi.controller.pyautogui.position", return_value=(960, 540)),
            patch("jothi.controller.pyautogui.mouseDown") as mock_down,
            patch("jothi.controller.pyautogui.mouseUp") as mock_up,
        ):
            res = ctrl.click(500, 500, button="left", clicks=2, label="Target")
        self.assertTrue(res["ok"])
        self.assertEqual(res["x"], 960)
        self.assertEqual(res["y"], 540)
        self.assertEqual(res["x_norm"], 500.0)
        self.assertEqual(res["y_norm"], 500.0)
        self.assertEqual(res["cursor_offset_px"], 0.0)
        self.assertEqual(ctrl.last_click_norm, (500.0, 500.0))
        self.assertEqual(mock_move.call_count, 1)
        self.assertEqual(mock_down.call_count, 2)
        self.assertEqual(mock_up.call_count, 2)


if __name__ == "__main__":
    unittest.main()
