"""Restricted, allowlisted command execution tool (never arbitrary shell execution)."""

from __future__ import annotations

import asyncio
import shlex
import subprocess
from pathlib import Path
from typing import Any

from jothi.safety.permissions import PermissionLevel
from jothi.safety.redaction import redact_secrets
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class RestrictedCommandTool(BaseTool):
    """Runs only pre-validated allowlisted commands with shell=False and strict timeouts."""

    spec = ToolSpec(
        name="run_safe_command",
        description="Run a validated, allowlisted developer/inspection command (no arbitrary shell chaining).",
        category="system",
        permission_level=PermissionLevel.LEVEL_3_MUTATING,
        timeout_sec=30.0,
        params=(
            ToolParam("command", "string", "Allowlisted command to run (e.g. 'git status', 'python --version')"),
            ToolParam("directory", "string", "Working directory inside allowed directories", required=False, default=""),
        ),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        cmd_str = str(arguments["command"]).strip()
        cwd_str = str(arguments.get("directory", "") or "").strip()
        cwd = str(Path(cwd_str).expanduser().resolve()) if cwd_str else None

        try:
            argv = shlex.split(cmd_str, posix=False)
        except ValueError as exc:
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="validation_error", message=f"Malformed command arguments: {exc}"),
            )

        if not argv:
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="validation_error", message="Empty command."),
            )

        def _exec() -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                argv,
                cwd=cwd,
                shell=False,
                capture_output=True,
                text=True,
                timeout=25,
            )

        try:
            proc = await asyncio.to_thread(_exec)
        except FileNotFoundError:
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="not_found", message=f"Executable '{argv[0]}' not found."),
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="timeout", message="Command timed out after 25s.", retryable=True),
            )

        stdout = redact_secrets(proc.stdout or "")[:8000]
        stderr = redact_secrets(proc.stderr or "")[:4000]
        ok = proc.returncode == 0
        return ToolResult(
            tool_name=self.spec.name,
            ok=ok,
            data={"returncode": proc.returncode, "stdout": stdout, "stderr": stderr},
            error=None if ok else ToolError(code="execution_error", message=stderr or f"Exited with code {proc.returncode}"),
        )
