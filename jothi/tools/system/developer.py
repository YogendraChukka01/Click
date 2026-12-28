"""Developer skills: source code search and automated test execution."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path
from typing import Any

from jothi.safety.permissions import PermissionLevel
from jothi.tools.schemas import BaseTool, ToolError, ToolParam, ToolResult, ToolSpec


class SearchCodeTool(BaseTool):
    spec = ToolSpec(
        name="search_code",
        description="Search for a text pattern across source files in an allowed project directory.",
        category="developer",
        permission_level=PermissionLevel.LEVEL_1_READ_ONLY,
        params=(
            ToolParam("directory", "string", "Project directory to search"),
            ToolParam("query", "string", "Case-insensitive substring to search for"),
            ToolParam("extensions", "array", "Optional file extensions filter e.g. ['.py', '.md']", required=False, items_type="string"),
            ToolParam("limit", "integer", "Maximum matching lines to return", required=False, default=40),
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
        query_l = str(arguments["query"]).lower()
        exts = {str(e).lower() for e in (arguments.get("extensions") or []) if e}
        limit = max(1, min(200, int(arguments.get("limit", 40))))

        def _scan() -> list[dict[str, Any]]:
            hits: list[dict[str, Any]] = []
            for p in root.rglob("*"):
                if cancel_event is not None and cancel_event.is_set():
                    break
                if not p.is_file():
                    continue
                if any(part.startswith(".") or part in ("__pycache__", "node_modules", ".venv") for part in p.parts):
                    continue
                if exts and p.suffix.lower() not in exts:
                    continue
                if p.stat().st_size > 512_000:
                    continue
                try:
                    lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
                except OSError:
                    continue
                for idx, line in enumerate(lines, start=1):
                    if query_l in line.lower():
                        hits.append({"file": str(p.relative_to(root)), "line": idx, "text": line.strip()[:180]})
                        if len(hits) >= limit:
                            return hits
            return hits

        matches = await asyncio.to_thread(_scan)
        return ToolResult(
            tool_name=self.spec.name,
            ok=True,
            data={"directory": str(root.resolve()), "query": arguments["query"], "matches": matches, "count": len(matches)},
        )


class RunTestsTool(BaseTool):
    spec = ToolSpec(
        name="run_tests",
        description="Run Python unittest suite inside an allowed project directory.",
        category="developer",
        permission_level=PermissionLevel.LEVEL_2_REVERSIBLE,
        timeout_sec=60.0,
        params=(
            ToolParam("directory", "string", "Project root directory"),
            ToolParam("start_dir", "string", "Tests subdirectory", required=False, default="tests"),
            ToolParam("pattern", "string", "Test filename glob", required=False, default="test_*.py"),
        ),
    )

    async def run(self, arguments: dict[str, Any], cancel_event: asyncio.Event | None = None) -> ToolResult:
        root = Path(arguments["directory"]).expanduser().resolve()
        if not root.exists() or not root.is_dir():
            return ToolResult(
                tool_name=self.spec.name,
                ok=False,
                error=ToolError(code="not_found", message=f"Directory not found: '{root}'"),
            )
        start_dir = str(arguments.get("start_dir", "tests"))
        pattern = str(arguments.get("pattern", "test_*.py"))

        def _run() -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", start_dir, "-p", pattern, "-v"],
                cwd=str(root),
                shell=False,
                capture_output=True,
                text=True,
                timeout=55,
            )

        proc = await asyncio.to_thread(_run)
        ok = proc.returncode == 0
        return ToolResult(
            tool_name=self.spec.name,
            ok=ok,
            data={
                "returncode": proc.returncode,
                "stdout": (proc.stdout or "")[-6000:],
                "stderr": (proc.stderr or "")[-6000:],
            },
            error=None if ok else ToolError(code="execution_error", message="One or more tests failed."),
        )
