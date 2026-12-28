"""Local Ollama ModelProvider using Ollama's official REST API.

Endpoints used:
- GET  /api/version  -> server health check & version
- GET  /api/tags     -> installed local model discovery
- POST /api/show     -> honest model capability detection (tools, vision, thinking)
- POST /api/chat     -> chat, streaming, tool calling, multimodal images, structured output
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, AsyncIterator

import aiohttp

from jothi.intelligence.base import (
    CapabilityUnsupportedError,
    ChatChunk,
    ChatRequest,
    ChatResponse,
    Message,
    ModelInfo,
    ModelNotFoundError,
    ModelProvider,
    ProviderCancelledError,
    ProviderError,
    ProviderHealth,
    ProviderTimeoutError,
    ProviderUnavailableError,
    ToolCall,
)
from jothi.intelligence.capabilities import ModelCapabilities


class OllamaProvider(ModelProvider):
    """Async Ollama REST API provider (local-first primary intelligence engine)."""

    name = "ollama"
    is_local = True

    def __init__(
        self,
        base_url: str | None = None,
        host: str = "127.0.0.1",
        port: int = 11434,
        default_timeout_sec: float = 120.0,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        if base_url and base_url.strip():
            self.base_url = base_url.strip().rstrip("/")
        else:
            self.base_url = f"http://{host}:{port}"
        self.default_timeout_sec = default_timeout_sec
        self._external_session = session
        self._cap_cache: dict[str, ModelCapabilities] = {}

    def clear_capability_cache(self) -> None:
        self._cap_cache.clear()

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _get_session(self, timeout_sec: float) -> tuple[aiohttp.ClientSession, bool]:
        if self._external_session is not None:
            return self._external_session, False
        timeout = aiohttp.ClientTimeout(total=timeout_sec)
        return aiohttp.ClientSession(timeout=timeout), True

    @staticmethod
    def _check_cancelled(cancel_event: asyncio.Event | None) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise ProviderCancelledError("Ollama request cancelled", provider="ollama")

    async def health_check(self, timeout_sec: float = 5.0) -> ProviderHealth:
        t0 = time.monotonic()
        session, should_close = self._get_session(timeout_sec)
        try:
            async with session.get(self._url("/api/version")) as resp:
                elapsed = (time.monotonic() - t0) * 1000.0
                if resp.status == 200:
                    data = await resp.json()
                    ver = str(data.get("version", ""))
                    return ProviderHealth(
                        provider=self.name,
                        available=True,
                        version=ver,
                        detail=f"Ollama {ver} reachable at {self.base_url}",
                        latency_ms=round(elapsed, 2),
                    )
                text = await resp.text()
                return ProviderHealth(
                    provider=self.name,
                    available=False,
                    detail=f"Ollama returned HTTP {resp.status}: {text[:160]}",
                    latency_ms=round(elapsed, 2),
                )
        except (aiohttp.ClientError, OSError) as exc:
            elapsed = (time.monotonic() - t0) * 1000.0
            return ProviderHealth(
                provider=self.name,
                available=False,
                detail=f"Cannot connect to Ollama at {self.base_url} ({exc}). Is 'ollama serve' running?",
                latency_ms=round(elapsed, 2),
            )
        except asyncio.TimeoutError:
            elapsed = (time.monotonic() - t0) * 1000.0
            return ProviderHealth(
                provider=self.name,
                available=False,
                detail=f"Ollama health check timed out after {timeout_sec}s at {self.base_url}.",
                latency_ms=round(elapsed, 2),
            )
        finally:
            if should_close:
                await session.close()

    async def list_models(self, timeout_sec: float = 10.0) -> list[ModelInfo]:
        session, should_close = self._get_session(timeout_sec)
        try:
            async with session.get(self._url("/api/tags")) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    raise ProviderError(
                        f"Ollama /api/tags failed (HTTP {resp.status}): {body[:200]}",
                        provider=self.name,
                    )
                payload = await resp.json()
                models: list[ModelInfo] = []
                for item in payload.get("models") or []:
                    details = item.get("details") or {}
                    models.append(
                        ModelInfo(
                            name=str(item.get("name", "")),
                            provider=self.name,
                            size_bytes=int(item.get("size", 0) or 0),
                            family=str(details.get("family", "") or ""),
                            parameter_size=str(details.get("parameter_size", "") or ""),
                            quantization=str(details.get("quantization_level", "") or ""),
                            modified_at=str(item.get("modified_at", "") or ""),
                        )
                    )
                return models
        except (aiohttp.ClientConnectorError, OSError) as exc:
            raise ProviderUnavailableError(
                f"Cannot connect to Ollama at {self.base_url}. Start Ollama and try again. ({exc})",
                provider=self.name,
            ) from exc
        except asyncio.TimeoutError as exc:
            raise ProviderTimeoutError(
                f"Timed out listing Ollama models after {timeout_sec}s.",
                provider=self.name,
            ) from exc
        finally:
            if should_close:
                await session.close()

    async def get_capabilities(self, model: str, timeout_sec: float = 10.0) -> ModelCapabilities:
        if model in self._cap_cache:
            return self._cap_cache[model]

        session, should_close = self._get_session(timeout_sec)
        try:
            async with session.post(self._url("/api/show"), json={"model": model}) as resp:
                if resp.status == 404:
                    raise ModelNotFoundError(
                        f"Ollama model '{model}' is not installed. Pull it with: ollama pull {model}",
                        provider=self.name,
                    )
                if resp.status != 200:
                    body = await resp.text()
                    raise ProviderError(
                        f"Ollama /api/show failed for '{model}' (HTTP {resp.status}): {body[:200]}",
                        provider=self.name,
                    )
                payload = await resp.json()
                caps = ModelCapabilities.from_ollama_show(payload)
                self._cap_cache[model] = caps
                return caps
        except (aiohttp.ClientConnectorError, OSError) as exc:
            raise ProviderUnavailableError(
                f"Cannot connect to Ollama at {self.base_url}: {exc}",
                provider=self.name,
            ) from exc
        except asyncio.TimeoutError as exc:
            raise ProviderTimeoutError(
                f"Timed out inspecting Ollama model '{model}' after {timeout_sec}s.",
                provider=self.name,
            ) from exc
        finally:
            if should_close:
                await session.close()

    @staticmethod
    def _serialize_messages(messages: list[Message], include_images: bool) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for msg in messages:
            entry: dict[str, Any] = {
                "role": msg.role,
                "content": msg.content,
            }
            if msg.role == "tool" and msg.tool_name:
                entry["tool_name"] = msg.tool_name
            if msg.thinking:
                entry["thinking"] = msg.thinking
            if msg.tool_calls:
                entry["tool_calls"] = [
                    {
                        "function": {
                            "name": tc.name,
                            "arguments": tc.arguments,
                        }
                    }
                    for tc in msg.tool_calls
                ]
            if include_images and msg.images:
                entry["images"] = msg.images_base64()
            out.append(entry)
        return out

    @staticmethod
    def _parse_tool_calls(raw_calls: list[dict[str, Any]] | None) -> list[ToolCall]:
        parsed: list[ToolCall] = []
        if not raw_calls:
            return parsed
        for idx, tc in enumerate(raw_calls):
            fn = tc.get("function") or {}
            name = str(fn.get("name", "")).strip()
            if not name:
                continue
            args = fn.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {"raw": args}
            if not isinstance(args, dict):
                args = {}
            parsed.append(ToolCall(name=name, arguments=args, call_id=str(tc.get("id", f"call_{idx}"))))
        return parsed

    async def _build_chat_payload(
        self,
        request: ChatRequest,
        stream: bool,
    ) -> dict[str, Any]:
        caps = await self.get_capabilities(request.model, timeout_sec=min(10.0, request.timeout_sec))
        has_images = any(bool(m.images) for m in request.messages)

        # Honest capability enforcement: never pretend a non-vision model can see images
        if (has_images or request.require_vision) and not caps.vision:
            raise CapabilityUnsupportedError(
                f"Ollama model '{request.model}' does not support vision/image inputs. "
                "Select a vision-capable model (e.g. gemma4, llama3.2-vision, qwen2.5vl).",
                provider=self.name,
                missing=["vision"],
            )

        # If caller explicitly requires tools and model lacks tools, raise clearly;
        # otherwise degrade gracefully by omitting tools schema.
        include_tools = bool(request.tools) and caps.tools
        if request.require_tools and not caps.tools:
            raise CapabilityUnsupportedError(
                f"Ollama model '{request.model}' does not support native tool calling.",
                provider=self.name,
                missing=["tools"],
            )

        payload: dict[str, Any] = {
            "model": request.model,
            "messages": self._serialize_messages(request.messages, include_images=has_images),
            "stream": stream,
        }
        if include_tools:
            payload["tools"] = [t.to_ollama_dict() for t in request.tools]
        if request.json_schema is not None:
            payload["format"] = request.json_schema

        options: dict[str, Any] = {}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.num_ctx is not None:
            options["num_ctx"] = int(request.num_ctx)
        if options:
            payload["options"] = options

        return payload

    async def chat(
        self,
        request: ChatRequest,
        cancel_event: asyncio.Event | None = None,
    ) -> ChatResponse:
        self._check_cancelled(cancel_event)
        t0 = time.monotonic()
        payload = await self._build_chat_payload(request, stream=False)
        timeout_sec = request.timeout_sec or self.default_timeout_sec
        session, should_close = self._get_session(timeout_sec)

        try:
            async with session.post(self._url("/api/chat"), json=payload) as resp:
                self._check_cancelled(cancel_event)
                if resp.status == 404:
                    raise ModelNotFoundError(
                        f"Ollama model '{request.model}' not found.",
                        provider=self.name,
                    )
                if resp.status != 200:
                    body = await resp.text()
                    raise ProviderError(
                        f"Ollama /api/chat failed (HTTP {resp.status}): {body[:240]}",
                        provider=self.name,
                    )
                data = await resp.json()
                msg = data.get("message") or {}
                elapsed_ms = (time.monotonic() - t0) * 1000.0
                return ChatResponse(
                    model=str(data.get("model", request.model)),
                    provider=self.name,
                    content=str(msg.get("content", "") or ""),
                    thinking=str(msg.get("thinking", "") or ""),
                    tool_calls=self._parse_tool_calls(msg.get("tool_calls")),
                    done_reason=str(data.get("done_reason", "stop") or "stop"),
                    latency_ms=round(elapsed_ms, 2),
                    first_token_ms=round(elapsed_ms, 2),
                    prompt_tokens=int(data.get("prompt_eval_count", 0) or 0),
                    completion_tokens=int(data.get("eval_count", 0) or 0),
                )
        except ProviderError:
            raise
        except (asyncio.TimeoutError, TimeoutError) as exc:
            raise ProviderTimeoutError(
                f"Ollama request timed out after {timeout_sec}s.",
                provider=self.name,
            ) from exc
        except (aiohttp.ClientConnectorError, OSError) as exc:
            raise ProviderUnavailableError(
                f"Ollama became unavailable at {self.base_url}: {exc}",
                provider=self.name,
            ) from exc
        finally:
            if should_close:
                await session.close()

    async def stream_chat(
        self,
        request: ChatRequest,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[ChatChunk]:
        self._check_cancelled(cancel_event)
        payload = await self._build_chat_payload(request, stream=True)
        timeout_sec = request.timeout_sec or self.default_timeout_sec
        session, should_close = self._get_session(timeout_sec)

        try:
            async with session.post(self._url("/api/chat"), json=payload) as resp:
                if resp.status == 404:
                    raise ModelNotFoundError(
                        f"Ollama model '{request.model}' not found.",
                        provider=self.name,
                    )
                if resp.status != 200:
                    body = await resp.text()
                    raise ProviderError(
                        f"Ollama streaming /api/chat failed (HTTP {resp.status}): {body[:240]}",
                        provider=self.name,
                    )
                async for raw_line in resp.content:
                    self._check_cancelled(cancel_event)
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    msg = data.get("message") or {}
                    yield ChatChunk(
                        content_delta=str(msg.get("content", "") or ""),
                        thinking_delta=str(msg.get("thinking", "") or ""),
                        tool_calls=self._parse_tool_calls(msg.get("tool_calls")),
                        done=bool(data.get("done", False)),
                        done_reason=str(data.get("done_reason", "") or ""),
                    )
                    if data.get("done"):
                        break
        except ProviderError:
            raise
        except (asyncio.TimeoutError, TimeoutError) as exc:
            raise ProviderTimeoutError(
                f"Ollama streaming request timed out after {timeout_sec}s.",
                provider=self.name,
            ) from exc
        except (aiohttp.ClientConnectorError, OSError) as exc:
            raise ProviderUnavailableError(
                f"Ollama connection lost at {self.base_url}: {exc}",
                provider=self.name,
            ) from exc
        finally:
            if should_close:
                await session.close()
