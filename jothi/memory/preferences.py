"""User-approved preferences CRUD backed by SQLite."""

from __future__ import annotations

import datetime
from dataclasses import dataclass

from jothi.memory.database import MemoryDatabase
from jothi.safety.redaction import contains_sensitive_secret


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


@dataclass(frozen=True)
class UserPreference:
    key: str
    value: str
    category: str
    user_approved: bool
    updated_at: str


class PreferenceStore:
    """Transparent, user-editable preference storage (refuses secrets/credentials)."""

    def __init__(self, db: MemoryDatabase) -> None:
        self._db = db

    def set(self, key: str, value: str, category: str = "general", user_approved: bool = True) -> UserPreference:
        clean_key = key.strip()
        clean_val = value.strip()
        if not clean_key:
            raise ValueError("Preference key cannot be empty.")
        if contains_sensitive_secret(f"{clean_key}={clean_val}") or any(
            tok in clean_key.lower() for tok in ("password", "api_key", "secret", "token", "credential")
        ):
            raise ValueError("Refused to store password, API key, or sensitive credential in memory.")

        now = _utc_now()
        self._db.conn.execute(
            """
            INSERT INTO preferences (key, value, category, user_approved, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                category = excluded.category,
                user_approved = excluded.user_approved,
                updated_at = excluded.updated_at
            """,
            (clean_key, clean_val, category.strip() or "general", 1 if user_approved else 0, now),
        )
        self._db.conn.commit()
        return UserPreference(
            key=clean_key,
            value=clean_val,
            category=category.strip() or "general",
            user_approved=user_approved,
            updated_at=now,
        )

    def get(self, key: str) -> UserPreference | None:
        row = self._db.conn.execute(
            "SELECT key, value, category, user_approved, updated_at FROM preferences WHERE key = ?",
            (key.strip(),),
        ).fetchone()
        if row is None:
            return None
        return UserPreference(
            key=str(row["key"]),
            value=str(row["value"]),
            category=str(row["category"]),
            user_approved=bool(row["user_approved"]),
            updated_at=str(row["updated_at"]),
        )

    def list_all(self, category: str | None = None) -> list[UserPreference]:
        if category:
            rows = self._db.conn.execute(
                "SELECT key, value, category, user_approved, updated_at FROM preferences WHERE category = ? ORDER BY key",
                (category.strip(),),
            ).fetchall()
        else:
            rows = self._db.conn.execute(
                "SELECT key, value, category, user_approved, updated_at FROM preferences ORDER BY key"
            ).fetchall()
        return [
            UserPreference(
                key=str(r["key"]),
                value=str(r["value"]),
                category=str(r["category"]),
                user_approved=bool(r["user_approved"]),
                updated_at=str(r["updated_at"]),
            )
            for r in rows
        ]

    def delete(self, key: str) -> bool:
        cur = self._db.conn.execute("DELETE FROM preferences WHERE key = ?", (key.strip(),))
        self._db.conn.commit()
        return cur.rowcount > 0

    def as_dict(self) -> dict[str, str]:
        return {p.key: p.value for p in self.list_all() if p.user_approved}
