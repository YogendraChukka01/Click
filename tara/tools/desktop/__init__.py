"""Desktop interaction skills (mouse, keyboard, windows, screen overlays)."""

from tara.tools.desktop.keyboard import HotkeyTool, PressKeyTool, TypeTextTool
from tara.tools.desktop.mouse import ClickTool, DragTool, MoveMouseTool, ScrollTool
from tara.tools.desktop.screen import (
    CaptureScreenTool,
    ClearOverlaysTool,
    HighlightRegionTool,
    ShowAnnotationTool,
)
from tara.tools.desktop.windows import FocusWindowTool, GetActiveWindowTool, ListWindowsTool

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
