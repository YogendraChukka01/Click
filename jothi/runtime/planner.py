"""Structured TaskPlanner converting natural-language goals into typed TaskPlans."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from jothi.intelligence.base import Message
from jothi.intelligence.manager import IntelligenceManager
from jothi.runtime.state import PlanStep, TaskPlan
from jothi.safety.permissions import PermissionLevel
from jothi.tools.registry import ToolRegistry

_PLAN_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "requires_tools": {"type": "boolean"},
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "step_id": {"type": "string"},
                    "description": {"type": "string"},
                    "tool_name": {"type": "string"},
                    "arguments": {"type": "object"},
                    "depends_on": {"type": "array", "items": {"type": "string"}},
                    "verification_criteria": {"type": "string"},
                },
                "required": ["step_id", "description"],
            },
        },
    },
    "required": ["summary", "requires_tools", "steps"],
}


class TaskPlanner:
    """Produces a structured TaskPlan from a user goal using available tool schemas."""

    def __init__(self, intelligence: IntelligenceManager, registry: ToolRegistry) -> None:
        self.intelligence = intelligence
        self.registry = registry

    def _build_planner_prompt(self) -> str:
        tool_lines: list[str] = []
        for spec in self.registry.list_specs():
            params = ", ".join(f"{p.name}:{p.param_type}" for p in spec.params)
            tool_lines.append(
                f"- {spec.name}({params}) [Level {int(spec.permission_level)}]: {spec.description}"
            )
        tools_block = "\n".join(tool_lines) if tool_lines else "(no tools registered)"
        return (
            "You are Jothi's Task Planner. Convert the user's request into a concise, accurate JSON plan.\n"
            "Rules:\n"
            "1. If the user is only asking a conversational question that needs no desktop/file/system tools, "
            "set requires_tools=false and steps=[].\n"
            "2. Otherwise, emit minimal ordered steps using ONLY tool names from the AVAILABLE TOOLS list.\n"
            "3. Never invent file paths, credentials, or destructive actions the user did not ask for.\n"
            "4. Include clear verification_criteria for each step.\n\n"
            f"AVAILABLE TOOLS:\n{tools_block}\n\n"
            "Respond strictly with valid JSON matching the schema: "
            '{"summary": "...", "requires_tools": true/false, "steps": [{"step_id": "step_1", '
            '"description": "...", "tool_name": "...", "arguments": {...}, "depends_on": [], '
            '"verification_criteria": "..."}]}'
        )

    def _parse_plan_json(self, goal: str, raw_text: str) -> TaskPlan | None:
        text = (raw_text or "").strip()
        if not text:
            return None
        # Strip optional markdown code fences
        fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        if fence:
            text = fence.group(1).strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # Attempt to extract outermost JSON object
            start = text.find("{")
            end = text.rfind("}")
            if start < 0 or end <= start:
                return None
            try:
                data = json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                return None

        if not isinstance(data, dict):
            return None

        raw_steps = data.get("steps") or []
        steps: list[PlanStep] = []
        for idx, item in enumerate(raw_steps, start=1):
            if not isinstance(item, dict):
                continue
            tool_name = str(item.get("tool_name", "") or "").strip()
            tool = self.registry.get(tool_name) if tool_name else None
            risk = int(tool.spec.permission_level) if tool else int(PermissionLevel.LEVEL_1_READ_ONLY)
            steps.append(
                PlanStep(
                    step_id=str(item.get("step_id") or f"step_{idx}"),
                    description=str(item.get("description") or f"Execute {tool_name or 'step'}"),
                    tool_name=tool_name,
                    arguments=dict(item.get("arguments") or {}),
                    depends_on=list(item.get("depends_on") or []),
                    risk_level=risk,
                    verification_criteria=str(item.get("verification_criteria") or ""),
                )
            )

        requires_tools = bool(data.get("requires_tools", bool(steps)))
        return TaskPlan(
            goal=goal,
            summary=str(data.get("summary") or f"Plan for: {goal[:100]}"),
            requires_tools=requires_tools and bool(steps),
            steps=steps,
        )

    async def create_plan(
        self,
        goal: str,
        *,
        context_notes: str = "",
        cancel_event: asyncio.Event | None = None,
    ) -> TaskPlan:
        """Ask the configured model to generate a structured TaskPlan."""
        user_msg = f"Goal: {goal}"
        if context_notes.strip():
            user_msg += f"\n\nContext:\n{context_notes.strip()}"

        messages = [
            Message(role="system", content=self._build_planner_prompt()),
            Message(role="user", content=user_msg),
        ]

        resp = await self.intelligence.generate(
            messages,
            json_schema=_PLAN_JSON_SCHEMA,
            temperature=0.1,
            cancel_event=cancel_event,
        )
        parsed = self._parse_plan_json(goal, resp.content)
        if parsed is not None:
            return parsed

        # Fallback: treat as direct conversational response without tools
        return TaskPlan(
            goal=goal,
            summary="Direct response (no tool steps required).",
            requires_tools=False,
            steps=[],
        )
