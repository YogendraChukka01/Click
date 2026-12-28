"""Centralized 4-level Permission Engine, path boundaries, and command validator."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Any


class PermissionLevel(IntEnum):
    """Four-tier risk classification for all Jothi tools."""

    LEVEL_1_READ_ONLY = 1      # Screenshots, read allowed files, search, inspect state
    LEVEL_2_REVERSIBLE = 2     # Open apps, navigate browser, scroll, move cursor, overlays
    LEVEL_3_MUTATING = 3       # Create/edit files, type into apps, modify project files
    LEVEL_4_HIGH_IMPACT = 4    # Delete files, privileged commands, send messages, security/system changes


class PermissionDecision(str):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


@dataclass(frozen=True)
class PermissionEvaluation:
    """Outcome of evaluating a tool call against the centralized policy."""

    decision: str  # allow | require_approval | deny
    level: PermissionLevel
    reason: str


# Paths that Jothi must NEVER read or write regardless of policy
_BLOCKED_PATH_SEGMENTS = (
    "\\windows\\system32",
    "\\windows\\syswow64",
    "/etc/shadow",
    "/etc/passwd",
    "/.ssh/",
    "\\.ssh\\",
    "/.aws/",
    "\\.aws\\",
    "\\appdata\\roaming\\microsoft\\credentials",
    "\\appdata\\local\\microsoft\\credentials",
)

_BLOCKED_FILENAMES = frozenset(
    {
        "id_rsa",
        "id_ed25519",
        "authorized_keys",
        ".env",
        ".env.local",
        ".env.production",
        "credentials.json",
        "secrets.json",
    }
)

# Commands explicitly blocked even in restricted terminal tool
_BLOCKED_COMMAND_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(rm\s+-rf|rmdir\s+/s|del\s+/f|format\s+[a-z]:|diskpart|bcdedit|shutdown|reboot)\b"),
    re.compile(r"(?i)\b(reg\s+delete|reg\s+add|net\s+user|net\s+localgroup|runas|sudo|su\b|chmod\s+777)\b"),
    re.compile(r"(?i)\b(powershell.*-enc|invoke-expression|\biex\b|curl.*\|\s*sh|wget.*\|\s*sh)\b"),
    re.compile(r"[;&|`$<>]"),  # Block shell chaining / redirection / command substitution
)

# Safe read-only / developer command prefixes allowed by default
DEFAULT_ALLOWED_COMMAND_PREFIXES: tuple[str, ...] = (
    "python",
    "pytest",
    "git status",
    "git diff",
    "git log",
    "git branch",
    "ollama list",
    "ollama --version",
    "ollama ps",
    "dir",
    "ls",
    "echo",
    "whoami",
)


class PermissionManager:
    """Central policy engine enforcing permissions, boundaries, guide-only mode, and emergency stop."""

    def __init__(
        self,
        policy: str = "balanced",  # strict | balanced | permissive
        allow_control: bool = True,
        allowed_directories: list[str] | None = None,
        tool_overrides: dict[str, str] | None = None,
    ) -> None:
        self.policy = policy.strip().lower() if policy else "balanced"
        self.allow_control = allow_control
        self.paused = False
        self._emergency_stopped = False
        self.allowed_directories: list[Path] = [
            Path(d).expanduser().resolve() for d in (allowed_directories or [])
        ]
        # Per-tool explicit override: tool_name -> allow | require_approval | deny
        self.tool_overrides: dict[str, str] = dict(tool_overrides or {})

    @property
    def emergency_stopped(self) -> bool:
        return self._emergency_stopped

    def trigger_emergency_stop(self) -> None:
        """Immediately halt all tool execution until explicitly reset by the user."""
        self._emergency_stopped = True
        self.paused = True

    def reset_emergency_stop(self) -> None:
        """Clear emergency stop state."""
        self._emergency_stopped = False
        self.paused = False

    def set_tool_override(self, tool_name: str, decision: str) -> None:
        if decision not in (PermissionDecision.ALLOW, PermissionDecision.REQUIRE_APPROVAL, PermissionDecision.DENY):
            raise ValueError(f"Invalid permission decision: {decision}")
        self.tool_overrides[tool_name] = decision

    def add_allowed_directory(self, directory: str | Path) -> None:
        resolved = Path(directory).expanduser().resolve()
        if resolved not in self.allowed_directories:
            self.allowed_directories.append(resolved)

    def is_path_allowed(self, target_path: str | Path) -> tuple[bool, str]:
        """Verify target_path is outside blocked system/secret locations and within allowed directories."""
        try:
            raw = Path(target_path).expanduser()
            resolved = raw.resolve()
        except Exception as exc:
            return False, f"Invalid path '{target_path}': {exc}"

        norm_str = str(resolved).lower()
        for seg in _BLOCKED_PATH_SEGMENTS:
            if seg in norm_str:
                return False, f"Access denied: path '{resolved}' is in a protected system or credential location."

        if resolved.name.lower() in _BLOCKED_FILENAMES:
            return False, f"Access denied: sensitive file '{resolved.name}' is protected."

        if not self.allowed_directories:
            return False, "Access denied: no allowed directories are configured."

        for allowed in self.allowed_directories:
            try:
                resolved.relative_to(allowed)
                return True, "Path is within allowed directory boundary."
            except ValueError:
                continue

        return (
            False,
            f"Access denied: '{resolved}' is outside allowed directories "
            f"({', '.join(str(d) for d in self.allowed_directories)}).",
        )

    def validate_command(self, command: str) -> tuple[bool, str]:
        """Validate a command string before restricted execution."""
        clean = (command or "").strip()
        if not clean:
            return False, "Empty command is not allowed."
        for pattern in _BLOCKED_COMMAND_PATTERNS:
            if pattern.search(clean):
                return False, f"Blocked unsafe or shell-chaining command pattern in: '{clean[:80]}'"

        lower = clean.lower()
        for prefix in DEFAULT_ALLOWED_COMMAND_PREFIXES:
            if lower == prefix or lower.startswith(prefix + " "):
                return True, "Command matches safe allowlisted prefix."

        return (
            False,
            f"Command '{clean[:60]}' is not in the safe allowlist. Arbitrary shell execution is disabled.",
        )

    def evaluate(
        self,
        tool_name: str,
        level: PermissionLevel,
        arguments: dict[str, Any] | None = None,
        *,
        is_visual_overlay: bool = False,
        requires_desktop_control: bool = False,
    ) -> PermissionEvaluation:
        """Evaluate whether a tool call may execute, needs approval, or is denied."""
        if self._emergency_stopped:
            return PermissionEvaluation(
                decision=PermissionDecision.DENY,
                level=level,
                reason="Emergency stop is active. Resume explicitly before executing tools.",
            )

        if self.paused and not is_visual_overlay and level >= PermissionLevel.LEVEL_2_REVERSIBLE:
            return PermissionEvaluation(
                decision=PermissionDecision.DENY,
                level=level,
                reason="Jothi is paused by the user. Wait until resumed.",
            )

        # Guide-only mode: block desktop control / mutating actions, allow read-only & overlays
        if not self.allow_control and (requires_desktop_control or level >= PermissionLevel.LEVEL_3_MUTATING):
            if not is_visual_overlay:
                return PermissionEvaluation(
                    decision=PermissionDecision.DENY,
                    level=level,
                    reason="Control mode is disabled (Guide-only mode). Only read-only and visual overlay tools are allowed.",
                )

        # Validate file path arguments if present
        args = arguments or {}
        for path_key in ("path", "file_path", "directory", "source_path", "dest_path", "target_path"):
            if path_key in args and args[path_key]:
                ok, path_reason = self.is_path_allowed(str(args[path_key]))
                if not ok:
                    return PermissionEvaluation(
                        decision=PermissionDecision.DENY,
                        level=level,
                        reason=path_reason,
                    )

        # Validate command arguments if present
        if "command" in args and args["command"]:
            ok, cmd_reason = self.validate_command(str(args["command"]))
            if not ok:
                return PermissionEvaluation(
                    decision=PermissionDecision.DENY,
                    level=level,
                    reason=cmd_reason,
                )

        # Level 4 ALWAYS requires explicit user approval (cannot be bypassed by permissive policy or override)
        if level == PermissionLevel.LEVEL_4_HIGH_IMPACT:
            if self.tool_overrides.get(tool_name) == PermissionDecision.DENY:
                return PermissionEvaluation(
                    decision=PermissionDecision.DENY,
                    level=level,
                    reason=f"Tool '{tool_name}' is explicitly denied by per-tool policy.",
                )
            return PermissionEvaluation(
                decision=PermissionDecision.REQUIRE_APPROVAL,
                level=level,
                reason=f"Level 4 high-impact action '{tool_name}' requires explicit user approval before execution.",
            )

        # Per-tool overrides for Level 1–3
        override = self.tool_overrides.get(tool_name)
        if override is not None:
            return PermissionEvaluation(
                decision=override,
                level=level,
                reason=f"Per-tool override for '{tool_name}': {override}.",
            )

        # Policy matrix for Level 1–3
        if level == PermissionLevel.LEVEL_1_READ_ONLY:
            return PermissionEvaluation(
                decision=PermissionDecision.ALLOW,
                level=level,
                reason="Level 1 read-only action permitted.",
            )

        if level == PermissionLevel.LEVEL_2_REVERSIBLE:
            if self.policy == "strict" and not is_visual_overlay:
                return PermissionEvaluation(
                    decision=PermissionDecision.REQUIRE_APPROVAL,
                    level=level,
                    reason="Strict policy requires approval for Level 2 actions.",
                )
            return PermissionEvaluation(
                decision=PermissionDecision.ALLOW,
                level=level,
                reason="Level 2 reversible action permitted.",
            )

        # Level 3 mutating
        if self.policy in ("strict", "balanced"):
            return PermissionEvaluation(
                decision=PermissionDecision.REQUIRE_APPROVAL,
                level=level,
                reason=f"Policy '{self.policy}' requires user approval for Level 3 mutating action '{tool_name}'.",
            )
        return PermissionEvaluation(
            decision=PermissionDecision.ALLOW,
            level=level,
            reason="Permissive policy allows Level 3 mutating action.",
        )
