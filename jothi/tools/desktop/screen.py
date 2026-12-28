"""Screen capture and visual overlay tools."""

from __future__ import annotations

import asyncio
import base64
from typing import Any

from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class CaptureScreenTool(BaseTool):
    spec = ToolSpec(
        name="capture_screen",
        description="Capture a fresh screenshot of the active monitor.",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        params=(
            ToolParam("show_grid", "boolean", "Overlay 0..1000 coordinate grid", required=False, default=False),
            ToolParam("include_base64", "boolean", "Include base64 JPEG in output", required=False, default=False),
        ),
    )

    def __init__(self, capturer: Any) -> None:
        self._capturer = capturer

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        if self._capturer is None:
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="execution_error", message="Screen capturer is not configured."),
            )
        frame = await asyncio.to_thread(
            self._capturer.capture,
            True,
            bool(arguments.get("show_grid", False)),
            None,
        )
        if frame is None:
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="execution_error", message="Failed to capture screen frame."),
            )
        data: dict[str, Any] = {
            "width": frame.width,
            "height": frame.height,
            "diff_score": round(float(frame.diff_score), 4),
            "bytes_len": len(frame.jpeg_bytes),
        }
        if arguments.get("include_base64", False):
            data["jpeg_base64"] = base64.b64encode(frame.jpeg_bytes).decode("ascii")
        return ToolResult(tool_name=self.spec.name, ok=True, data=data)


class HighlightRegionTool(BaseTool):
    spec = ToolSpec(
        name="highlight_region",
        description="Draw a non-intrusive glowing highlight box on screen (works in Guide-only mode).",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        is_visual_overlay=True,
        params=(
            ToolParam("x", "number", "Left edge 0..1000"),
            ToolParam("y", "number", "Top edge 0..1000"),
            ToolParam("width", "number", "Box width 0..1000"),
            ToolParam("height", "number", "Box height 0..1000"),
            ToolParam("label", "string", "Caption badge", required=False, default=""),
            ToolParam("color", "string", "Hex color", required=False, default="#38bdf8"),
            ToolParam("duration_sec", "number", "Duration in seconds", required=False, default=4.0),
        ),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(
            self._controller.highlight_region,
            x_norm=arguments["x"],
            y_norm=arguments["y"],
            w_norm=arguments["width"],
            h_norm=arguments["height"],
            label=arguments.get("label", ""),
            color=arguments.get("color", "#38bdf8"),
            duration_sec=arguments.get("duration_sec", 4.0),
        )
        return ToolResult(tool_name=self.spec.name, ok=bool(res.get("ok", True)), data=res)


class ShowAnnotationTool(BaseTool):
    spec = ToolSpec(
        name="show_annotation",
        description="Show a floating callout note on screen (works in Guide-only mode).",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        is_visual_overlay=True,
        params=(
            ToolParam("x", "number", "Horizontal coordinate 0..1000"),
            ToolParam("y", "number", "Vertical coordinate 0..1000"),
            ToolParam("text", "string", "Callout text"),
            ToolParam("duration_sec", "number", "Duration in seconds", required=False, default=5.0),
        ),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(
            self._controller.show_annotation,
            x_norm=arguments["x"],
            y_norm=arguments["y"],
            text=arguments["text"],
            duration_sec=arguments.get("duration_sec", 5.0),
        )
        return ToolResult(tool_name=self.spec.name, ok=bool(res.get("ok", True)), data=res)


class ClearOverlaysTool(BaseTool):
    spec = ToolSpec(
        name="clear_overlays",
        description="Clear all on-screen visual overlays.",
        category="desktop",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        is_visual_overlay=True,
        params=(),
    )

    def __init__(self, controller: Any) -> None:
        self._controller = controller

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        res = await asyncio.to_thread(self._controller.clear_overlays)
        return ToolResult(tool_name=self.spec.name, ok=bool(res.get("ok", True)), data=res)
