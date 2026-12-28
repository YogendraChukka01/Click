"""Typed tool schemas, validation, and result/error structures."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from jothi.intelligence.base import ToolDefinition
from jothi.safety.permissions import PermissionLevel


@dataclass(frozen=True)
class ToolParam:
    """Single typed parameter specification for a tool."""

    name: str
    param_type: str  # string | integer | number | boolean | array | object
    description: str
    required: bool = True
    default: Any = None
    enum: tuple[str, ...] | None = None
    items_type: str | None = None

    def to_json_schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {
            "type": self.param_type,
            "description": self.description,
        }
        if self.enum:
            schema["enum"] = list(self.enum)
        if self.param_type == "array" and self.items_type:
            schema["items"] = {"type": self.items_type}
        return schema


@dataclass(frozen=True)
class ToolSpec:
    """Complete declarative metadata for a registered tool."""

    name: str
    description: str
    category: str  # desktop | files | browser | system | developer | memory
    permission_level: PermissionLevel
    params: tuple[ToolParam, ...] = field(default_factory=tuple)
    timeout_sec: float = 30.0
    is_visual_overlay: bool = False
    requires_desktop_control: bool = False

    def to_tool_definition(self) -> ToolDefinition:
        props = {p.name: p.to_json_schema() for p in self.params}
        required = [p.name for p in self.params if p.required]
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "properties": props,
                "required": required,
            },
        )

    def validate_arguments(self, raw_args: dict[str, Any] | None) -> tuple[dict[str, Any], list[str]]:
        """Validate and coerce arguments against ToolSpec. Returns (validated_args, errors)."""
        args = dict(raw_args or {})
        errors: list[str] = []
        validated: dict[str, Any] = {}
        param_map = {p.name: p for p in self.params}

        for param in self.params:
            if param.name not in args or args[param.name] is None:
                if param.required:
                    errors.append(f"Missing required argument '{param.name}'.")
                elif param.default is not None:
                    validated[param.name] = param.default
                continue

            val = args[param.name]
            try:
                if param.param_type == "string":
                    val = str(val)
                elif param.param_type == "integer":
                    if isinstance(val, bool):
                        raise ValueError("boolean is not integer")
                    val = int(val)
                elif param.param_type == "number":
                    if isinstance(val, bool):
                        raise ValueError("boolean is not number")
                    val = float(val)
                elif param.param_type == "boolean":
                    if isinstance(val, str):
                        val = val.strip().lower() in ("true", "1", "yes")
                    else:
                        val = bool(val)
                elif param.param_type == "array":
                    if not isinstance(val, list):
                        raise ValueError("expected array/list")
                elif param.param_type == "object":
                    if not isinstance(val, dict):
                        raise ValueError("expected object/dict")
            except (TypeError, ValueError) as exc:
                errors.append(f"Invalid type for '{param.name}' (expected {param.param_type}): {exc}")
                continue

            if param.enum and str(val) not in param.enum:
                errors.append(f"Invalid value '{val}' for '{param.name}'. Allowed: {', '.join(param.enum)}")
                continue

            validated[param.name] = val

        # Reject unknown arguments cleanly to avoid silent typos
        for key in args:
            if key not in param_map:
                errors.append(f"Unknown argument '{key}' for tool '{self.name}'.")

        return validated, errors


@dataclass
class ToolError:
    """Structured error returned by a failed or denied tool call."""

    code: str  # validation_error | permission_denied | approval_denied | timeout | cancelled | execution_error | not_found
    message: str
    retryable: bool = False


@dataclass
class ToolResult:
    """Typed result returned by every tool execution."""

    tool_name: str
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: ToolError | None = None
    duration_ms: float = 0.0
    untrusted_output: bool = False

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "tool_name": self.tool_name,
            "ok": self.ok,
            "data": self.data,
            "duration_ms": self.duration_ms,
        }
        if self.error is not None:
            out["error"] = {
                "code": self.error.code,
                "message": self.error.message,
                "retryable": self.error.retryable,
            }
        return out


class BaseTool(ABC):
    """Abstract base class implemented by all Jothi 2.0 skills/tools."""

    spec: ToolSpec

    @abstractmethod
    async def run(
        self,
        arguments: dict[str, Any],
        cancel_event: asyncio.Event | None = None,
    ) -> ToolResult:
        """Execute validated tool arguments and return a ToolResult."""
