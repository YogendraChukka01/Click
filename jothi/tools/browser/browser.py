"""Browser launch / URL opening tool (Level 2 reversible)."""

from __future__ import annotations

import asyncio
import webbrowser
from typing import Any
from urllib.parse import urlparse

from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class OpenUrlTool(BaseTool):
    spec = ToolSpec(
        name="open_url",
        description="Open an HTTP/HTTPS webpage in the user's default web browser.",
        category="browser",
        permission_level=PermissionLevel.LEVEL_2_REVERSIBLE,
        requires_desktop_control=True,
        params=(ToolParam("url", "string", "Valid HTTP or HTTPS URL to open"),),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        url = str(arguments["url"]).strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="validation_error", message="Only valid http/https URLs are permitted."),
            )
        opened = await asyncio.to_thread(webbrowser.open, url)
        return ToolResult(tool_name=self.spec.name, ok=bool(opened), data={"url": url, "opened": bool(opened)})
