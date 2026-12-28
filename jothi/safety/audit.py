"""Append-only JSONL AuditLogger with automatic secret redaction."""

from __future__ import annotations

import datetime
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from jothi.safety.redaction import redact_dict, redact_secrets


@dataclass
class AuditEntry:
    timestamp: str
    event_type: str
    tool_name: str
    permission_level: int
    decision: str
    approved: bool | None
    ok: bool | None
    task_id: str
    summary: str
    arguments: dict[str, Any]
    error: str = ""
    duration_ms: float = 0.0


class AuditLogger:
    """Writes redacted audit records to a JSONL file and keeps an in-memory ring buffer."""

    def __init__(self, log_path: Path | None = None, max_memory_entries: int = 500) -> None:
        self.log_path = log_path
        self._max_memory_entries = max_memory_entries
        self._entries: list[AuditEntry] = []

    def record(
        self,
        *,
        event_type: str,
        tool_name: str = "",
        permission_level: int = 1,
        decision: str = "allow",
        approved: bool | None = None,
        ok: bool | None = None,
        task_id: str = "",
        summary: str = "",
        arguments: dict[str, Any] | None = None,
        error: str = "",
        duration_ms: float = 0.0,
    ) -> AuditEntry:
        entry = AuditEntry(
            timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            event_type=event_type,
            tool_name=tool_name,
            permission_level=int(permission_level),
            decision=decision,
            approved=approved,
            ok=ok,
            task_id=task_id,
            summary=redact_secrets(summary),
            arguments=redact_dict(arguments or {}),
            error=redact_secrets(error),
            duration_ms=round(float(duration_ms), 2),
        )
        self._entries.append(entry)
        if len(self._entries) > self._max_memory_entries:
            self._entries = self._entries[-self._max_memory_entries :]

        if self.log_path is not None:
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(asdict(entry), ensure_ascii=False) + "\n")
            except OSError:
                pass
        return entry

    def recent(self, limit: int = 50) -> list[AuditEntry]:
        return list(self._entries[-limit:])
