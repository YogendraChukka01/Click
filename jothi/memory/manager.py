"""Unified MemoryManager separating short-term task memory from long-term personal memory."""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jothi.memory.conversation import ConversationStore
from jothi.memory.database import MemoryDatabase
from jothi.memory.preferences import PreferenceStore, UserPreference
from jothi.memory.retrieval import MemoryHit, MemoryRetriever
from jothi.safety.redaction import contains_sensitive_secret, redact_secrets


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


@dataclass(frozen=True)
class SavedFact:
    id: int
    topic: str
    content: str
    source: str
    updated_at: str


class MemoryManager:
    """User-controlled personal memory facade (SQLite long-term + in-memory short-term)."""

    def __init__(self, db_path: Path | str = ":memory:") -> None:
        self.db = MemoryDatabase(db_path)
        self.conversations = ConversationStore(self.db)
        self.preferences = PreferenceStore(self.db)
        self.retriever = MemoryRetriever(self.db)
        # Short-term task scratchpad (never persisted automatically)
        self.short_term: dict[str, Any] = {}

    def close(self) -> None:
        self.db.close()

    # --- Short-term working memory ---

    def set_working_value(self, key: str, value: Any) -> None:
        self.short_term[key] = value

    def get_working_value(self, key: str, default: Any = None) -> Any:
        return self.short_term.get(key, default)

    def clear_working_memory(self) -> None:
        self.short_term.clear()

    # --- Long-term user preferences ---

    def save_preference(self, key: str, value: str, category: str = "general") -> UserPreference:
        return self.preferences.set(key=key, value=value, category=category, user_approved=True)

    def get_preference(self, key: str) -> UserPreference | None:
        return self.preferences.get(key)

    def list_preferences(self, category: str | None = None) -> list[UserPreference]:
        return self.preferences.list_all(category=category)

    def delete_preference(self, key: str) -> bool:
        return self.preferences.delete(key)

    # --- Long-term explicit facts ---

    def save_fact(self, topic: str, content: str, source: str = "user") -> SavedFact:
        clean_topic = topic.strip() or "general"
        clean_content = content.strip()
        if not clean_content:
            raise ValueError("Fact content cannot be empty.")
        if contains_sensitive_secret(clean_content):
            raise ValueError("Refused to save password, API key, or sensitive credential to persistent memory.")
        now = _utc_now()
        cur = self.db.conn.execute(
            "INSERT INTO facts (topic, content, source, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (clean_topic, clean_content, source, now, now),
        )
        self.db.conn.commit()
        return SavedFact(
            id=int(cur.lastrowid or 0),
            topic=clean_topic,
            content=clean_content,
            source=source,
            updated_at=now,
        )

    def update_fact(self, fact_id: int, content: str) -> bool:
        if contains_sensitive_secret(content):
            raise ValueError("Refused to save password, API key, or sensitive credential to persistent memory.")
        now = _utc_now()
        cur = self.db.conn.execute(
            "UPDATE facts SET content = ?, updated_at = ? WHERE id = ?",
            (content.strip(), now, int(fact_id)),
        )
        self.db.conn.commit()
        return cur.rowcount > 0

    def delete_fact(self, fact_id: int) -> bool:
        cur = self.db.conn.execute("DELETE FROM facts WHERE id = ?", (int(fact_id),))
        self.db.conn.commit()
        return cur.rowcount > 0

    def list_facts(self, topic: str | None = None) -> list[SavedFact]:
        if topic:
            rows = self.db.conn.execute(
                "SELECT id, topic, content, source, updated_at FROM facts WHERE topic = ? ORDER BY id DESC",
                (topic.strip(),),
            ).fetchall()
        else:
            rows = self.db.conn.execute(
                "SELECT id, topic, content, source, updated_at FROM facts ORDER BY id DESC"
            ).fetchall()
        return [
            SavedFact(
                id=int(r["id"]),
                topic=str(r["topic"]),
                content=str(r["content"]),
                source=str(r["source"]),
                updated_at=str(r["updated_at"]),
            )
            for r in rows
        ]

    # --- Projects, App Usage, and Task History ---

    def record_task_outcome(self, task_id: str, goal: str, final_state: str, summary: str = "") -> None:
        now = _utc_now()
        self.db.conn.execute(
            """
            INSERT INTO task_history (task_id, goal, final_state, summary, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id) DO UPDATE SET
                final_state = excluded.final_state,
                summary = excluded.summary,
                updated_at = excluded.updated_at
            """,
            (task_id, redact_secrets(goal), final_state, redact_secrets(summary), now, now),
        )
        self.db.conn.commit()

    def record_app_usage(self, app_name: str) -> None:
        clean = app_name.strip().lower()
        if not clean:
            return
        now = _utc_now()
        self.db.conn.execute(
            """
            INSERT INTO app_usage (app_name, use_count, last_used_at)
            VALUES (?, 1, ?)
            ON CONFLICT(app_name) DO UPDATE SET
                use_count = app_usage.use_count + 1,
                last_used_at = excluded.last_used_at
            """,
            (clean, now),
        )
        self.db.conn.commit()

    def frequent_apps(self, limit: int = 10) -> list[tuple[str, int]]:
        rows = self.db.conn.execute(
            "SELECT app_name, use_count FROM app_usage ORDER BY use_count DESC, last_used_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [(str(r["app_name"]), int(r["use_count"])) for r in rows]

    def register_project(self, name: str, root_path: str, description: str = "") -> None:
        now = _utc_now()
        self.db.conn.execute(
            """
            INSERT INTO projects (name, root_path, description, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                root_path = excluded.root_path,
                description = excluded.description,
                updated_at = excluded.updated_at
            """,
            (name.strip(), str(root_path), redact_secrets(description), now),
        )
        self.db.conn.commit()

    def search_memory(self, query: str, limit: int = 8) -> list[MemoryHit]:
        return self.retriever.search(query=query, limit=limit)
