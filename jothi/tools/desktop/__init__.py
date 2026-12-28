"""Desktop interaction skills (mouse, keyboard, windows, screen overlays)."""

from jothi.tools.desktop.keyboard import HotkeyTool, PressKeyTool, TypeTextTool
from jothi.tools.desktop.mouse import ClickTool, DragTool, MoveMouseTool, ScrollTool
from jothi.tools.desktop.screen import (
    CaptureScreenTool,
    ClearOverlaysTool,
    HighlightRegionTool,
    ShowAnnotationTool,
)
from jothi.tools.desktop.windows import FocusWindowTool, GetActiveWindowTool, ListWindowsTool

__all__ = [
    "CaptureScreenTool",
    "ClearOverlaysTool",
    "ClickTool",
    "DragTool",
    "FocusWindowTool",
    "GetActiveWindowTool",
    "HighlightRegionTool",
    "HotkeyTool",
    "ListWindowsTool",
    "MoveMouseTool",
    "PressKeyTool",
    "ScrollTool",
    "ShowAnnotationTool",
    "TypeTextTool",
]
