"""Desktop mouse tools wrapping DesktopController."""

from __future__ import annotations

import asyncio
from typing import Any

from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class ClickTool(BaseTool):
    spec = ToolSpec(
        name="click",
        description="Click at normalized screen coordinates (0..1000).",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_2_REVERSIBLE,
        requires_desktop_control=True,
        params=(
            ToolParam("x", "number", "Horizontal coordinate 0..1000"),
            ToolParam("y", "number", "Vertical coordinate 0..1000"),
            ToolParam("button", "string", "Mouse button", required=False, default="left", enum=("left", "right", "middle")),
            ToolParam("clicks", "integer", "Click count (1-3)", required=False, default=1),
            ToolParam("label", "string", "Optional cursor label", required=False, default=""),
        ),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(
            self._controller.click,
            x_norm=arguments["x"],
            y_norm=arguments["y"],
            button=arguments.get("button", "left"),
            clicks=arguments.get("clicks", 1),
            label=arguments.get("label", ""),
        )
        ok = bool(res.get("ok", False))
        return ToolResult(
            tool_name=self.spec.name,
            ok=ok,
            data=res if ok else {},
            error=None if ok else ToolError(code="execution_error", message=str(res.get("error", "Click failed"))),
        )


class MoveMouseTool(BaseTool):
    spec = ToolSpec(
        name="move_mouse",
        description="Move cursor to normalized coordinates (0..1000) without clicking.",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_2_REVERSIBLE,
        requires_desktop_control=True,
        params=(
            ToolParam("x", "number", "Horizontal coordinate 0..1000"),
            ToolParam("y", "number", "Vertical coordinate 0..1000"),
            ToolParam("label", "string", "Optional hover label", required=False, default=""),
        ),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(
            self._controller.move_mouse,
            x_norm=arguments["x"],
            y_norm=arguments["y"],
            label=arguments.get("label", ""),
        )
        ok = bool(res.get("ok", False))
        return ToolResult(
            tool_name=self.spec.name,
            ok=ok,
            data=res if ok else {},
            error=None if ok else ToolError(code="execution_error", message=str(res.get("error", "Move failed"))),
        )


class ScrollTool(BaseTool):
    spec = ToolSpec(
        name="scroll",
        description="Scroll vertically at normalized screen coordinates (negative=down, positive=up).",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_2_REVERSIBLE,
        requires_desktop_control=True,
        params=(
            ToolParam("amount", "integer", "Scroll clicks (e.g. -400 down, 400 up)"),
            ToolParam("x", "number", "Horizontal coordinate 0..1000", required=False, default=500.0),
            ToolParam("y", "number", "Vertical coordinate 0..1000", required=False, default=500.0),
        ),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(
            self._controller.scroll,
            x_norm=arguments.get("x", 500.0),
            y_norm=arguments.get("y", 500.0),
            amount=arguments["amount"],
        )
        ok = bool(res.get("ok", False))
        return ToolResult(
            tool_name=self.spec.name,
            ok=ok,
            data=res if ok else {},
            error=None if ok else ToolError(code="execution_error", message=str(res.get("error", "Scroll failed"))),
        )


class DragTool(BaseTool):
    spec = ToolSpec(
        name="drag",
        description="Click and drag from (from_x, from_y) to (to_x, to_y) in 0..1000 coordinates.",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_3_MUTATING,
        requires_desktop_control=True,
        params=(
            ToolParam("from_x", "number", "Start X 0..1000"),
            ToolParam("from_y", "number", "Start Y 0..1000"),
            ToolParam("to_x", "number", "End X 0..1000"),
            ToolParam("to_y", "number", "End Y 0..1000"),
            ToolParam("duration_sec", "number", "Drag duration in seconds", required=False, default=0.35),
        ),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(
            self._controller.drag,
            from_x=arguments["from_x"],
            from_y=arguments["from_y"],
            to_x=arguments["to_x"],
            to_y=arguments["to_y"],
            duration_sec=arguments.get("duration_sec", 0.35),
        )
        ok = bool(res.get("ok", False))
        return ToolResult(
            tool_name=self.spec.name,
            ok=ok,
            data=res if ok else {},
            error=None if ok else ToolError(code="execution_error", message=str(res.get("error", "Drag failed"))),
        )
