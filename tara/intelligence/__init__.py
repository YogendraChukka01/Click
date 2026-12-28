"""Tara 2.0 Intelligence Layer — provider-agnostic local-first AI engine."""

from tara.intelligence.base import (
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
from tara.intelligence.capabilities import ModelCapabilities
from tara.intelligence.context import ContextManager, ContextSnapshot
from tara.intelligence.manager import IntelligenceManager
from tara.intelligence.router import ModelRouter, RouteDecision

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
