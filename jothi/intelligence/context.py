"""Context window management, selective retrieval, and history summarization."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from jothi.intelligence.base import Message


@dataclass
class ContextSnapshot:
    """Structured context assembled for a single model invocation."""

    system_prompt: str
    messages: list[Message]
    summary_applied: bool = False
    estimated_chars: int = 0
    included_memories: list[str] = field(default_factory=list)


class ContextManager:
    """Assembles bounded context from system prompt, memories, task state, and recent turns.

    Avoids sending the entire unbounded conversation history on every turn.
    """

    def __init__(
        self,
        max_recent_turns: int = 12,
        max_total_chars: int = 24000,
    ) -> None:
        self.max_recent_turns = max(2, max_recent_turns)
        self.max_total_chars = max(2000, max_total_chars)
        self._rolling_summary: str = ""

    @property
    def rolling_summary(self) -> str:
        return self._rolling_summary

    def reset_summary(self) -> None:
        self._rolling_summary = ""

    @staticmethod
    def summarize_turns(turns: list[Message], max_chars: int = 1200) -> str:
        """Create a compact deterministic summary of older conversation turns."""
        lines: list[str] = []
        for msg in turns:
            text = " ".join(msg.content.split())
            if not text:
                continue
            prefix = msg.role.upper()
            snippet = text[:140] + ("..." if len(text) > 140 else "")
            lines.append(f"- {prefix}: {snippet}")
        joined = "\n".join(lines)
        if len(joined) > max_chars:
            joined = joined[-max_chars:]
        return joined

    def build_messages(
        self,
        *,
        base_system_prompt: str,
        conversation: list[Message],
        user_preferences: dict[str, str] | None = None,
        relevant_memories: list[str] | None = None,
        active_task_summary: str = "",
        screen_context: str = "",
        project_context: str = "",
        extra_instructions: str = "",
    ) -> ContextSnapshot:
        """Build a bounded Message list ready for ChatRequest."""
        sys_sections: list[str] = [base_system_prompt.strip()]

        if extra_instructions.strip():
            sys_sections.append("USER INSTRUCTIONS:\n" + extra_instructions.strip())

        if user_preferences:
            pref_lines = [f"- {k}: {v}" for k, v in sorted(user_preferences.items())]
            sys_sections.append("USER PREFERENCES:\n" + "\n".join(pref_lines))

        memories = [m.strip() for m in (relevant_memories or []) if m and m.strip()]
        if memories:
            sys_sections.append("RELEVANT MEMORY:\n" + "\n".join(f"- {m}" for m in memories[:8]))

        if project_context.strip():
            sys_sections.append("PROJECT CONTEXT:\n" + project_context.strip())

        if active_task_summary.strip():
            sys_sections.append("ACTIVE TASK STATE:\n" + active_task_summary.strip())

        if screen_context.strip():
            sys_sections.append("CURRENT SCREEN CONTEXT:\n" + screen_context.strip())

        summary_applied = False
        recent = list(conversation)
        if len(recent) > self.max_recent_turns:
            older = recent[: -self.max_recent_turns]
            recent = recent[-self.max_recent_turns :]
            self._rolling_summary = self.summarize_turns(older)
            summary_applied = True

        if self._rolling_summary:
            sys_sections.append("EARLIER CONVERSATION SUMMARY:\n" + self._rolling_summary)

        system_text = "\n\n".join(s for s in sys_sections if s)

        # Enforce character budget by trimming oldest non-final turns if needed
        budget_remaining = max(500, self.max_total_chars - len(system_text))
        kept_reversed: list[Message] = []
        used = 0
        for msg in reversed(recent):
            msg_len = len(msg.content) + 64
            if kept_reversed and (used + msg_len > budget_remaining):
                summary_applied = True
                continue
            kept_reversed.append(msg)
            used += msg_len
        kept = list(reversed(kept_reversed))

        final_messages = [Message(role="system", content=system_text), *kept]
        total_chars = len(system_text) + sum(len(m.content) for m in kept)
        return ContextSnapshot(
            system_prompt=system_text,
            messages=final_messages,
            summary_applied=summary_applied,
            estimated_chars=total_chars,
            included_memories=memories[:8],
        )
