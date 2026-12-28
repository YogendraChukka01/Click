"""File search tool (Level 1 read-only)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class SearchFilesTool(BaseTool):
    spec = ToolSpec(
        name="search_files",
        description="Search for files matching a glob pattern inside an allowed directory.",
        category="files",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        params=(
            ToolParam("directory", "string", "Root directory to search"),
            ToolParam("pattern", "string", "Glob pattern (e.g. '*.py' or '*report*')"),
            ToolParam("limit", "integer", "Maximum matches to return", required=False, default=50),
        ),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        root = Path(arguments["directory"]).expanduser()
        if not root.exists() or not root.is_dir():
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="not_found", message=f"Directory not found: '{root}'"),
            )
        pattern = str(arguments["pattern"])
        limit = max(1, min(200, int(arguments.get("limit", 50))))

        def _search() -> list[str]:
            found: list[str] = []
            for p in root.rglob(pattern):
                if cancel_event is not None and cancel_event.is_set():
                    break
                if any(part.startswith(".") or part == "__pycache__" for part in p.parts):
                    continue
                found.append(str(p.resolve()))
                if len(found) >= limit:
                    break
            return found

        matches = await asyncio.to_thread(_search)
        return ToolResult(
            tool_name=self.spec.name,
            ok=True,
            data={"directory": str(root.resolve()), "pattern": pattern, "matches": matches, "count": len(matches)},
        )
