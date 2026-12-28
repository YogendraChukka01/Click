"""Jothi 2.0 Perception Layer — screen capture, Windows UI inspection, optional OCR, and vision grounding."""

from jothi.perception.analyzer import ScreenObservation, ScreenPerception
from jothi.perception.ocr import OCREngine, OCRResult
from jothi.perception.windows_ui import (
    WindowInfo,
    focus_window_by_title,
    get_active_window_info,
    list_open_windows,
)

__all__ = [
    "OCREngine",
    "OCRResult",
    "ScreenObservation",
    "ScreenPerception",
    "WindowInfo",
    "focus_window_by_title",
    "get_active_window_info",
    "list_open_windows",
]
