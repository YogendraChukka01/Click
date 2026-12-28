"""Desktop keyboard tools wrapping DesktopController."""

from __future__ import annotations

import asyncio
from typing import Any

from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class TypeTextTool(BaseTool):
    spec = ToolSpec(
        name="type_text",
        description="Type text into the currently focused application window.",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_3_MUTATING,
        requires_desktop_control=True,
        params=(
            ToolParam("text", "string", "Exact text to type"),
            ToolParam("press_enter", "boolean", "Press Enter after typing", required=False, default=False),
        ),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(
            self._controller.type_text,
            text=arguments["text"],
            press_enter=arguments.get("press_enter", False),
        )
        ok = bool(res.get("ok", False))
        return ToolResult(
            tool_name=self.spec.name,
            ok=ok,
            data=res if ok else {},
            error=None if ok else ToolError(code="execution_error", message=str(res.get("error", "Type failed"))),
        )


class PressKeyTool(BaseTool):
    spec = ToolSpec(
        name="press_key",
        description="Press a single keyboard key (e.g. enter, tab, esc, backspace).",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_2_REVERSIBLE,
        requires_desktop_control=True,
        params=(ToolParam("key", "string", "Key name to press"),),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(self._controller.press_key, arguments["key"])
        ok = bool(res.get("ok", False))
        return ToolResult(
            tool_name=self.spec.name,
            ok=ok,
            data=res if ok else {},
            error=None if ok else ToolError(code="execution_error", message=str(res.get("error", "Key press failed"))),
        )


class HotkeyTool(BaseTool):
    spec = ToolSpec(
        name="hotkey",
        description="Press a keyboard shortcut combination (e.g. ['ctrl', 's']).",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_3_MUTATING,
        requires_desktop_control=True,
        params=(
            ToolParam("keys", "array", "List of keys to press simultaneously", items_type="string"),
        ),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(self._controller.hotkey, list(arguments["keys"]))
        ok = bool(res.get("ok", False))
        return ToolResult(
            tool_name=self.spec.name,
            ok=ok,
            data=res if ok else {},
            error=None if ok else ToolError(code="execution_error", message=str(res.get("error", "Hotkey failed"))),
        )
