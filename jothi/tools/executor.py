"""Centralized ToolExecutor enforcing validation, permissions, approval, timeouts, cancellation, and audit logging."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from jothi.safety.approval import ApprovalManager
from jothi.safety.audit import AuditLogger
from jothi.safety.permissions import PermissionDecision, PermissionManager
from jothi.safety.redaction import sanitize_untrusted_text
from jothi.tools.registry import ToolRegistry
from jothi.tools.schemas import ToolError, ToolResult


class ToolExecutor:
    """Single safe gateway through which all model tool calls must pass."""

    def __init__(
        self,
        registry: ToolRegistry,
        permissions: PermissionManager,
        approvals: ApprovalManager | None = None,
        audit: AuditLogger | None = None,
    ) -> None:
        self.registry = registry
        self.permissions = permissions
        self.approvals = approvals or ApprovalManager()
        self.audit = audit or AuditLogger()

    async def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        task_id: str = "",
        cancel_event: asyncio.Event | None = None,
    ) -> ToolResult:
        t0 = time.monotonic()
        args = dict(arguments or {})

        if cancel_event is not None and cancel_event.is_set():
            self.audit.record(
                event_type="tool_cancelled",
                tool_name=tool_name,
                decision="deny",
                ok=False,
                task_id=task_id,
                summary="Cancelled before execution",
                arguments=args,
            )
            return ToolResult(
                tool_name=tool_name,
                ok=False,
                error=ToolError(code="cancelled", message="Execution cancelled by user.", retryable=False),
            )

        tool = self.registry.get(tool_name)
        if tool is None:
            self.audit.record(
                event_type="tool_not_found",
                tool_name=tool_name,
                decision="deny",
                ok=False,
                task_id=task_id,
                summary=f"Unknown tool '{tool_name}'",
                arguments=args,
            )
            return ToolResult(
                tool_name=tool_name,
                ok=False,
                error=ToolError(code="not_found", message=f"Unknown tool: '{tool_name}'", retryable=False),
            )

        spec = tool.spec

        # 1. Validate arguments against typed schema
        validated_args, val_errors = spec.validate_arguments(args)
        if val_errors:
            msg = "; ".join(val_errors)
            self.audit.record(
                event_type="tool_validation_failed",
                tool_name=tool_name,
                permission_level=int(spec.permission_level),
                decision="deny",
                ok=False,
                task_id=task_id,
                summary="Invalid arguments",
                arguments=args,
                error=msg,
            )
            return ToolResult(
                tool_name=tool_name,
                ok=False,
                error=ToolError(code="validation_error", message=msg, retryable=False),
            )

        # 2. Evaluate centralized permission policy
        eval_res = self.permissions.evaluate(
            tool_name=spec.name,
            level=spec.permission_level,
            arguments=validated_args,
            is_visual_overlay=spec.is_visual_overlay,
            requires_desktop_control=spec.requires_desktop_control,
        )

        if eval_res.decision == PermissionDecision.DENY:
            self.audit.record(
                event_type="tool_denied",
                tool_name=spec.name,
                permission_level=int(spec.permission_level),
                decision=eval_res.decision,
                approved=False,
                ok=False,
                task_id=task_id,
                summary=eval_res.reason,
                arguments=validated_args,
                error=eval_res.reason,
            )
            return ToolResult(
                tool_name=spec.name,
                ok=False,
                error=ToolError(code="permission_denied", message=eval_res.reason, retryable=False),
            )

        approved: bool | None = None
        if eval_res.decision == PermissionDecision.REQUIRE_APPROVAL:
            approval_resp = await self.approvals.request_approval(
                tool_name=spec.name,
                level=spec.permission_level,
                summary=f"Run '{spec.name}' (Level {int(spec.permission_level)})",
                arguments=validated_args,
                task_id=task_id,
                reason=eval_res.reason,
            )
            approved = approval_resp.approved
            if not approval_resp.approved:
                reason = approval_resp.note or f"User denied approval for '{spec.name}'."
                self.audit.record(
                    event_type="tool_approval_denied",
                    tool_name=spec.name,
                    permission_level=int(spec.permission_level),
                    decision=eval_res.decision,
                    approved=False,
                    ok=False,
                    task_id=task_id,
                    summary=reason,
                    arguments=validated_args,
                    error=reason,
                )
                return ToolResult(
                    tool_name=spec.name,
                    ok=False,
                    error=ToolError(code="approval_denied", message=reason, retryable=False),
                )

        # 3. Execute tool with timeout & cancellation check
        try:
            result = await asyncio.wait_for(
                tool.run(validated_args, cancel_event=cancel_event),
                timeout=spec.timeout_sec,
            )
        except asyncio.TimeoutError:
            elapsed = (time.monotonic() - t0) * 1000.0
            err_msg = f"Tool '{spec.name}' timed out after {spec.timeout_sec:.1f}s."
            self.audit.record(
                event_type="tool_timeout",
                tool_name=spec.name,
                permission_level=int(spec.permission_level),
                decision=eval_res.decision,
                approved=approved,
                ok=False,
                task_id=task_id,
                summary=err_msg,
                arguments=validated_args,
                error=err_msg,
                duration_ms=elapsed,
            )
            return ToolResult(
                tool_name=spec.name,
                ok=False,
                error=ToolError(code="timeout", message=err_msg, retryable=True),
                duration_ms=round(elapsed, 2),
            )
        except asyncio.CancelledError:
            elapsed = (time.monotonic() - t0) * 1000.0
            self.audit.record(
                event_type="tool_cancelled",
                tool_name=spec.name,
                permission_level=int(spec.permission_level),
                decision=eval_res.decision,
                approved=approved,
                ok=False,
                task_id=task_id,
                summary="Cancelled during execution",
                arguments=validated_args,
                duration_ms=elapsed,
            )
            return ToolResult(
                tool_name=spec.name,
                ok=False,
                error=ToolError(code="cancelled", message="Tool cancelled during execution.", retryable=False),
                duration_ms=round(elapsed, 2),
            )
        except Exception as exc:
            elapsed = (time.monotonic() - t0) * 1000.0
            self.audit.record(
                event_type="tool_exception",
                tool_name=spec.name,
                permission_level=int(spec.permission_level),
                decision=eval_res.decision,
                approved=approved,
                ok=False,
                task_id=task_id,
                summary=f"Exception in '{spec.name}'",
                arguments=validated_args,
                error=str(exc),
                duration_ms=elapsed,
            )
            return ToolResult(
                tool_name=spec.name,
                ok=False,
                error=ToolError(code="execution_error", message=str(exc), retryable=False),
                duration_ms=round(elapsed, 2),
            )

        elapsed = (time.monotonic() - t0) * 1000.0
        result.duration_ms = round(elapsed, 2)

        # Sanitize untrusted external outputs (e.g. web pages) to defend against prompt injection
        if result.untrusted_output and isinstance(result.data, dict):
            for k, v in list(result.data.items()):
                if isinstance(v, str) and len(v) > 0:
                    result.data[k] = sanitize_untrusted_text(v, source=spec.name)

        self.audit.record(
            event_type="tool_executed",
            tool_name=spec.name,
            permission_level=int(spec.permission_level),
            decision=eval_res.decision,
            approved=approved,
            ok=result.ok,
            task_id=task_id,
            summary="Succeeded" if result.ok else (result.error.message if result.error else "Failed"),
            arguments=validated_args,
            error=result.error.message if result.error else "",
            duration_ms=elapsed,
        )
        return result
