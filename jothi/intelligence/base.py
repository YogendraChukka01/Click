"""Abstract ModelProvider interface, typed messages, and normalized errors."""

from __future__ import annotations

import asyncio
import base64
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from jothi.intelligence.capabilities import ModelCapabilities


# --- Normalized Provider Errors ---


class ProviderError(Exception):
    """Base normalized exception for all model providers."""

    def __init__(self, message: str, provider: str = "", retryable: bool = False) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


class ProviderUnavailableError(ProviderError):
    """Raised when the provider server/endpoint cannot be reached."""

    def __init__(self, message: str, provider: str = "") -> None:
        super().__init__(message, provider=provider, retryable=True)


class ModelNotFoundError(ProviderError):
    """Raised when the requested model is not installed or unavailable."""

    def __init__(self, message: str, provider: str = "") -> None:
        super().__init__(message, provider=provider, retryable=False)


class CapabilityUnsupportedError(ProviderError):
    """Raised when a request requires a capability (e.g. vision) the model lacks."""

    def __init__(self, message: str, provider: str = "", missing: list[str] | None = None) -> None:
        super().__init__(message, provider=provider, retryable=False)
        self.missing = missing or []


class ProviderTimeoutError(ProviderError):
    """Raised when a model request exceeds its configured timeout."""

    def __init__(self, message: str, provider: str = "") -> None:
        super().__init__(message, provider=provider, retryable=True)


class ProviderCancelledError(ProviderError):
    """Raised when a model request is cancelled by the user or runtime."""

    def __init__(self, message: str = "Request cancelled", provider: str = "") -> None:
        super().__init__(message, provider=provider, retryable=False)


# --- Typed Request / Response Models ---


@dataclass
class ToolCall:
    """A structured tool invocation requested by a model."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    call_id: str = ""


@dataclass
class ToolDefinition:
    """Provider-agnostic tool schema passed to capable models."""

    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})

    def to_ollama_dict(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


@dataclass
class Message:
    """A single chat turn supporting text, base64/raw images, and tool calls."""

    role: str  # system | user | assistant | tool
    content: str = ""
    images: list[bytes] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_name: str = ""
    thinking: str = ""

    def images_base64(self) -> list[str]:
        return [base64.b64encode(img).decode("ascii") for img in self.images]


@dataclass
class ChatRequest:
    """Normalized request to any ModelProvider."""

    model: str
    messages: list[Message]
    tools: list[ToolDefinition] = field(default_factory=list)
    json_schema: dict[str, Any] | str | None = None  # "json" or JSON Schema dict
    temperature: float | None = None
    num_ctx: int | None = None
    timeout_sec: float = 120.0
    stream: bool = True
    require_vision: bool = False
    require_tools: bool = False


@dataclass
class ChatChunk:
    """A single incremental chunk from a streaming model response."""

    content_delta: str = ""
    thinking_delta: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    done: bool = False
    done_reason: str = ""


@dataclass
class ChatResponse:
    """Complete normalized response from a model turn."""

    model: str
    provider: str
    content: str = ""
    thinking: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    done_reason: str = "stop"
    latency_ms: float = 0.0
    first_token_ms: float | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class ModelInfo:
    """Discovered model metadata."""

    name: str
    provider: str
    size_bytes: int = 0
    family: str = ""
    parameter_size: str = ""
    quantization: str = ""
    modified_at: str = ""
    capabilities: ModelCapabilities | None = None


@dataclass
class ProviderHealth:
    """Health check status for a provider."""

    provider: str
    available: bool
    version: str = ""
    detail: str = ""
    latency_ms: float = 0.0


class ModelProvider(ABC):
    """Common interface implemented by Ollama, optional Gemini, and Mock providers."""

    name: str = "base"
    is_local: bool = True

    @abstractmethod
    async def health_check(self, timeout_sec: float = 5.0) -> ProviderHealth:
        """Check whether the provider is reachable and ready."""

    @abstractmethod
    async def list_models(self, timeout_sec: float = 10.0) -> list[ModelInfo]:
        """Return available models for this provider."""

    @abstractmethod
    async def get_capabilities(self, model: str, timeout_sec: float = 10.0) -> ModelCapabilities:
        """Return verified capabilities for the specified model."""

    @abstractmethod
    async def chat(
        self,
        request: ChatRequest,
        cancel_event: asyncio.Event | None = None,
    ) -> ChatResponse:
        """Send a non-streaming chat completion request."""

    @abstractmethod
    async def stream_chat(
        self,
        request: ChatRequest,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[ChatChunk]:
        """Stream incremental chunks from the model."""
        if False:  # pragma: no cover - typing helper for async generator ABC
            yield ChatChunk()
