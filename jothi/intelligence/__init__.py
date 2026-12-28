"""Jothi 2.0 Intelligence Layer — provider-agnostic local-first AI engine."""

from jothi.intelligence.base import (
    CapabilityUnsupportedError,
    ChatChunk,
    ChatRequest,
    ChatResponse,
    Message,
    ModelInfo,
    ModelProvider,
    ProviderCancelledError,
    ProviderError,
    ProviderHealth,
    ProviderTimeoutError,
    ProviderUnavailableError,
    ToolCall,
    ToolDefinition,
    ModelNotFoundError,
)
from jothi.intelligence.capabilities import ModelCapabilities
from jothi.intelligence.context import ContextManager, ContextSnapshot
from jothi.intelligence.manager import IntelligenceManager
from jothi.intelligence.router import ModelRouter, RouteDecision

__all__ = [
    "CapabilityUnsupportedError",
    "ChatChunk",
    "ChatRequest",
    "ChatResponse",
    "ContextManager",
    "ContextSnapshot",
    "IntelligenceManager",
    "Message",
    "ModelCapabilities",
    "ModelInfo",
    "ModelNotFoundError",
    "ModelProvider",
    "ModelRouter",
    "ProviderCancelledError",
    "ProviderError",
    "ProviderHealth",
    "ProviderTimeoutError",
    "ProviderUnavailableError",
    "RouteDecision",
    "ToolCall",
    "ToolDefinition",
]
