"""Local-first ModelRouter with honest capability checks and explicit cloud consent."""

from __future__ import annotations

from dataclasses import dataclass

from jothi.config import JothiConfig
from jothi.intelligence.base import (
    CapabilityUnsupportedError,
    ModelNotFoundError,
    ModelProvider,
    ProviderUnavailableError,
)
from jothi.intelligence.capabilities import ModelCapabilities


@dataclass(frozen=True)
class RouteDecision:
    """Resolved provider + model + verified capabilities for a request."""

    provider: ModelProvider
    model: str
    capabilities: ModelCapabilities
    is_fallback: bool = False
    reason: str = ""


class ModelRouter:
    """Routes requests to local Ollama first; never silently falls back to cloud."""

    def __init__(
        self,
        config: JothiConfig,
        providers: dict[str, ModelProvider],
    ) -> None:
        self.config = config
        self.providers = providers

    async def _resolve_model_for_provider(
        self,
        provider: ModelProvider,
        preferred_model: str,
        require_vision: bool = False,
        require_tools: bool = False,
    ) -> tuple[str, ModelCapabilities]:
        if preferred_model.strip():
            caps = await provider.get_capabilities(preferred_model.strip())
            missing = caps.missing_for(require_vision=require_vision, require_tools=require_tools)
            if not missing:
                return preferred_model.strip(), caps
            # If preferred model lacks vision/tools, check if another LOCAL model on the same provider has it
            if provider.is_local:
                models = await provider.list_models()
                for m in models:
                    if m.name == preferred_model.strip():
                        continue
                    try:
                        mcaps = await provider.get_capabilities(m.name)
                    except Exception:
                        continue
                    if mcaps.supports_all(require_vision=require_vision, require_tools=require_tools):
                        return m.name, mcaps
            raise CapabilityUnsupportedError(
                f"Model '{preferred_model}' on provider '{provider.name}' lacks required capabilities: {', '.join(missing)}.",
                provider=provider.name,
                missing=missing,
            )

        # Auto-discover model from provider
        models = await provider.list_models()
        if not models:
            raise ModelNotFoundError(
                f"No models installed on provider '{provider.name}'. "
                "Install a local model (e.g. 'ollama pull qwen3' or 'ollama pull gemma4').",
                provider=provider.name,
            )

        best_candidate: tuple[str, ModelCapabilities] | None = None
        for m in models:
            try:
                caps = m.capabilities or await provider.get_capabilities(m.name)
            except Exception:
                continue
            if caps.supports_all(require_vision=require_vision, require_tools=require_tools):
                return m.name, caps
            if best_candidate is None:
                best_candidate = (m.name, caps)

        if require_vision or require_tools:
            missing = []
            if require_vision:
                missing.append("vision")
            if require_tools:
                missing.append("tools")
            raise CapabilityUnsupportedError(
                f"No installed model on '{provider.name}' supports: {', '.join(missing)}.",
                provider=provider.name,
                missing=missing,
            )

        assert best_candidate is not None
        return best_candidate

    async def route(
        self,
        *,
        require_vision: bool = False,
        require_tools: bool = False,
        has_images: bool = False,
    ) -> RouteDecision:
        """Select provider and model, enforcing local-first & explicit cloud consent."""
        need_vision = require_vision or has_images
        primary_name = (self.config.provider or "ollama").strip().lower()
        primary = self.providers.get(primary_name)
        if primary is None:
            raise ProviderUnavailableError(
                f"Configured primary provider '{primary_name}' is not registered.",
                provider=primary_name,
            )

        preferred_model = (
            self.config.ollama_model
            if primary_name == "ollama"
            else (self.config.model if primary_name == "gemini" else "")
        )

        try:
            model_name, caps = await self._resolve_model_for_provider(
                primary,
                preferred_model=preferred_model,
                require_vision=need_vision,
                require_tools=require_tools,
            )
            return RouteDecision(
                provider=primary,
                model=model_name,
                capabilities=caps,
                is_fallback=False,
                reason=f"Primary provider '{primary.name}' selected",
            )
        except Exception as primary_exc:
            # Strict privacy rule: never silently fall back to a remote cloud provider
            fallback_name = (self.config.fallback_provider or "").strip().lower()
            if not fallback_name or fallback_name == primary_name:
                raise
            fallback = self.providers.get(fallback_name)
            if fallback is None:
                raise
            if not fallback.is_local:
                if not self.config.allow_cloud_fallback:
                    raise ProviderUnavailableError(
                        f"Primary provider '{primary_name}' failed ({primary_exc}). "
                        "Cloud fallback is disabled by default; enable 'allow_cloud_fallback' explicitly to use a remote provider.",
                        provider=primary_name,
                    ) from primary_exc
                if need_vision and not self.config.allow_cloud_screen_upload:
                    raise CapabilityUnsupportedError(
                        f"Primary provider '{primary_name}' cannot handle screen images ({primary_exc}), "
                        "and uploading screen images to cloud is disabled by privacy settings.",
                        provider=fallback.name,
                        missing=["cloud_screen_upload_consent"],
                    ) from primary_exc

            fb_model = self.config.model if fallback_name == "gemini" else ""
            model_name, caps = await self._resolve_model_for_provider(
                fallback,
                preferred_model=fb_model,
                require_vision=need_vision,
                require_tools=require_tools,
            )
            return RouteDecision(
                provider=fallback,
                model=model_name,
                capabilities=caps,
                is_fallback=True,
                reason=f"Explicitly permitted fallback to '{fallback.name}' after primary failure",
            )
