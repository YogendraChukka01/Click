"""High-level IntelligenceManager coordinating providers, router, and context."""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

from jothi.config import JothiConfig
from jothi.intelligence.base import (
    ChatChunk,
    ChatRequest,
    ChatResponse,
    Message,
    ModelInfo,
    ModelProvider,
    ProviderHealth,
    ToolDefinition,
)
from jothi.intelligence.capabilities import ModelCapabilities
from jothi.intelligence.context import ContextManager
from jothi.intelligence.providers.gemini import GeminiProvider
from jothi.intelligence.providers.mock import MockProvider
from jothi.intelligence.providers.ollama import OllamaProvider
from jothi.intelligence.router import ModelRouter, RouteDecision


class IntelligenceManager:
    """Single entry point for model discovery, health checks, chat, and streaming."""

    def __init__(
        self,
        config: JothiConfig,
        providers: dict[str, ModelProvider] | None = None,
        context_manager: ContextManager | None = None,
    ) -> None:
        self.config = config
        if providers is not None:
            self.providers = dict(providers)
        else:
            self.providers = {
                "ollama": OllamaProvider(
                    base_url=config.resolved_ollama_url(),
                    default_timeout_sec=config.ollama_timeout_sec,
                ),
                "gemini": GeminiProvider(
                    api_key=config.resolved_api_key(),
                    default_model=config.model or "gemini-2.5-flash",
                    allow_screen_upload=config.allow_cloud_screen_upload,
                ),
                "mock": MockProvider(),
            }
        self.router = ModelRouter(config=config, providers=self.providers)
        self.context = context_manager or ContextManager()

    def update_config(self, config: JothiConfig) -> None:
        self.config = config
        self.router.config = config
        if "ollama" in self.providers and isinstance(self.providers["ollama"], OllamaProvider):
            self.providers["ollama"].base_url = config.resolved_ollama_url()
            self.providers["ollama"].default_timeout_sec = config.ollama_timeout_sec
            self.providers["ollama"].clear_capability_cache()
        if "gemini" in self.providers and isinstance(self.providers["gemini"], GeminiProvider):
            self.providers["gemini"]._api_key = config.resolved_api_key()
            self.providers["gemini"].allow_screen_upload = config.allow_cloud_screen_upload

    async def check_health(self, provider_name: str | None = None) -> ProviderHealth:
        name = (provider_name or self.config.provider or "ollama").strip().lower()
        provider = self.providers.get(name)
        if provider is None:
            return ProviderHealth(provider=name, available=False, detail=f"Unknown provider '{name}'")
        return await provider.health_check()

    async def list_models(self, provider_name: str | None = None) -> list[ModelInfo]:
        name = (provider_name or self.config.provider or "ollama").strip().lower()
        provider = self.providers[name]
        return await provider.list_models()

    async def get_model_capabilities(self, model: str, provider_name: str | None = None) -> ModelCapabilities:
        name = (provider_name or self.config.provider or "ollama").strip().lower()
        provider = self.providers[name]
        return await provider.get_capabilities(model)

    async def resolve_route(
        self,
        *,
        require_vision: bool = False,
        require_tools: bool = False,
        has_images: bool = False,
    ) -> RouteDecision:
        return await self.router.route(
            require_vision=require_vision,
            require_tools=require_tools,
            has_images=has_images,
        )

    async def generate(
        self,
        messages: list[Message],
        *,
        tools: list[ToolDefinition] | None = None,
        json_schema: dict | str | None = None,
        require_vision: bool = False,
        require_tools: bool = False,
        temperature: float | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ChatResponse:
        has_images = any(bool(m.images) for m in messages)
        decision = await self.resolve_route(
            require_vision=require_vision,
            require_tools=require_tools,
            has_images=has_images,
        )
        req = ChatRequest(
            model=decision.model,
            messages=messages,
            tools=tools or [],
            json_schema=json_schema,
            temperature=temperature,
            num_ctx=self.config.ollama_num_ctx if decision.provider.name == "ollama" else None,
            timeout_sec=self.config.ollama_timeout_sec,
            stream=False,
            require_vision=require_vision,
            require_tools=require_tools,
        )
        return await decision.provider.chat(req, cancel_event=cancel_event)

    async def stream(
        self,
        messages: list[Message],
        *,
        tools: list[ToolDefinition] | None = None,
        require_vision: bool = False,
        require_tools: bool = False,
        temperature: float | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[ChatChunk]:
        has_images = any(bool(m.images) for m in messages)
        decision = await self.resolve_route(
            require_vision=require_vision,
            require_tools=require_tools,
            has_images=has_images,
        )
        req = ChatRequest(
            model=decision.model,
            messages=messages,
            tools=tools or [],
            temperature=temperature,
            num_ctx=self.config.ollama_num_ctx if decision.provider.name == "ollama" else None,
            timeout_sec=self.config.ollama_timeout_sec,
            stream=True,
            require_vision=require_vision,
            require_tools=require_tools,
        )
        async for chunk in decision.provider.stream_chat(req, cancel_event=cancel_event):
            yield chunk
