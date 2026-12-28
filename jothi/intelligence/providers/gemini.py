"""Optional Gemini cloud ModelProvider (strictly opt-in, lazy SDK import)."""

from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator

from jothi.intelligence.base import (
    CapabilityUnsupportedError,
    ChatChunk,
    ChatRequest,
    ChatResponse,
    ModelInfo,
    ModelProvider,
    ProviderCancelledError,
    ProviderError,
    ProviderHealth,
    ProviderUnavailableError,
)
from jothi.intelligence.capabilities import ModelCapabilities


class GeminiProvider(ModelProvider):
    """Optional cloud provider wrapping google-genai.

    Only invoked when the user explicitly selects Gemini or opts into
    cloud fallback in JothiConfig. Never transmits screenshots unless
    allow_screen_upload=True.
    """

    name = "gemini"
    is_local = False

    def __init__(
        self,
        api_key: str = "",
        default_model: str = "gemini-2.5-flash",
        allow_screen_upload: bool = False,
    ) -> None:
        self._api_key = api_key.strip()
        self.default_model = default_model
        self.allow_screen_upload = allow_screen_upload

    def _ensure_sdk(self):
        if not self._api_key:
            raise ProviderUnavailableError(
                "Gemini API key is not configured. Configure GEMINI_API_KEY or use local Ollama.",
                provider=self.name,
            )
        try:
            from google import genai  # type: ignore[import-not-found]
            return genai
        except ImportError as exc:
            raise ProviderUnavailableError(
                "Optional package 'google-genai' is not installed. Install it to use Gemini cloud provider.",
                provider=self.name,
            ) from exc

    async def health_check(self, timeout_sec: float = 5.0) -> ProviderHealth:
        if not self._api_key:
            return ProviderHealth(
                provider=self.name,
                available=False,
                detail="Gemini API key not configured (optional cloud provider).",
            )
        try:
            self._ensure_sdk()
            return ProviderHealth(
                provider=self.name,
                available=True,
                version="google-genai",
                detail="Gemini SDK available and API key configured.",
            )
        except ProviderError as exc:
            return ProviderHealth(provider=self.name, available=False, detail=str(exc))

    async def list_models(self, timeout_sec: float = 10.0) -> list[ModelInfo]:
        return [
            ModelInfo(
                name=self.default_model,
                provider=self.name,
                family="gemini",
                capabilities=await self.get_capabilities(self.default_model),
            )
        ]

    async def get_capabilities(self, model: str, timeout_sec: float = 10.0) -> ModelCapabilities:
        return ModelCapabilities(
            completion=True,
            streaming=True,
            tools=True,
            vision=self.allow_screen_upload,
            structured_output=True,
            thinking=True,
            context_length=128000,
            family="gemini",
            raw_capabilities=("completion", "tools", "vision") if self.allow_screen_upload else ("completion", "tools"),
        )

    async def chat(
        self,
        request: ChatRequest,
        cancel_event: asyncio.Event | None = None,
    ) -> ChatResponse:
        if cancel_event and cancel_event.is_set():
            raise ProviderCancelledError("Gemini request cancelled", provider=self.name)
        has_images = any(bool(m.images) for m in request.messages)
        if has_images and not self.allow_screen_upload:
            raise CapabilityUnsupportedError(
                "Sending screenshots to Gemini cloud is disabled by privacy settings. "
                "Enable 'allow_cloud_screen_upload' explicitly or use a local Ollama vision model.",
                provider=self.name,
                missing=["cloud_screen_upload_consent"],
            )

        genai = self._ensure_sdk()
        from google.genai import types  # type: ignore[import-not-found]

        t0 = time.monotonic()
        client = genai.Client(api_key=self._api_key)
        contents: list[Any] = []
        sys_parts: list[str] = []
        for m in request.messages:
            if m.role == "system":
                sys_parts.append(m.content)
                continue
            parts: list[Any] = []
            if m.content:
                parts.append(types.Part.from_text(text=m.content))
            for img_bytes in m.images:
                parts.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))
            role = "model" if m.role == "assistant" else "user"
            contents.append(types.Content(role=role, parts=parts))

        cfg_kwargs: dict[str, Any] = {}
        if sys_parts:
            cfg_kwargs["system_instruction"] = "\n\n".join(sys_parts)
        if request.temperature is not None:
            cfg_kwargs["temperature"] = request.temperature
        if request.json_schema is not None:
            cfg_kwargs["response_mime_type"] = "application/json"

        def _call() -> Any:
            return client.models.generate_content(
                model=request.model or self.default_model,
                contents=contents,
                config=types.GenerateContentConfig(**cfg_kwargs) if cfg_kwargs else None,
            )

        try:
            resp = await asyncio.wait_for(asyncio.to_thread(_call), timeout=request.timeout_sec)
        except asyncio.TimeoutError as exc:
            raise ProviderError(f"Gemini request timed out after {request.timeout_sec}s", provider=self.name, retryable=True) from exc
        except Exception as exc:
            raise ProviderError(f"Gemini error: {exc}", provider=self.name) from exc

        elapsed_ms = (time.monotonic() - t0) * 1000.0
        text = getattr(resp, "text", "") or ""
        return ChatResponse(
            model=request.model or self.default_model,
            provider=self.name,
            content=text,
            latency_ms=round(elapsed_ms, 2),
            first_token_ms=round(elapsed_ms, 2),
        )

    async def stream_chat(
        self,
        request: ChatRequest,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[ChatChunk]:
        resp = await self.chat(request, cancel_event=cancel_event)
        yield ChatChunk(content_delta=resp.content, done=True, done_reason=resp.done_reason)
