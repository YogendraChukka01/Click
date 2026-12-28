"""Mutating and high-impact file operation tools (Level 3 and Level 4)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class WriteFileTool(BaseTool):
    spec = ToolSpec(
        name="write_file",
        description="Create or overwrite a text file inside an allowed directory.",
        category="files",
        permission_level=PermissionLevel.LEVEL_3_MUTATING,
        params=(
            ToolParam("path", "string", "Target file path"),
            ToolParam("content", "string", "UTF-8 text content to write"),
            ToolParam("overwrite", "boolean", "Allow overwriting an existing file", required=False, default=True),
        ),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        p = Path(arguments["path"]).expanduser()
        overwrite = bool(arguments.get("overwrite", True))
        if p.exists() and not overwrite:
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="execution_error", message=f"File already exists and overwrite=False: '{p}'"),
            )
        p.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(p.write_text, arguments["content"], encoding="utf-8")
        return ToolResult(
            tool_name=self.spec.name,
            ok=True,
            data={"path": str(p.resolve()), "bytes_written": p.stat().st_size},
        )


class EditFileTool(BaseTool):
    spec = ToolSpec(
        name="edit_file",
        description="Replace an exact substring in an existing text file.",
        category="files",
        permission_level=PermissionLevel.LEVEL_3_MUTATING,
        params=(
            ToolParam("path", "string", "Target file path"),
            ToolParam("old_text", "string", "Exact substring to replace"),
            ToolParam("new_text", "string", "Replacement text"),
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
        content = await asyncio.to_thread(p.read_text, encoding="utf-8")
        old_text = arguments["old_text"]
        if old_text not in content:
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="execution_error", message="Target substring 'old_text' not found in file."),
            )
        updated = content.replace(old_text, arguments["new_text"], 1)
        await asyncio.to_thread(p.write_text, updated, encoding="utf-8")
        return ToolResult(
            tool_name=self.spec.name,
            ok=True,
            data={"path": str(p.resolve()), "replacements": 1},
        )


class RenameFileTool(BaseTool):
    spec = ToolSpec(
        name="rename_file",
        description="Rename or move a file within allowed directories.",
        category="files",
        permission_level=PermissionLevel.LEVEL_3_MUTATING,
        params=(
            ToolParam("source_path", "string", "Current file path"),
            ToolParam("dest_path", "string", "New file path"),
        ),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        src = Path(arguments["source_path"]).expanduser()
        dst = Path(arguments["dest_path"]).expanduser()
        if not src.exists():
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="not_found", message=f"Source path not found: '{src}'"),
            )
        dst.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(src.rename, dst)
        return ToolResult(
            tool_name=self.spec.name,
            ok=True,
            data={"source_path": str(src), "dest_path": str(dst.resolve())},
        )


class DeleteFileTool(BaseTool):
    spec = ToolSpec(
        name="delete_file",
        description="Permanently delete a file (Level 4 high-impact — always requires explicit user approval).",
        category="files",
        permission_level=PermissionLevel.LEVEL_4_HIGH_IMPACT,
        params=(ToolParam("path", "string", "Path to the file to delete"),),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        p = Path(arguments["path"]).expanduser()
        if not p.exists() or not p.is_file():
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="not_found", message=f"File not found: '{p}'"),
            )
        resolved = str(p.resolve())
        await asyncio.to_thread(p.unlink)
        return ToolResult(
            tool_name=self.spec.name,
            ok=True,
            data={"deleted_path": resolved},
        )
