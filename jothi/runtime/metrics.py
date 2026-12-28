"""Structured runtime performance and reliability metrics tracking."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class MetricsSnapshot:
    model_requests: int
    avg_model_latency_ms: float
    avg_first_token_ms: float
    tool_calls: int
    avg_tool_duration_ms: float
    tasks_started: int
    tasks_completed: int
    tasks_failed: int
    tasks_cancelled: int
    task_completion_rate: float
    verifications_run: int
    verifications_passed: int
    verification_success_rate: float
    total_retries: int


class MetricsCollector:
    """Records measurable latency, tool duration, completion, verification, and retry stats."""

    def __init__(self) -> None:
        self._model_latencies_ms: list[float] = []
        self._first_token_latencies_ms: list[float] = []
        self._tool_durations_ms: list[float] = []
        self._tasks_started = 0
        self._tasks_completed = 0
        self._tasks_failed = 0
        self._tasks_cancelled = 0
        self._verifications_run = 0
        self._verifications_passed = 0
        self._total_retries = 0

    def record_model_call(self, latency_ms: float, first_token_ms: float | None = None) -> None:
        self._model_latencies_ms.append(float(latency_ms))
        if first_token_ms is not None:
            self._first_token_latencies_ms.append(float(first_token_ms))

    def record_tool_call(self, duration_ms: float) -> None:
        self._tool_durations_ms.append(float(duration_ms))

    def record_task_started(self) -> None:
        self._tasks_started += 1

    def record_task_finished(self, final_state: str) -> None:
        if final_state == "completed":
            self._tasks_completed += 1
        elif final_state == "cancelled":
            self._tasks_cancelled += 1
        elif final_state == "failed":
            self._tasks_failed += 1

    def record_verification(self, passed: bool) -> None:
        self._verifications_run += 1
        if passed:
            self._verifications_passed += 1

    def record_retry(self) -> None:
        self._total_retries += 1

    @staticmethod
    def _avg(values: list[float]) -> float:
        return round(sum(values) / len(values), 2) if values else 0.0

    def snapshot(self) -> MetricsSnapshot:
        finished = self._tasks_completed + self._tasks_failed + self._tasks_cancelled
        comp_rate = round(self._tasks_completed / finished, 4) if finished else 0.0
        ver_rate = round(self._verifications_passed / self._verifications_run, 4) if self._verifications_run else 0.0
        return MetricsSnapshot(
            model_requests=len(self._model_latencies_ms),
            avg_model_latency_ms=self._avg(self._model_latencies_ms),
            avg_first_token_ms=self._avg(self._first_token_latencies_ms),
            tool_calls=len(self._tool_durations_ms),
            avg_tool_duration_ms=self._avg(self._tool_durations_ms),
            tasks_started=self._tasks_started,
            tasks_completed=self._tasks_completed,
            tasks_failed=self._tasks_failed,
            tasks_cancelled=self._tasks_cancelled,
            task_completion_rate=comp_rate,
            verifications_run=self._verifications_run,
            verifications_passed=self._verifications_passed,
            verification_success_rate=ver_rate,
            total_retries=self._total_retries,
        )
