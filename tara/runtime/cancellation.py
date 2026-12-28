"""Task cancellation tokens and centralized CancellationManager."""

from __future__ import annotations

import asyncio


class CancellationToken:
    """Thread/task-safe cancellation signal with optional reason."""

    def __init__(self) -> None:
        self.event = asyncio.Event()
        self.reason: str = ""

    @property
    def is_cancelled(self) -> bool:
        return self.event.is_set()

    def cancel(self, reason: str = "Cancelled by user") -> None:
        self.reason = reason
        self.event.set()


class CancellationManager:
    """Tracks active task cancellation tokens for instant Stop / ESC interruption."""

    def __init__(self) -> None:
        self._tokens: dict[str, CancellationToken] = {}

    def create(self, task_id: str) -> CancellationToken:
        token = CancellationToken()
        self._tokens[task_id] = token
        return token

    def cancel(self, task_id: str, reason: str = "Cancelled by user") -> bool:
        token = self._tokens.get(task_id)
        if token is None:
            return False
        token.cancel(reason)
        return True

    def cancel_all(self, reason: str = "Global stop requested") -> int:
        count = 0
        for token in self._tokens.values():
            if not token.is_cancelled:
                token.cancel(reason)
                count += 1
        return count

    def release(self, task_id: str) -> None:
        self._tokens.pop(task_id, None)
