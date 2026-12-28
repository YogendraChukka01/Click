"""Tests for Jothi 2.0 Tool Registry, ToolExecutor, File/Developer/System tools, and legacy compat."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from jothi.safety.approval import ApprovalManager, ApprovalRequest, ApprovalResponse
from jothi.safety.audit import AuditLogger
from jothi.safety.permissions import PermissionLevel, PermissionManager
from jothi.tools import create_default_registry
from jothi.tools.executor import ToolExecutor
from jothi.tools.legacy import SYSTEM_PROMPT, dispatch_tool


class TestToolsAndExecutor(unittest.IsolatedAsyncioTestCase):
    async def test_file_tools_write_read_search_and_delete_with_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = create_default_registry()
            pm = PermissionManager(policy="balanced", allowed_directories=[tmp])

            approvals_seen: list[str] = []

            async def approve_all(req: ApprovalRequest) -> ApprovalResponse:
                approvals_seen.append(req.tool_name)
                return ApprovalResponse(request_id=req.request_id, approved=True)

            am = ApprovalManager(handler=approve_all)
            audit = AuditLogger()
            executor = ToolExecutor(registry=registry, permissions=pm, approvals=am, audit=audit)

            target = Path(tmp) / "hello.txt"

            # Write (Level 3 -> requires approval in balanced mode)
            w_res = await executor.execute("write_file", {"path": str(target), "content": "Jothi 2.0 works!"})
            self.assertTrue(w_res.ok, w_res.error)
            self.assertIn("write_file", approvals_seen)

            # Read (Level 1 -> auto-allowed)
            r_res = await executor.execute("read_file", {"path": str(target)})
            self.assertTrue(r_res.ok, r_res.error)
            self.assertIn("Jothi 2.0 works!", r_res.data["content"])

            # Search code (Level 1 -> auto-allowed)
            s_res = await executor.execute("search_code", {"directory": tmp, "query": "Jothi 2.0"})
            self.assertTrue(s_res.ok, s_res.error)
            self.assertGreaterEqual(s_res.data["count"], 1)

            # Delete (Level 4 -> always requires approval)
            d_res = await executor.execute("delete_file", {"path": str(target)})
            self.assertTrue(d_res.ok, d_res.error)
            self.assertIn("delete_file", approvals_seen)
            self.assertFalse(target.exists())

    async def test_file_outside_allowed_directory_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = create_default_registry()
            pm = PermissionManager(policy="permissive", allowed_directories=[tmp])
            executor = ToolExecutor(registry=registry, permissions=pm)

            res = await executor.execute("read_file", {"path": "C:/Windows/win.ini"})
            self.assertFalse(res.ok)
            self.assertIsNotNone(res.error)

    async def test_restricted_command_tool_blocks_unsafe_shell(self) -> None:
        registry = create_default_registry()
        pm = PermissionManager(policy="permissive")
        executor = ToolExecutor(registry=registry, permissions=pm)

        bad_res = await executor.execute("run_restricted_command", {"command": "echo hi && del /f foo"})
        self.assertFalse(bad_res.ok)

    def test_legacy_exports_preserved(self) -> None:
        self.assertIn("Jothi", SYSTEM_PROMPT)
        # Unknown tool returns clean error dict
        class DummyCtrl:
            pass

        out = dispatch_tool(DummyCtrl(), "nonexistent_tool", {})
        self.assertFalse(out["ok"])


if __name__ == "__main__":
    unittest.main()
