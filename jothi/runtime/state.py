"""Typed TaskState lifecycle, transition validation, PlanStep, TaskPlan, and TaskRecord."""

from __future__ import annotations

import datetime
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from jothi.safety.permissions import PermissionLevel


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class TaskState(str, Enum):
    """Explicit lifecycle states for a Jothi 2.0 task."""

    IDLE = "idle"
    UNDERSTANDING = "understanding"
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    RETRYING = "retrying"
    NEEDS_USER_INPUT = "needs_user_input"
    PAUSED = "paused"
    CANCELLED = "cancelled"
    FAILED = "failed"


class InvalidStateTransitionError(ValueError):
    """Raised when attempting an illegal TaskState transition."""


VALID_TRANSITIONS: dict[TaskState, frozenset[TaskState]] = {
    TaskState.IDLE: frozenset({TaskState.UNDERSTANDING, TaskState.CANCELLED}),
    TaskState.UNDERSTANDING: frozenset(
        {TaskState.PLANNING, TaskState.COMPLETED, TaskState.NEEDS_USER_INPUT, TaskState.CANCELLED, TaskState.FAILED}
    ),
    TaskState.PLANNING: frozenset(
        {
            TaskState.AWAITING_APPROVAL,
            TaskState.EXECUTING,
            TaskState.COMPLETED,
            TaskState.NEEDS_USER_INPUT,
            TaskState.CANCELLED,
            TaskState.FAILED,
        }
    ),
    TaskState.AWAITING_APPROVAL: frozenset(
        {TaskState.EXECUTING, TaskState.PAUSED, TaskState.CANCELLED, TaskState.FAILED, TaskState.NEEDS_USER_INPUT}
    ),
    TaskState.EXECUTING: frozenset(
        {
            TaskState.VERIFYING,
            TaskState.AWAITING_APPROVAL,
            TaskState.RETRYING,
            TaskState.NEEDS_USER_INPUT,
            TaskState.PAUSED,
            TaskState.CANCELLED,
            TaskState.FAILED,
            TaskState.COMPLETED,
        }
    ),
    TaskState.VERIFYING: frozenset(
        {
            TaskState.EXECUTING,
            TaskState.COMPLETED,
            TaskState.RETRYING,
            TaskState.NEEDS_USER_INPUT,
            TaskState.PAUSED,
            TaskState.CANCELLED,
            TaskState.FAILED,
        }
    ),
    TaskState.RETRYING: frozenset(
        {TaskState.EXECUTING, TaskState.PAUSED, TaskState.CANCELLED, TaskState.FAILED, TaskState.NEEDS_USER_INPUT}
    ),
    TaskState.PAUSED: frozenset(
        {TaskState.EXECUTING, TaskState.PLANNING, TaskState.AWAITING_APPROVAL, TaskState.CANCELLED, TaskState.FAILED}
    ),
    TaskState.NEEDS_USER_INPUT: frozenset(
        {TaskState.UNDERSTANDING, TaskState.PLANNING, TaskState.EXECUTING, TaskState.CANCELLED, TaskState.FAILED}
    ),
    TaskState.COMPLETED: frozenset({TaskState.IDLE}),
    TaskState.CANCELLED: frozenset({TaskState.IDLE}),
    TaskState.FAILED: frozenset({TaskState.IDLE, TaskState.RETRYING}),
}

TERMINAL_STATES = frozenset({TaskState.COMPLETED, TaskState.CANCELLED, TaskState.FAILED})


@dataclass
class PlanStep:
    """A single structured action step within a TaskPlan."""

    step_id: str
    description: str
    tool_name: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    risk_level: int = int(PermissionLevel.LEVEL_1_READ_ONLY)
    verification_criteria: str = ""
    status: str = "pending"  # pending | running | verified | failed | skipped | cancelled
    attempts: int = 0
    max_retries: int = 1
    result_summary: str = ""
    error_detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PlanStep":
        return cls(
            step_id=str(data.get("step_id", "")),
            description=str(data.get("description", "")),
            tool_name=str(data.get("tool_name", "")),
            arguments=dict(data.get("arguments") or {}),
            depends_on=list(data.get("depends_on") or []),
            risk_level=int(data.get("risk_level", 1)),
            verification_criteria=str(data.get("verification_criteria", "")),
            status=str(data.get("status", "pending")),
            attempts=int(data.get("attempts", 0)),
            max_retries=int(data.get("max_retries", 1)),
            result_summary=str(data.get("result_summary", "")),
            error_detail=str(data.get("error_detail", "")),
        )


@dataclass
class TaskPlan:
    """Structured multi-step execution plan for a natural-language goal."""

    goal: str
    steps: list[PlanStep] = field(default_factory=list)
    summary: str = ""
    requires_tools: bool = False

    @property
    def max_risk_level(self) -> int:
        if not self.steps:
            return int(PermissionLevel.LEVEL_1_READ_ONLY)
        return max(s.risk_level for s in self.steps)

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "summary": self.summary,
            "requires_tools": self.requires_tools,
            "steps": [s.to_dict() for s in self.steps],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskPlan":
        return cls(
            goal=str(data.get("goal", "")),
            summary=str(data.get("summary", "")),
            requires_tools=bool(data.get("requires_tools", False)),
            steps=[PlanStep.from_dict(s) for s in (data.get("steps") or [])],
        )


@dataclass
class TaskRecord:
    """Persistent state container for a single agent task."""

    task_id: str = field(default_factory=lambda: str(uuid.uuid4())[:12])
    goal: str = ""
    state: TaskState = TaskState.IDLE
    plan: TaskPlan | None = None
    current_step_index: int = 0
    response_text: str = ""
    error_message: str = ""
    created_at: str = field(default_factory=_utc_now)
    updated_at: str = field(default_factory=_utc_now)
    state_history: list[str] = field(default_factory=lambda: [TaskState.IDLE.value])

    def transition(self, new_state: TaskState, reason: str = "") -> None:
        if new_state == self.state:
            return
        allowed = VALID_TRANSITIONS.get(self.state, frozenset())
        if new_state not in allowed:
            raise InvalidStateTransitionError(
                f"Illegal transition from '{self.state.value}' to '{new_state.value}'."
            )
        self.state = new_state
        self.updated_at = _utc_now()
        self.state_history.append(new_state.value)
        if reason and new_state in (TaskState.FAILED, TaskState.CANCELLED, TaskState.NEEDS_USER_INPUT):
            self.error_message = reason

    @property
    def is_terminal(self) -> bool:
        return self.state in TERMINAL_STATES

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "goal": self.goal,
            "state": self.state.value,
            "plan": self.plan.to_dict() if self.plan else None,
            "current_step_index": self.current_step_index,
            "response_text": self.response_text,
            "error_message": self.error_message,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "state_history": list(self.state_history),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskRecord":
        plan_raw = data.get("plan")
        return cls(
            task_id=str(data["task_id"]),
            goal=str(data.get("goal", "")),
            state=TaskState(str(data.get("state", "idle"))),
            plan=TaskPlan.from_dict(plan_raw) if isinstance(plan_raw, dict) else None,
            current_step_index=int(data.get("current_step_index", 0)),
            response_text=str(data.get("response_text", "")),
            error_message=str(data.get("error_message", "")),
            created_at=str(data.get("created_at", _utc_now())),
            updated_at=str(data.get("updated_at", _utc_now())),
            state_history=list(data.get("state_history") or [TaskState.IDLE.value]),
        )
