"""Jothi 2.0 Tool Registry, Executor, Skills, and Legacy Gemini Live compatibility."""

from __future__ import annotations

from typing import Any

from jothi.tools.browser import FetchWebpageTextTool, OpenUrlTool
from jothi.tools.desktop import (
    CaptureScreenTool,
    ClearOverlaysTool,
    ClickTool,
    DragTool,
    FocusWindowTool,
    GetActiveWindowTool,
    HighlightRegionTool,
    HotkeyTool,
    ListWindowsTool,
    MoveMouseTool,
    PressKeyTool,
    ScrollTool,
    ShowAnnotationTool,
    TypeTextTool,
)
from jothi.tools.executor import ToolExecutor
from jothi.tools.files import (
    DeleteFileTool,
    EditFileTool,
    ListDirectoryTool,
    ReadFileTool,
    RenameFileTool,
    SearchFilesTool,
    WriteFileTool,
)
from jothi.tools.legacy import SYSTEM_PROMPT, build_function_declarations, dispatch_tool
from jothi.tools.registry import ToolRegistry
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec
from jothi.tools.system import (
    OpenApplicationTool,
    RestrictedCommandTool,
    RunTestsTool,
    SearchCodeTool,
)


def create_default_registry(
    controller: Any | None = None,
    capturer: Any | None = None,
) -> ToolRegistry:
    """Register the standard Jothi 2.0 desktop, file, browser, system, and developer skills."""
    registry = ToolRegistry()

    # File skills (always available)
    for tool in (
        ReadFileTool(),
        ListDirectoryTool(),
        SearchFilesTool(),
        WriteFileTool(),
        EditFileTool(),
        RenameFileTool(),
        DeleteFileTool(),
    ):
        registry.register(tool)

    # Browser skills
    registry.register(OpenUrlTool())
    registry.register(FetchWebpageTextTool())

    # Window inspection skills
    registry.register(ListWindowsTool())
    registry.register(GetActiveWindowTool())
    registry.register(FocusWindowTool())

    # Developer & restricted system skills
    registry.register(RestrictedCommandTool())
    registry.register(SearchCodeTool())
    registry.register(RunTestsTool())

    # Screen capture skill
    if capturer is not None:
        registry.register(CaptureScreenTool(capturer))

    # Desktop controller skills
    if controller is not None:
        for tool in (
            ClickTool(controller),
            MoveMouseTool(controller),
            ScrollTool(controller),
            DragTool(controller),
            TypeTextTool(controller),
            PressKeyTool(controller),
            HotkeyTool(controller),
            OpenApplicationTool(controller),
            HighlightRegionTool(controller),
            ShowAnnotationTool(controller),
            ClearOverlaysTool(controller),
        ):
            registry.register(tool)

    return registry


__all__ = [
    "BaseTool",
    "SYSTEM_PROMPT",
    "ToolError",
    "ToolExecutor",
    "ToolParam",
    "ToolRegistry",
    "ToolResult",
    "ToolSpec",
    "build_function_declarations",
    "create_default_registry",
    "dispatch_tool",
]
