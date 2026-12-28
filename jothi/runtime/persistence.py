"""SQLite persistence for TaskRecords enabling crash and restart recovery."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from jothi.runtime.state import TERMINAL_STATES, TaskRecord, TaskState
from jothi.safety.redaction import redact_dict

_TASK_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    goal TEXT NOT NULL,
    state TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_state ON tasks(state, updated_at);
"""


class TaskStateStore:
    """Persists task plans and execution checkpoints across application restarts."""

    def __init__(self, db_path: Path | str = ":memory:") -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_TASK_SCHEMA)
        self._conn.commit()

    def save(self, record: TaskRecord) -> None:
        safe_payload = redact_dict(record.to_dict())
        self._conn.execute(
            """
            INSERT INTO tasks (task_id, goal, state, payload_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id) DO UPDATE SET
                goal = excluded.goal,
                state = excluded.state,
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (
                record.task_id,
                safe_payload.get("goal", ""),
                record.state.value,
                json.dumps(safe_payload, ensure_ascii=False),
                record.created_at,
                record.updated_at,
            ),
        )
        self._conn.commit()

    def load(self, task_id: str) -> TaskRecord | None:
        row = self._conn.execute(
            "SELECT payload_json FROM tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        if row is None:
            return None
        return TaskRecord.from_dict(json.loads(str(row["payload_json"])))

    def list_recoverable_tasks(self) -> list[TaskRecord]:
        """Return unfinished tasks that were interrupted by an app crash/restart."""
        terminal_vals = tuple(s.value for s in TERMINAL_STATES) + (TaskState.IDLE.value,)
        placeholders = ",".join("?" for _ in terminal_vals)
        rows = self._conn.execute(
            f"SELECT payload_json FROM tasks WHERE state NOT IN ({placeholders}) ORDER BY updated_at DESC",
            terminal_vals,
        ).fetchall()
        return [TaskRecord.from_dict(json.loads(str(r["payload_json"]))) for r in rows]

    def list_recent(self, limit: int = 25) -> list[TaskRecord]:
        rows = self._conn.execute(
            "SELECT payload_json FROM tasks ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [TaskRecord.from_dict(json.loads(str(r["payload_json"]))) for r in rows]

    def close(self) -> None:
        self._conn.close()
