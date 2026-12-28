"""Human-in-the-loop approval workflow for Level 3 and Level 4 actions."""

from __future__ import annotations

import asyncio
import inspect
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from jothi.safety.permissions import PermissionLevel
from jothi.safety.redaction import redact_dict


@dataclass(frozen=True)
class ApprovalRequest:
    """Structured approval prompt presented to the user before sensitive actions."""

    request_id: str
    tool_name: str
    level: PermissionLevel
    summary: str
    arguments: dict[str, Any] = field(default_factory=dict)
    task_id: str = ""
    reason: str = ""


@dataclass(frozen=True)
class ApprovalResponse:
    """User decision for an ApprovalRequest."""

    request_id: str
    approved: bool
    note: str = ""


ApprovalHandler = Callable[[ApprovalRequest], ApprovalResponse | Awaitable[ApprovalResponse]]


class ApprovalManager:
    """Coordinates explicit user approval; defaults to DENY if no handler is registered."""

    def __init__(
        self,
        handler: ApprovalHandler | None = None,
        timeout_sec: float = 60.0,
    ) -> None:
        self._handler = handler
        self.timeout_sec = timeout_sec
        self.history: list[tuple[ApprovalRequest, ApprovalResponse]] = []

    def set_handler(self, handler: ApprovalHandler | None) -> None:
        self._handler = handler

    async def request_approval(
        self,
        *,
        tool_name: str,
        level: PermissionLevel,
        summary: str,
        arguments: dict[str, Any] | None = None,
        task_id: str = "",
        reason: str = "",
    ) -> ApprovalResponse:
        req = ApprovalRequest(
            request_id=str(uuid.uuid4())[:8],
            tool_name=tool_name,
            level=level,
            summary=summary,
            arguments=redact_dict(arguments or {}),
            task_id=task_id,
            reason=reason,
        )

        # Safe default: never auto-approve when no user approval handler is wired
        if self._handler is None:
            resp = ApprovalResponse(
                request_id=req.request_id,
                approved=False,
                note="Denied automatically: no interactive approval handler configured.",
            )
            self.history.append((req, resp))
            return resp

        try:
            maybe_coro = self._handler(req)
            if inspect.isawaitable(maybe_coro):
                resp = await asyncio.wait_for(maybe_coro, timeout=self.timeout_sec)
            else:
                resp = maybe_coro
        except asyncio.TimeoutError:
            resp = ApprovalResponse(
                request_id=req.request_id,
                approved=False,
                note=f"Approval timed out after {self.timeout_sec:.0f}s.",
            )
        except Exception as exc:
            resp = ApprovalResponse(
                request_id=req.request_id,
                approved=False,
                note=f"Approval handler error: {exc}",
            )

        self.history.append((req, resp))
        return resp
