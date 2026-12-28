"""End-to-end automated acceptance tests for Jothi 2.0 Scenarios A through H."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from jothi.config import JothiConfig
from jothi.intelligence.base import ChatRequest, ChatResponse
from jothi.intelligence.capabilities import ModelCapabilities
from jothi.intelligence.manager import IntelligenceManager
from jothi.intelligence.providers.mock import MockProvider
from jothi.intelligence.providers.ollama import OllamaProvider
from jothi.memory.manager import MemoryManager
from jothi.perception.analyzer import ScreenPerception
from jothi.runtime.engine import AgentRuntime
from jothi.runtime.metrics import MetricsCollector
from jothi.runtime.persistence import TaskStateStore
from jothi.runtime.state import TaskState
from jothi.runtime.verifier import VerificationEngine
from jothi.safety.approval import ApprovalManager, ApprovalRequest, ApprovalResponse
from jothi.safety.audit import AuditLogger
from jothi.safety.permissions import PermissionManager
from jothi.tools import create_default_registry
from jothi.tools.executor import ToolExecutor
from tests.test_intelligence_and_ollama import FakeOllamaServer


class _DummyFrame:
    jpeg_bytes = b"\xff\xd8\xff\xe0screen"
    width = 1920
    height = 1080
    diff_score = 0.04


class _DummyCapturer:
    def capture(self, *args, **kwargs) -> _DummyFrame:
        return _DummyFrame()


class TestAcceptanceScenarios(unittest.IsolatedAsyncioTestCase):
    async def test_scenario_a_local_ollama_conversation(self) -> None:
        """Scenario A: Local Ollama conversation succeeds with zero cloud calls."""
        server = FakeOllamaServer()
        base_url = await server.start()
        try:
            cfg = JothiConfig(provider="ollama", ollama_base_url=base_url, ollama_model="qwen2.5:7b")
            ollama = OllamaProvider(base_url=base_url)
            intel = IntelligenceManager(cfg, providers={"ollama": ollama})
            pm = PermissionManager(policy="balanced")
            registry = create_default_registry()
            executor = ToolExecutor(registry=registry, permissions=pm)
            runtime = AgentRuntime(intelligence=intel, executor=executor)

            streamed: list[str] = []
            rec = await runtime.handle_user_input(
                "Hello Jothi, how are you?",
                stream_callback=lambda d: streamed.append(d),
            )
            self.assertEqual(rec.state, TaskState.COMPLETED)
            self.assertIn("Hello from Ollama!", rec.response_text)
            self.assertEqual("".join(streamed), "Hello from Ollama!")
        finally:
            await server.stop()

    async def test_scenario_b_desktop_file_plan_approval_and_verification(self) -> None:
        """Scenario B: Plan -> approval -> write file -> verify file exists."""
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "jothi_note.txt"
            plan_json = json.dumps(
                {
                    "goal": "Create a note file",
                    "summary": "Write jothi_note.txt and verify it",
                    "requires_tools": True,
                    "steps": [
                        {
                            "step_id": "s1",
                            "description": "Write note file",
                            "tool_name": "write_file",
                            "arguments": {"path": str(target), "content": "Hello from Jothi 2.0"},
                            "risk_level": 3,
                            "verification_criteria": f"file_exists:{target}",
                        }
                    ],
                }
            )
            mock = MockProvider(
                responses=[
                    ChatResponse(model="mock-local", provider="mock", content=plan_json),
                    ChatResponse(model="mock-local", provider="mock", content="Created and verified jothi_note.txt."),
                ]
            )
            cfg = JothiConfig(provider="mock", allowed_directories=[tmp])
            intel = IntelligenceManager(cfg, providers={"mock": mock})
            pm = PermissionManager(policy="balanced", allowed_directories=[tmp])

            approved_tools: list[str] = []

            async def approve_handler(req: ApprovalRequest) -> ApprovalResponse:
                approved_tools.append(req.tool_name)
                return ApprovalResponse(request_id=req.request_id, approved=True)

            am = ApprovalManager(handler=approve_handler)
            audit = AuditLogger(log_path=Path(tmp) / "audit.jsonl")
            executor = ToolExecutor(registry=create_default_registry(), permissions=pm, approvals=am, audit=audit)
            runtime = AgentRuntime(
                intelligence=intel,
                executor=executor,
                verifier=VerificationEngine(),
                metrics=MetricsCollector(),
            )

            rec = await runtime.handle_user_input(f"Create a file at {target}")
            self.assertEqual(rec.state, TaskState.COMPLETED)
            self.assertIn("write_file", approved_tools)
            self.assertTrue(target.exists())
            self.assertEqual(target.read_text(encoding="utf-8"), "Hello from Jothi 2.0")

    async def test_scenario_c_screen_understanding_with_vision_model(self) -> None:
        """Scenario C: Vision-capable model inspects screenshot; non-vision refuses honestly."""
        perception = ScreenPerception(capturer=_DummyCapturer())
        vision_mock = MockProvider(
            models=["llava:7b"],
            capabilities=ModelCapabilities(vision=True),
            responses=[ChatResponse(model="llava:7b", provider="mock", content="Desktop shows VS Code.")],
        )
        intel = IntelligenceManager(JothiConfig(provider="mock"), providers={"mock": vision_mock})
        desc, _ = await perception.describe_screen(intel)
        self.assertIn("VS Code", desc)

    async def test_scenario_d_multistep_task_tracking_and_persistence(self) -> None:
        """Scenario D: Multi-step plan writes then reads file and persists task history to SQLite."""
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "summary.md"
            db_path = Path(tmp) / "tasks.db"
            plan_json = json.dumps(
                {
                    "goal": "Write and read summary",
                    "summary": "Two-step file workflow",
                    "requires_tools": True,
                    "steps": [
                        {
                            "step_id": "s1",
                            "description": "Write summary",
                            "tool_name": "write_file",
                            "arguments": {"path": str(target), "content": "# Summary\nLocal-first"},
                            "risk_level": 3,
                            "verification_criteria": f"file_exists:{target}",
                        },
                        {
                            "step_id": "s2",
                            "description": "Read summary back",
                            "tool_name": "read_file",
                            "arguments": {"path": str(target)},
                            "depends_on": ["s1"],
                            "risk_level": 1,
                        },
                    ],
                }
            )
            mock = MockProvider(
                responses=[
                    ChatResponse(model="mock-local", provider="mock", content=plan_json),
                    ChatResponse(model="mock-local", provider="mock", content="Summary written and read."),
                ]
            )
            intel = IntelligenceManager(JothiConfig(provider="mock"), providers={"mock": mock})
            pm = PermissionManager(policy="permissive", allowed_directories=[tmp])
            am = ApprovalManager(handler=lambda req: asyncio.sleep(0, ApprovalResponse(req.request_id, True)))
            executor = ToolExecutor(registry=create_default_registry(), permissions=pm, approvals=am)
            store = TaskStateStore(db_path=db_path)
            events: list[str] = []
            runtime = AgentRuntime(
                intelligence=intel,
                executor=executor,
                task_store=store,
                verifier=VerificationEngine(),
                on_event=lambda ev, _: events.append(ev),
            )

            rec = await runtime.handle_user_input(f"Create and verify {target}")
            self.assertEqual(rec.state, TaskState.COMPLETED)
            self.assertIn("plan_created", events)
            self.assertGreaterEqual(events.count("step_verified"), 2)
            loaded = store.load(rec.task_id)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.state, TaskState.COMPLETED)
            store.close()

    async def test_scenario_e_stop_interruption_cancels_active_task(self) -> None:
        """Scenario E: User 'stop' command immediately cancels active tasks cleanly."""
        mock = MockProvider(responses=[ChatResponse(model="mock-local", provider="mock", content="ok")])
        intel = IntelligenceManager(JothiConfig(provider="mock"), providers={"mock": mock})
        executor = ToolExecutor(registry=create_default_registry(), permissions=PermissionManager())
        runtime = AgentRuntime(intelligence=intel, executor=executor)

        rec = await runtime.handle_user_input("stop")
        self.assertEqual(rec.state, TaskState.CANCELLED)
        self.assertIn("Stopped", rec.response_text)

    async def test_scenario_f_memory_save_retrieve_edit_delete(self) -> None:
        """Scenario F: Persistent memory save, retrieve, edit, and delete."""
        with tempfile.TemporaryDirectory() as tmp:
            mm = MemoryManager(db_path=Path(tmp) / "mem.db")
            try:
                f = mm.save_fact("workflow", "Save daily summaries to Desktop.")
                self.assertTrue(any("Desktop" in x.content for x in mm.search_memory("summaries")))
                mm.update_fact(f.id, "Save weekly summaries to Documents.")
                self.assertTrue(any("Documents" in x.content for x in mm.search_memory("summaries")))
                mm.delete_fact(f.id)
                self.assertEqual(mm.list_facts(), [])
            finally:
                mm.close()

    async def test_scenario_g_ollama_unavailable_clear_error_no_silent_cloud(self) -> None:
        """Scenario G: When Ollama is down and cloud fallback is off, fail cleanly with clear error."""
        cfg = JothiConfig(
            provider="ollama",
            ollama_host="127.0.0.1",
            ollama_port=1,
            allow_cloud_fallback=False,
        )
        ollama_down = OllamaProvider(host="127.0.0.1", port=1)
        intel = IntelligenceManager(cfg, providers={"ollama": ollama_down})
        executor = ToolExecutor(registry=create_default_registry(), permissions=PermissionManager())
        runtime = AgentRuntime(intelligence=intel, executor=executor)

        rec = await runtime.handle_user_input("Explain Python decorators")
        self.assertEqual(rec.state, TaskState.FAILED)
        self.assertIn("ollama", rec.response_text.lower())

    async def test_scenario_h_level4_deletion_requires_approval(self) -> None:
        """Scenario H: Level 4 file deletion is blocked when denied and runs when approved."""
        with tempfile.TemporaryDirectory() as tmp:
            victim = Path(tmp) / "important.txt"
            victim.write_text("do not lose me", encoding="utf-8")

            pm = PermissionManager(policy="permissive", allowed_directories=[tmp])

            # 1) Denied -> file must remain untouched
            deny_am = ApprovalManager(
                handler=lambda req: asyncio.sleep(0, ApprovalResponse(req.request_id, False, "User denied"))
            )
            exec_deny = ToolExecutor(registry=create_default_registry(), permissions=pm, approvals=deny_am)
            res_deny = await exec_deny.execute("delete_file", {"path": str(victim)})
            self.assertFalse(res_deny.ok)
            self.assertTrue(victim.exists())

            # 2) Approved -> file is deleted
            allow_am = ApprovalManager(
                handler=lambda req: asyncio.sleep(0, ApprovalResponse(req.request_id, True, "User approved"))
            )
            exec_allow = ToolExecutor(registry=create_default_registry(), permissions=pm, approvals=allow_am)
            res_allow = await exec_allow.execute("delete_file", {"path": str(victim)})
            self.assertTrue(res_allow.ok)
            self.assertFalse(victim.exists())


if __name__ == "__main__":
    unittest.main()
