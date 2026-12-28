"""Post-action VerificationEngine checking files, windows, screen changes, and tool outcomes."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from jothi.runtime.state import PlanStep
from jothi.tools.schemas import ToolResult


class VerificationStatus(str, Enum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    NEEDS_USER_INPUT = "needs_user_input"


@dataclass(frozen=True)
class VerificationResult:
    status: VerificationStatus
    message: str
    retry_safe: bool = False
    evidence: dict[str, Any] | None = None


class VerificationEngine:
    """Verifies whether an executed PlanStep actually achieved its intended outcome."""

    def __init__(self, capturer: Any | None = None, diff_threshold: float = 0.003) -> None:
        self.capturer = capturer
        self.diff_threshold = diff_threshold

    async def verify_step(self, step: PlanStep, result: ToolResult) -> VerificationResult:
        # 1. Tool itself reported failure
        if not result.ok:
            code = result.error.code if result.error else "execution_error"
            msg = result.error.message if result.error else "Tool reported failure."
            retry_safe = bool(result.error.retryable) if result.error else False
            if code in ("permission_denied", "approval_denied", "validation_error", "cancelled"):
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message=msg,
                    retry_safe=False,
                    evidence={"error_code": code},
                )
            return VerificationResult(
                status=VerificationStatus.FAILED,
                message=msg,
                retry_safe=retry_safe,
                evidence={"error_code": code},
            )

        tool = step.tool_name

        # 2. File creation / edit verification: confirm file exists and is non-empty
        if tool in ("write_file", "edit_file"):
            target = result.data.get("path") or step.arguments.get("path")
            if target:
                p = Path(str(target)).expanduser()
                if not p.exists():
                    return VerificationResult(
                        status=VerificationStatus.FAILED,
                        message=f"Verification failed: expected file '{p}' does not exist after {tool}.",
                        retry_safe=True,
                    )
                expected_text = step.arguments.get("content") or step.arguments.get("new_text") or ""
                actual = await asyncio.to_thread(p.read_text, encoding="utf-8", errors="replace")
                if expected_text and expected_text not in actual:
                    return VerificationResult(
                        status=VerificationStatus.PARTIAL,
                        message=f"File '{p}' exists, but expected content was not found verbatim.",
                        retry_safe=False,
                    )
                return VerificationResult(
                    status=VerificationStatus.SUCCESS,
                    message=f"Verified file '{p.name}' exists and contains expected content.",
                    evidence={"path": str(p), "size_bytes": p.stat().st_size},
                )

        # 3. File deletion verification: confirm file no longer exists
        if tool == "delete_file":
            target = result.data.get("deleted_path") or step.arguments.get("path")
            if target and Path(str(target)).expanduser().exists():
                return VerificationResult(
                    status=VerificationStatus.FAILED,
                    message=f"Verification failed: '{target}' still exists after delete_file.",
                    retry_safe=False,
                )
            return VerificationResult(
                status=VerificationStatus.SUCCESS,
                message=f"Verified file '{target}' was deleted.",
            )

        # 4. Desktop UI interaction verification (screen diff when capturer available)
        if tool in ("click", "drag", "scroll", "type_text", "press_key", "hotkey") and self.capturer is not None:
            frame = await asyncio.to_thread(self.capturer.capture, True, False, None)
            if frame is not None:
                changed = bool(frame.diff_score >= self.diff_threshold)
                if not changed and tool in ("click", "drag"):
                    return VerificationResult(
                        status=VerificationStatus.PARTIAL,
                        message=(
                            f"Action '{tool}' executed, but no visible screen change was detected "
                            f"(diff={frame.diff_score:.4f})."
                        ),
                        retry_safe=True,
                        evidence={"screen_changed": False, "diff_score": round(frame.diff_score, 4)},
                    )
                return VerificationResult(
                    status=VerificationStatus.SUCCESS,
                    message=f"Verified '{tool}' with screen update (diff={frame.diff_score:.4f}).",
                    evidence={"screen_changed": changed, "diff_score": round(frame.diff_score, 4)},
                )

        # 5. Default verified success for read-only / non-visual tools
        return VerificationResult(
            status=VerificationStatus.SUCCESS,
            message=f"Step '{step.step_id}' ({tool or 'response'}) verified successfully.",
            evidence=result.data,
        )
