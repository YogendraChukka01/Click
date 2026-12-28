"""Deterministic MockProvider for offline unit, integration, and safety testing."""

from __future__ import annotations

import asyncio
from collections import deque
from typing import AsyncIterator, Callable

from jothi.intelligence.base import (
    CapabilityUnsupportedError,
    ChatChunk,
    ChatRequest,
    ChatResponse,
    ModelInfo,
    ModelProvider,
    ProviderCancelledError,
    ProviderHealth,
    ProviderUnavailableError,
    ToolCall,
)
from jothi.intelligence.capabilities import ModelCapabilities


class MockProvider(ModelProvider):
    """Configurable local mock provider for deterministic headless tests."""

    name = "mock"
    is_local = True

    def __init__(
        self,
        models: list[str] | None = None,
        capabilities: ModelCapabilities | None = None,
        responses: list[ChatResponse | Exception | Callable[[ChatRequest], ChatResponse]] | None = None,
        available: bool = True,
    ) -> None:
        self._models = models or ["mock-local:latest"]
        self._capabilities = capabilities or ModelCapabilities(
            completion=True,
            streaming=True,
            tools=True,
            vision=True,
            structured_output=True,
            thinking=False,
            context_length=32768,
            family="mock",
            raw_capabilities=("completion", "tools", "vision"),
        )
        self._queue: deque[ChatResponse | Exception | Callable[[ChatRequest], ChatResponse]] = deque(
            responses or []
        )
        self.available = available
        self.recorded_requests: list[ChatRequest] = []

    def enqueue_response(
        self,
        content: str = "",
        tool_calls: list[ToolCall] | None = None,
        model: str | None = None,
    ) -> None:
        self._queue.append(
            ChatResponse(
                model=model or self._models[0],
                provider=self.name,
                content=content,
                tool_calls=tool_calls or [],
            )
        )

    def enqueue_error(self, exc: Exception) -> None:
        self._queue.append(exc)

    async def health_check(self, timeout_sec: float = 5.0) -> ProviderHealth:
        return ProviderHealth(
            provider=self.name,
            available=self.available,
            version="mock-1.0",
            detail="Mock provider healthy" if self.available else "Mock provider unavailable",
            latency_ms=0.5,
        )

    async def list_models(self, timeout_sec: float = 10.0) -> list[ModelInfo]:
        if not self.available:
            raise ProviderUnavailableError("Mock provider is unavailable", provider=self.name)
        return [
            ModelInfo(name=m, provider=self.name, family="mock", capabilities=self._capabilities)
            for m in self._models
        ]

    async def get_capabilities(self, model: str, timeout_sec: float = 10.0) -> ModelCapabilities:
        if not self.available:
            raise ProviderUnavailableError("Mock provider is unavailable", provider=self.name)
        return self._capabilities

    async def chat(
        self,
        request: ChatRequest,
        cancel_event: asyncio.Event | None = None,
    ) -> ChatResponse:
        if cancel_event and cancel_event.is_set():
            raise ProviderCancelledError("Mock request cancelled", provider=self.name)
        if not self.available:
            raise ProviderUnavailableError("Mock provider is unavailable", provider=self.name)
        has_images = any(bool(m.images) for m in request.messages)
        if (has_images or request.require_vision) and not self._capabilities.vision:
            raise CapabilityUnsupportedError(
                f"Model '{request.model}' does not support vision.",
                provider=self.name,
                missing=["vision"],
            )
        if request.require_tools and not self._capabilities.tools:
            raise CapabilityUnsupportedError(
                f"Model '{request.model}' does not support tools.",
                provider=self.name,
                missing=["tools"],
            )

        self.recorded_requests.append(request)
        if self._queue:
            item = self._queue.popleft()
            if isinstance(item, Exception):
                raise item
            if callable(item):
                return item(request)
            return item

        last_user = next((m.content for m in reversed(request.messages) if m.role == "user"), "")
        return ChatResponse(
            model=request.model or self._models[0],
            provider=self.name,
            content=f"Mock response to: {last_user[:120]}",
            latency_ms=1.0,
            first_token_ms=0.5,
        )

    async def stream_chat(
        self,
        request: ChatRequest,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[ChatChunk]:
        resp = await self.chat(request, cancel_event=cancel_event)
        words = resp.content.split(" ") if resp.content else []
        for idx, word in enumerate(words):
            if cancel_event and cancel_event.is_set():
                raise ProviderCancelledError("Mock stream cancelled", provider=self.name)
            suffix = " " if idx < len(words) - 1 else ""
            yield ChatChunk(content_delta=word + suffix, done=False)
        yield ChatChunk(tool_calls=resp.tool_calls, done=True, done_reason=resp.done_reason)
