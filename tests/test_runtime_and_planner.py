"""Tests for Jothi 2.0 Agent Runtime: state lifecycle, persistence, planner, verifier, metrics."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from jothi.config import JothiConfig
from jothi.intelligence.base import ChatResponse
from jothi.intelligence.manager import IntelligenceManager
from jothi.intelligence.providers.mock import MockProvider
from jothi.runtime.cancellation import CancellationManager
from jothi.runtime.metrics import MetricsCollector
from jothi.runtime.persistence import TaskStateStore
from jothi.runtime.planner import TaskPlanner
from jothi.runtime.state import InvalidStateTransitionError, PlanStep, TaskPlan, TaskRecord, TaskState
from jothi.runtime.verifier import VerificationEngine, VerificationStatus
from jothi.tools import create_default_registry
from jothi.tools.schemas import ToolResult


class TestRuntimeAndPlanner(unittest.IsolatedAsyncioTestCase):
    def test_task_lifecycle_valid_and_invalid_transitions(self) -> None:
        rec = TaskRecord(goal="Test goal")
        self.assertEqual(rec.state, TaskState.IDLE)
        rec.transition(TaskState.UNDERSTANDING)
        rec.transition(TaskState.PLANNING)
        rec.transition(TaskState.EXECUTING)
        rec.transition(TaskState.VERIFYING)
        rec.transition(TaskState.COMPLETED)
        self.assertEqual(rec.state, TaskState.COMPLETED)

        # Completed is terminal; transitioning out must fail
        with self.assertRaises(InvalidStateTransitionError):
            rec.transition(TaskState.EXECUTING)

    def test_sqlite_task_persistence_and_restart_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "tasks.db"
            store = TaskStateStore(db_path=db_path)
            rec = TaskRecord(goal="Create summary on Desktop")
            rec.transition(TaskState.UNDERSTANDING)
            rec.transition(TaskState.PLANNING)
            rec.plan = TaskPlan(
                goal=rec.goal,
                steps=[PlanStep(step_id="s1", description="Write summary", tool_name="write_file")],
                requires_tools=True,
            )
            rec.transition(TaskState.EXECUTING)
            store.save(rec)
            store.close()

            # Simulate app restart with a fresh TaskStateStore
            reopened = TaskStateStore(db_path=db_path)
            recoverable = reopened.list_recoverable_tasks()
            self.assertEqual(len(recoverable), 1)
            self.assertEqual(recoverable[0].task_id, rec.task_id)
            self.assertEqual(recoverable[0].state, TaskState.EXECUTING)
            self.assertIsNotNone(recoverable[0].plan)
            self.assertEqual(recoverable[0].plan.steps[0].tool_name, "write_file")
            reopened.close()

    async def test_task_planner_parses_structured_json_plan(self) -> None:
        plan_json = (
            '{"goal": "Save notes", "summary": "Write a note file", "requires_tools": true, '
            '"steps": [{"step_id": "step_1", "description": "Write notes.txt", '
            '"tool_name": "write_file", "arguments": {"path": "notes.txt", "content": "hi"}, '
            '"risk_level": 3, "verification_criteria": "file_exists:notes.txt"}]}'
        )
        mock = MockProvider(responses=[ChatResponse(model="mock-local", provider="mock", content=plan_json)])
        cfg = JothiConfig(provider="mock")
        intel = IntelligenceManager(cfg, providers={"mock": mock})
        registry = create_default_registry()
        planner = TaskPlanner(intelligence=intel, registry=registry)

        plan = await planner.create_plan("Save notes")
        self.assertTrue(plan.requires_tools)
        self.assertEqual(len(plan.steps), 1)
        self.assertEqual(plan.steps[0].tool_name, "write_file")
        self.assertEqual(plan.steps[0].risk_level, 3)

    async def test_verification_engine_checks_file_existence_and_content(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "summary.txt"
            target.write_text("Ollama local-first summary", encoding="utf-8")

            verifier = VerificationEngine()
            step = PlanStep(
                step_id="s1",
                description="Write summary",
                tool_name="write_file",
                arguments={"path": str(target)},
                verification_criteria=f"file_exists:{target}",
            )
            ok_res = await verifier.verify_step(
                step,
                ToolResult(tool_name="write_file", ok=True, data={"path": str(target)}),
            )
            self.assertEqual(ok_res.status, VerificationStatus.SUCCESS)

            missing_step = PlanStep(
                step_id="s2",
                description="Write missing",
                tool_name="write_file",
                arguments={"path": str(Path(tmp) / "missing.txt")},
            )
            fail_res = await verifier.verify_step(
                missing_step,
                ToolResult(tool_name="write_file", ok=True, data={"path": str(Path(tmp) / "missing.txt")}),
            )
            self.assertEqual(fail_res.status, VerificationStatus.FAILED)

    def test_cancellation_and_metrics_collector(self) -> None:
        cm = CancellationManager()
        tok = cm.create("t1")
        self.assertFalse(tok.is_cancelled)
        cm.cancel("t1", "User said stop")
        self.assertTrue(tok.is_cancelled)
        self.assertEqual(tok.reason, "User said stop")

        mc = MetricsCollector()
        mc.record_model_call(120.0, 25.0)
        mc.record_tool_call(15.0)
        mc.record_task_started()
        mc.record_task_finished("completed")
        mc.record_verification(True)
        snap = mc.snapshot()
        self.assertEqual(snap.model_requests, 1)
        self.assertEqual(snap.tasks_completed, 1)
        self.assertEqual(snap.task_completion_rate, 1.0)
        self.assertEqual(snap.verification_success_rate, 1.0)


if __name__ == "__main__":
    unittest.main()
