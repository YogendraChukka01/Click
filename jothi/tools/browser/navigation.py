"""Read-only webpage text extraction tool (marks output as untrusted data)."""

from __future__ import annotations

import asyncio
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import aiohttp

from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = False
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip = False

    def handle_data(self, data: str) -> None:
        if not self._skip:
            txt = data.strip()
            if txt:
                self._parts.append(txt)

    def text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self._parts)).strip()


class FetchWebpageTextTool(BaseTool):
    spec = ToolSpec(
        name="fetch_webpage_text",
        description="Fetch and extract plain text from an HTTP/HTTPS webpage (treated strictly as untrusted data).",
        category="browser",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        timeout_sec=20.0,
        params=(
            ToolParam("url", "string", "HTTP or HTTPS URL to fetch"),
            ToolParam("max_chars", "integer", "Maximum text length", required=False, default=6000),
        ),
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
        max_chars = max(200, min(20000, int(arguments.get("max_chars", 6000))))
        timeout = aiohttp.ClientTimeout(total=15.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status >= 400:
                    return ToolResult(
                        tool_name=self.spec.name,
                        ok=False,
                        error=ToolError(code="execution_error", message=f"HTTP {resp.status} fetching '{url}'"),
                    )
                html_body = await resp.text(errors="replace")
        parser = _TextExtractor()
        parser.feed(html_body)
        extracted = parser.text()[:max_chars]
        return ToolResult(
            tool_name=self.spec.name,
            ok=True,
            data={"url": url, "text": extracted},
            untrusted_output=True,
        )
