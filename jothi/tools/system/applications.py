"""Application launch tool wrapping DesktopController.open_app (Level 2 reversible)."""

from __future__ import annotations

import asyncio
from typing import Any

from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class OpenApplicationTool(BaseTool):
    spec = ToolSpec(
        name="open_app",
        description="Launch a known safe Windows desktop application (notepad, calc, paint, explorer, terminal, settings, edge, chrome).",
        category="system",
        permission_level=PermissionLevel.LEVEL_2_REVERSIBLE,
        requires_desktop_control=True,
        params=(ToolParam("app_name", "string", "Application name to open"),),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(self._controller.open_app, arguments["app_name"])
        ok = bool(res.get("ok", False))
        return ToolResult(
            tool_name=self.spec.name,
            ok=ok,
            data=res if ok else {},
            error=None if ok else ToolError(code="execution_error", message=str(res.get("error", "Failed to open app"))),
        )
