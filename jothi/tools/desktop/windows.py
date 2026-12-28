"""Windows window inspection and switching tools (Win32 ctypes, zero extra deps)."""

from __future__ import annotations

import asyncio
from typing import Any

from jothi.perception.windows_ui import focus_window_by_title, get_active_window_info, list_open_windows
from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class ListWindowsTool(BaseTool):
    spec = ToolSpec(
        name="list_windows",
        description="List currently visible top-level desktop windows.",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        params=(
            ToolParam("limit", "integer", "Maximum number of windows to return", required=False, default=30),
        ),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        limit = max(1, min(100, int(arguments.get("limit", 30))))
        windows = await asyncio.to_thread(list_open_windows, limit)
        return ToolResult(
            tool_name=self.spec.name,
            ok=True,
            data={"windows": [w.to_dict() for w in windows], "count": len(windows)},
        )


class GetActiveWindowTool(BaseTool):
    spec = ToolSpec(
        name="get_active_window",
        description="Get metadata about the currently focused foreground window.",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        params=(),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        info = await asyncio.to_thread(get_active_window_info)
        if info is None:
            return ToolResult(
                tool_name=self.spec.name,
                ok=True,
                data={"window": None, "note": "No foreground window detected."},
            )
        return ToolResult(tool_name=self.spec.name, ok=True, data={"window": info.to_dict()})


class FocusWindowTool(BaseTool):
    spec = ToolSpec(
        name="focus_window",
        description="Bring a visible window whose title contains the given text to the foreground.",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_2_REVERSIBLE,
        requires_desktop_control=True,
        params=(ToolParam("title_contains", "string", "Substring of the target window title"),),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        matched = await asyncio.to_thread(focus_window_by_title, arguments["title_contains"])
        if matched is None:
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(
                    code="not_found",
                    message=f"No visible window matched '{arguments['title_contains']}'.",
                ),
            )
        return ToolResult(tool_name=self.spec.name, ok=True, data={"focused": matched.to_dict()})
