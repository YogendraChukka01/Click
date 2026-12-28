"""Read-only file and directory inspection tools (Level 1)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class ReadFileTool(BaseTool):
    spec = ToolSpec(
        name="read_file",
        description="Read text content from a file within allowed directories.",
        category="files",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        params=(
            ToolParam("path", "string", "Path to the file to read"),
            ToolParam("max_chars", "integer", "Maximum characters to return", required=False, default=16000),
        ),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        p = Path(arguments["path"]).expanduser()
        if not p.exists() or not p.is_file():
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="not_found", message=f"File not found: '{p}'"),
            )
        max_chars = max(100, min(100000, int(arguments.get("max_chars", 16000))))
        content = await asyncio.to_thread(p.read_text, encoding="utf-8", errors="replace")
        truncated = len(content) > max_chars
        return ToolResult(
            tool_name=self.spec.name,
            ok=True,
            data={
                "path": str(p.resolve()),
                "content": content[:max_chars],
                "size_bytes": p.stat().st_size,
                "truncated": truncated,
            },
        )


class ListDirectoryTool(BaseTool):
    spec = ToolSpec(
        name="list_directory",
        description="List files and subdirectories inside an allowed directory.",
        category="files",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        params=(
            ToolParam("directory", "string", "Directory path to list"),
            ToolParam("limit", "integer", "Maximum entries to return", required=False, default=100),
        ),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        d = Path(arguments["directory"]).expanduser()
        if not d.exists() or not d.is_dir():
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="not_found", message=f"Directory not found: '{d}'"),
            )
        limit = max(1, min(500, int(arguments.get("limit", 100))))

        def _list() -> list[dict[str, Any]]:
            entries: list[dict[str, Any]] = []
            for child in sorted(d.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:limit]:
                entries.append(
                    {
                        "name": child.name,
                        "type": "dir" if child.is_dir() else "file",
                        "size_bytes": child.stat().st_size if child.is_file() else 0,
                    }
                )
            return entries

        items = await asyncio.to_thread(_list)
        return ToolResult(
            tool_name=self.spec.name,
            ok=True,
            data={"directory": str(d.resolve()), "entries": items, "count": len(items)},
        )
