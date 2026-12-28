"""Conversation session and turn history storage backed by SQLite."""

from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass

from jothi.memory.database import MemoryDatabase
from jothi.safety.redaction import redact_secrets


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


@dataclass(frozen=True)
class StoredMessage:
    id: int
    conversation_id: str
    role: str
    content: str
    created_at: str


class ConversationStore:
    """Stores and retrieves persistent conversation transcripts with secret redaction."""

    def __init__(self, db: MemoryDatabase) -> None:
        self._db = db

    def create_conversation(self, title: str = "", conversation_id: str | None = None) -> str:
        cid = conversation_id or str(uuid.uuid4())[:12]
        now = _utc_now()
        self._db.conn.execute(
            "INSERT OR IGNORE INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (cid, redact_secrets(title), now, now),
        )
        self._db.conn.commit()
        return cid

    def append_message(self, conversation_id: str, role: str, content: str) -> int:
        now = _utc_now()
        self.create_conversation(conversation_id=conversation_id)
        safe_content = redact_secrets(content)
        cur = self._db.conn.execute(
            "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (conversation_id, role, safe_content, now),
        )
        self._db.conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (now, conversation_id),
        )
        self._db.conn.commit()
        return int(cur.lastrowid or 0)

    def get_recent_messages(self, conversation_id: str, limit: int = 30) -> list[StoredMessage]:
        rows = self._db.conn.execute(
            """
            SELECT id, conversation_id, role, content, created_at
            FROM messages
            WHERE conversation_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (conversation_id, limit),
        ).fetchall()
        return [
            StoredMessage(
                id=int(r["id"]),
                conversation_id=str(r["conversation_id"]),
                role=str(r["role"]),
                content=str(r["content"]),
                created_at=str(r["created_at"]),
            )
            for r in reversed(rows)
        ]

    def delete_conversation(self, conversation_id: str) -> bool:
        cur = self._db.conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        self._db.conn.commit()
        return cur.rowcount > 0
