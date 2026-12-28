"""Lightweight keyword relevance retrieval across SQLite memory tables."""

from __future__ import annotations

import re
from dataclasses import dataclass

from jothi.memory.database import MemoryDatabase


@dataclass(frozen=True)
class MemoryHit:
    kind: str  # preference | fact | project | task
    key: str
    content: str
    score: float


def _tokenize(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9_]+", (text or "").lower()) if len(tok) >= 2}


class MemoryRetriever:
    """Zero-dependency keyword relevance retriever (extensible to vector search later)."""

    def __init__(self, db: MemoryDatabase) -> None:
        self._db = db

    def search(self, query: str, limit: int = 8) -> list[MemoryHit]:
        q_tokens = _tokenize(query)
        hits: list[MemoryHit] = []

        # 1. Preferences
        for row in self._db.conn.execute("SELECT key, value, category FROM preferences WHERE user_approved = 1"):
            text = f"{row['key']}: {row['value']} ({row['category']})"
            score = self._score(q_tokens, text)
            if score > 0 or not q_tokens:
                hits.append(MemoryHit(kind="preference", key=str(row["key"]), content=text, score=score + 0.2))

        # 2. Explicit facts
        for row in self._db.conn.execute("SELECT id, topic, content FROM facts ORDER BY id DESC LIMIT 200"):
            text = f"[{row['topic']}] {row['content']}"
            score = self._score(q_tokens, text)
            if score > 0 or not q_tokens:
                hits.append(MemoryHit(kind="fact", key=str(row["id"]), content=text, score=score + 0.1))

        # 3. Projects
        for row in self._db.conn.execute("SELECT name, root_path, description FROM projects"):
            text = f"Project {row['name']} ({row['root_path']}): {row['description']}"
            score = self._score(q_tokens, text)
            if score > 0:
                hits.append(MemoryHit(kind="project", key=str(row["name"]), content=text, score=score))

        # 4. Recent task history
        for row in self._db.conn.execute(
            "SELECT task_id, goal, final_state, summary FROM task_history ORDER BY updated_at DESC LIMIT 50"
        ):
            text = f"Task ({row['final_state']}): {row['goal']} — {row['summary']}"
            score = self._score(q_tokens, text)
            if score > 0:
                hits.append(MemoryHit(kind="task", key=str(row["task_id"]), content=text, score=score))

        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:limit]

    @staticmethod
    def _score(q_tokens: set[str], candidate_text: str) -> float:
        if not q_tokens:
            return 0.1
        c_tokens = _tokenize(candidate_text)
        if not c_tokens:
            return 0.0
        overlap = len(q_tokens & c_tokens)
        return overlap / float(len(q_tokens))
