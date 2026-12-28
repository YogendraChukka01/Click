"""AgentRuntime — core lifecycle engine for Tara (v2.0).

Executes the full task lifecycle:
IDLE -> UNDERSTANDING -> PLANNING -> [AWAITING_APPROVAL] -> EXECUTING -> VERIFYING -> COMPLETED
with safe failure, retry, pause/resume, cancellation, SQLite persistence, and memory integration.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Callable

from jothi.intelligence.base import Message, ProviderCancelledError, ProviderError
from jothi.intelligence.manager import IntelligenceManager
from jothi.memory.manager import MemoryManager
from jothi.perception.analyzer import ScreenPerception
from jothi.runtime.cancellation import CancellationManager, CancellationToken
from jothi.runtime.metrics import MetricsCollector
from jothi.runtime.persistence import TaskStateStore
from jothi.runtime.planner import TaskPlanner
from jothi.runtime.state import PlanStep, TaskPlan, TaskRecord, TaskState
from jothi.runtime.verifier import VerificationEngine, VerificationStatus
from jothi.safety.permissions import PermissionDecision
from jothi.tools.executor import ToolExecutor
from jothi.tools.legacy import SYSTEM_PROMPT

EventCallback = Callable[[str, dict[str, Any]], None]

_STOP_PHRASES = frozenset({"stop", "stop!", "halt", "cancel", "abort", "pause"})
_SCREEN_QUESTION_HINTS = (
    "what is on my screen",
    "what's on my screen",
    "what is currently open on my screen",
    "what's currently open on my screen",
    "look at my screen",
    "see my screen",
    "describe my screen",
)


class AgentRuntime:
    """Orchestrates understanding, planning, safe tool execution, verification, and memory."""

    def __init__(
        self,
        *,
        intelligence: IntelligenceManager,
        executor: ToolExecutor,
        memory: MemoryManager | None = None,
        task_store: TaskStateStore | None = None,
        perception: ScreenPerception | None = None,
        verifier: VerificationEngine | None = None,
        metrics: MetricsCollector | None = None,
        on_event: EventCallback | None = None,
    ) -> None:
        self.intelligence = intelligence
        self.executor = executor
        self.memory = memory or MemoryManager(":memory:")
        self.task_store = task_store or TaskStateStore(":memory:")
        self.perception = perception or ScreenPerception()
        self.verifier = verifier or VerificationEngine()
        self.metrics = metrics or MetricsCollector()
        self.planner = TaskPlanner(intelligence=intelligence, registry=executor.registry)
        self.cancellation = CancellationManager()
        self._on_event = on_event

        self._active_task: TaskRecord | None = None
        self._paused = False
        self._resume_event = asyncio.Event()
        self._resume_event.set()
        self._conversation_id = self.memory.conversations.create_conversation(title="Tara Session")
        self._conversation_history: list[Message] = []

    @property
    def active_task(self) -> TaskRecord | None:
        return self._active_task

    @property
    def is_paused(self) -> bool:
        return self._paused

    def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self._on_event is not None:
            try:
                self._on_event(event_type, payload)
            except Exception:
                pass

    def _transition(self, record: TaskRecord, new_state: TaskState, reason: str = "") -> None:
        record.transition(new_state, reason=reason)
        self.task_store.save(record)
        self._emit(
            "task_state_changed",
            {
                "task_id": record.task_id,
                "state": record.state.value,
                "goal": record.goal,
                "reason": reason,
                "plan": record.plan.to_dict() if record.plan else None,
            },
        )

    def pause(self) -> None:
        self._paused = True
        self._resume_event.clear()
        self.executor.permissions.paused = True
        if self._active_task and not self._active_task.is_terminal:
            if self._active_task.state in (TaskState.EXECUTING, TaskState.PLANNING, TaskState.AWAITING_APPROVAL, TaskState.RETRYING, TaskState.VERIFYING):
                self._transition(self._active_task, TaskState.PAUSED, reason="Paused by user")

    def resume(self) -> None:
        self._paused = False
        self.executor.permissions.paused = False
        if self._active_task and self._active_task.state == TaskState.PAUSED:
            self._transition(self._active_task, TaskState.EXECUTING, reason="Resumed by user")
        self._resume_event.set()

    def stop_all(self, reason: str = "User requested immediate stop.") -> int:
        """Immediately cancel any active task and stop tool execution."""
        count = self.cancellation.cancel_all(reason=reason)
        self._resume_event.set()
        if self._active_task and not self._active_task.is_terminal:
            self._transition(self._active_task, TaskState.CANCELLED, reason=reason)
        self._emit("interrupted", {"reason": reason, "cancelled_count": count})
        return count

    def list_recoverable_tasks(self) -> list[TaskRecord]:
        return self.task_store.list_recoverable_tasks()

    async def handle_user_input(
        self,
        user_text: str,
        *,
        predefined_plan: TaskPlan | None = None,
        stream_callback: Callable[[str], None] | None = None,
    ) -> TaskRecord:
        """Process a natural-language user instruction through the complete agent lifecycle."""
        clean = (user_text or "").strip()
        if not clean:
            rec = TaskRecord(goal="", state=TaskState.IDLE)
            return rec

        # Immediate interruption command ("Stop")
        if clean.lower() in _STOP_PHRASES:
            self.stop_all("Stopped immediately at user's request.")
            rec = TaskRecord(goal=clean)
            self._transition(rec, TaskState.CANCELLED, reason="Stopped immediately at user's request.")
            rec.response_text = "Stopped immediately. You have full control."
            self.task_store.save(rec)
            return rec

        record = TaskRecord(goal=clean)
        self._active_task = record
        token = self.cancellation.create(record.task_id)
        self.metrics.record_task_started()
        self.memory.conversations.append_message(self._conversation_id, "user", clean)
        self._conversation_history.append(Message(role="user", content=clean))

        try:
            self._transition(record, TaskState.UNDERSTANDING)

            # Fast path for direct screen-understanding questions ("What is currently open on my screen?")
            if predefined_plan is None and any(h in clean.lower() for h in _SCREEN_QUESTION_HINTS):
                answer, _obs = await self.perception.describe_screen(
                    self.intelligence,
                    question=clean,
                    cancel_event=token.event,
                )
                record.response_text = answer
                self._transition(record, TaskState.COMPLETED)
                self._finalize_memory(record)
                return record

            # Planning phase
            self._transition(record, TaskState.PLANNING)
            if predefined_plan is not None:
                plan = predefined_plan
            else:
                mem_hits = self.memory.search_memory(clean, limit=5)
                ctx_notes = "\n".join(h.content for h in mem_hits)
                plan = await self.planner.create_plan(clean, context_notes=ctx_notes, cancel_event=token.event)
            record.plan = plan
            self.task_store.save(record)
            self._emit("plan_created", {"task_id": record.task_id, "plan": plan.to_dict()})

            # Conversational-only turn (no tools required)
            if not plan.requires_tools or not plan.steps:
                reply = await self._generate_conversational_reply(
                    clean,
                    token=token,
                    stream_callback=stream_callback,
                )
                record.response_text = reply
                self._transition(record, TaskState.COMPLETED)
                self._finalize_memory(record)
                return record

            # Execute planned steps sequentially with verification & retry
            await self._execute_plan(record, plan, token)

            if token.is_cancelled:
                if not record.is_terminal:
                    self._transition(record, TaskState.CANCELLED, reason=token.reason)
                record.response_text = f"Task cancelled: {token.reason}"
                self._finalize_memory(record)
                return record

            if record.state == TaskState.FAILED:
                self._finalize_memory(record)
                return record

            # Summarize completed execution cleanly
            step_summaries = [
                f"- {s.step_id} ({s.tool_name or 'step'}): {s.status} — {s.result_summary}"
                for s in plan.steps
            ]
            record.response_text = f"Completed: {plan.summary}\n" + "\n".join(step_summaries)
            self._transition(record, TaskState.COMPLETED)
            self._finalize_memory(record)
            return record

        except ProviderCancelledError as exc:
            if not record.is_terminal:
                self._transition(record, TaskState.CANCELLED, reason=str(exc))
            record.response_text = f"Cancelled: {exc}"
            self._finalize_memory(record)
            return record
        except ProviderError as exc:
            # Scenario G: Ollama unavailable / timeout — explain clearly, never pretend success, preserve state
            err_msg = str(exc)
            if not record.is_terminal:
                self._transition(record, TaskState.FAILED, reason=err_msg)
            record.response_text = (
                f"I could not complete this request because the model provider encountered an error: {err_msg}"
            )
            self._finalize_memory(record)
            return record
        except Exception as exc:
            err_msg = str(exc)
            if not record.is_terminal:
                self._transition(record, TaskState.FAILED, reason=err_msg)
            record.response_text = f"Task failed: {err_msg}"
            self._finalize_memory(record)
            return record
        finally:
            self.cancellation.release(record.task_id)
            self.metrics.record_task_finished(record.state.value)
            if self._active_task and self._active_task.task_id == record.task_id:
                self._active_task = None

    async def _execute_plan(self, record: TaskRecord, plan: TaskPlan, token: CancellationToken) -> None:
        completed_ids: set[str] = set()

        for idx, step in enumerate(plan.steps):
            record.current_step_index = idx
            if token.is_cancelled:
                step.status = "cancelled"
                self._transition(record, TaskState.CANCELLED, reason=token.reason)
                return

            # Wait if paused
            if self._paused:
                await self._resume_event.wait()
                if token.is_cancelled:
                    step.status = "cancelled"
                    self._transition(record, TaskState.CANCELLED, reason=token.reason)
                    return

            # Check step dependencies
            unmet = [dep for dep in step.depends_on if dep not in completed_ids]
            if unmet:
                step.status = "failed"
                step.error_detail = f"Unmet dependencies: {', '.join(unmet)}"
                self._transition(record, TaskState.FAILED, reason=step.error_detail)
                record.response_text = f"Stopped at {step.step_id}: {step.error_detail}"
                return

            # Check if approval will be needed so TaskState accurately reflects AWAITING_APPROVAL
            tool_obj = self.executor.registry.get(step.tool_name)
            if tool_obj is not None:
                eval_preview = self.executor.permissions.evaluate(
                    tool_name=tool_obj.spec.name,
                    level=tool_obj.spec.permission_level,
                    arguments=step.arguments,
                    is_visual_overlay=tool_obj.spec.is_visual_overlay,
                    requires_desktop_control=tool_obj.spec.requires_desktop_control,
                )
                if eval_preview.decision == PermissionDecision.REQUIRE_APPROVAL:
                    self._transition(record, TaskState.AWAITING_APPROVAL, reason=eval_preview.reason)

            # Execute with safe bounded retry loop
            max_attempts = 1 + max(0, step.max_retries)
            step_succeeded = False

            for attempt in range(1, max_attempts + 1):
                if token.is_cancelled:
                    step.status = "cancelled"
                    self._transition(record, TaskState.CANCELLED, reason=token.reason)
                    return

                step.attempts = attempt
                step.status = "running"
                if record.state != TaskState.EXECUTING:
                    self._transition(record, TaskState.EXECUTING)

                self._emit(
                    "step_started",
                    {"task_id": record.task_id, "step": step.to_dict()},
                )
                res = await self.executor.execute(
                    step.tool_name,
                    step.arguments,
                    task_id=record.task_id,
                    cancel_event=token.event,
                )
                self.metrics.record_tool_call(res.duration_ms)

                # Track app usage in personal memory on successful app launch
                if res.ok and step.tool_name == "open_app" and "app_name" in step.arguments:
                    self.memory.record_app_usage(str(step.arguments["app_name"]))

                # Verify step outcome
                self._transition(record, TaskState.VERIFYING)
                ver = await self.verifier.verify_step(step, res)
                self.metrics.record_verification(ver.status == VerificationStatus.SUCCESS)

                if ver.status == VerificationStatus.SUCCESS:
                    step.status = "verified"
                    step.result_summary = ver.message
                    completed_ids.add(step.step_id)
                    step_succeeded = True
                    self.task_store.save(record)
                    self._emit(
                        "step_verified",
                        {"task_id": record.task_id, "step": step.to_dict(), "verification": ver.message},
                    )
                    break

                # Step did not verify cleanly
                step.error_detail = ver.message
                if ver.retry_safe and attempt < max_attempts and not token.is_cancelled:
                    self.metrics.record_retry()
                    self._transition(record, TaskState.RETRYING, reason=ver.message)
                    await asyncio.sleep(0.15 * attempt)
                    continue

                step.status = "failed"
                self._transition(record, TaskState.FAILED, reason=ver.message)
                record.response_text = (
                    f"Step '{step.step_id}' ({step.tool_name}) failed: {ver.message}"
                )
                self._emit(
                    "step_failed",
                    {"task_id": record.task_id, "step": step.to_dict(), "error": ver.message},
                )
                return

            if not step_succeeded:
                return

    async def _generate_conversational_reply(
        self,
        user_text: str,
        *,
        token: CancellationToken,
        stream_callback: Callable[[str], None] | None = None,
    ) -> str:
        prefs = self.memory.preferences.as_dict()
        hits = [h.content for h in self.memory.search_memory(user_text, limit=6)]
        snapshot = self.intelligence.context.build_messages(
            base_system_prompt=SYSTEM_PROMPT,
            conversation=self._conversation_history,
            user_preferences=prefs,
            relevant_memories=hits,
            extra_instructions=self.intelligence.config.system_prompt_extra,
        )

        t0 = time.monotonic()
        if stream_callback is not None:
            chunks: list[str] = []
            first_token_ms: float | None = None
            async for chunk in self.intelligence.stream(snapshot.messages, cancel_event=token.event):
                if chunk.content_delta:
                    if first_token_ms is None:
                        first_token_ms = (time.monotonic() - t0) * 1000.0
                    chunks.append(chunk.content_delta)
                    stream_callback(chunk.content_delta)
            total_ms = (time.monotonic() - t0) * 1000.0
            self.metrics.record_model_call(total_ms, first_token_ms=first_token_ms)
            return "".join(chunks).strip()

        resp = await self.intelligence.generate(snapshot.messages, cancel_event=token.event)
        self.metrics.record_model_call(resp.latency_ms, first_token_ms=resp.first_token_ms)
        return resp.content.strip()

    def _finalize_memory(self, record: TaskRecord) -> None:
        if record.response_text:
            self.memory.conversations.append_message(self._conversation_id, "assistant", record.response_text)
            self._conversation_history.append(Message(role="assistant", content=record.response_text))
        self.memory.record_task_outcome(
            task_id=record.task_id,
            goal=record.goal,
            final_state=record.state.value,
            summary=record.response_text[:300] or record.error_message[:300],
        )
        self.task_store.save(record)
