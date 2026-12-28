"""Tests for Jothi 2.0 Intelligence Layer: OllamaProvider, ModelRouter, ContextManager."""

from __future__ import annotations

import asyncio
import json
import unittest

from aiohttp import web

from jothi.config import JothiConfig
from jothi.intelligence.base import (
    CapabilityUnsupportedError,
    ChatRequest,
    ChatResponse,
    Message,
    ProviderCancelledError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    ToolDefinition,
)
from jothi.intelligence.capabilities import ModelCapabilities
from jothi.intelligence.context import ContextManager
from jothi.intelligence.providers.mock import MockProvider
from jothi.intelligence.providers.ollama import OllamaProvider
from jothi.intelligence.router import ModelRouter


class FakeOllamaServer:
    """In-process aiohttp server emulating the official Ollama REST API."""

    def __init__(self) -> None:
        self.app = web.Application()
        self.app.router.add_get("/api/version", self.handle_version)
        self.app.router.add_get("/api/tags", self.handle_tags)
        self.app.router.add_post("/api/show", self.handle_show)
        self.app.router.add_post("/api/chat", self.handle_chat)
        self.runner: web.AppRunner | None = None
        self.site: web.TCPSite | None = None
        self.port: int = 0
        self.delay_sec: float = 0.0
        self.last_chat_payload: dict = {}

    async def start(self) -> str:
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await self.site.start()
        self.port = self.site._server.sockets[0].getsockname()[1]
        return "http" + f"://127.0.0.1:{self.port}"

    async def stop(self) -> None:
        if self.runner:
            await self.runner.cleanup()

    async def handle_version(self, request: web.Request) -> web.Response:
        return web.json_response({"version": "0.40.19"})

    async def handle_tags(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "models": [
                    {
                        "name": "qwen2.5:7b",
                        "size": 4_500_000_000,
                        "details": {"family": "qwen2", "parameter_size": "7.6B", "quantization_level": "Q4_K_M"},
                    },
                    {
                        "name": "llava:7b",
                        "size": 4_700_000_000,
                        "details": {"family": "llama", "parameter_size": "7B", "quantization_level": "Q4_0"},
                    },
                ]
            }
        )

    async def handle_show(self, request: web.Request) -> web.Response:
        body = await request.json()
        model = body.get("model", "")
        if "llava" in model:
            caps = ["completion", "vision"]
        else:
            caps = ["completion", "tools"]
        return web.json_response(
            {
                "capabilities": caps,
                "details": {"family": "qwen2" if "qwen" in model else "llama", "parameter_size": "7B"},
                "model_info": {"qwen2.context_length": 32768},
            }
        )

    async def handle_chat(self, request: web.Request) -> web.StreamResponse:
        payload = await request.json()
        self.last_chat_payload = payload
        if self.delay_sec > 0:
            await asyncio.sleep(self.delay_sec)

        if payload.get("stream", True):
            resp = web.StreamResponse(status=200, headers={"Content-Type": "application/x-ndjson"})
            await resp.prepare(request)
            chunks = [
                {"message": {"role": "assistant", "content": "Hello "}, "done": False},
                {"message": {"role": "assistant", "content": "from Ollama!"}, "done": False},
                {"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop"},
            ]
            for c in chunks:
                await resp.write((json.dumps(c) + "\n").encode("utf-8"))
            await resp.write_eof()
            return resp

        if payload.get("tools"):
            return web.json_response(
                {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {"function": {"name": "read_file", "arguments": {"path": "notes.txt"}}}
                        ],
                    },
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": 20,
                    "eval_count": 12,
                }
            )

        return web.json_response(
            {
                "message": {"role": "assistant", "content": "Local Ollama reply."},
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 15,
                "eval_count": 8,
            }
        )


class TestOllamaProvider(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.server = FakeOllamaServer()
        self.base_url = await self.server.start()
        self.provider = OllamaProvider(base_url=self.base_url)

    async def asyncTearDown(self) -> None:
        await self.server.stop()

    async def test_health_and_model_discovery(self) -> None:
        health = await self.provider.health_check()
        self.assertTrue(health.available)
        self.assertEqual(health.version, "0.40.19")

        models = await self.provider.list_models()
        names = [m.name for m in models]
        self.assertEqual(names, ["qwen2.5:7b", "llava:7b"])

    async def test_capability_detection_and_vision_refusal(self) -> None:
        qwen_caps = await self.provider.get_capabilities("qwen2.5:7b")
        self.assertTrue(qwen_caps.tools)
        self.assertFalse(qwen_caps.vision)
        self.assertEqual(qwen_caps.context_length, 32768)

        llava_caps = await self.provider.get_capabilities("llava:7b")
        self.assertTrue(llava_caps.vision)
        self.assertFalse(llava_caps.tools)

        # Vision request on non-vision model must fail explicitly
        req = ChatRequest(
            model="qwen2.5:7b",
            messages=[Message(role="user", content="Describe screen", images=[b"fakejpeg"])],
            stream=False,
        )
        with self.assertRaises(CapabilityUnsupportedError):
            await self.provider.chat(req)

        # Vision request on vision-capable model succeeds with base64 images
        v_req = ChatRequest(
            model="llava:7b",
            messages=[Message(role="user", content="Describe screen", images=[b"fakejpeg"])],
            stream=False,
        )
        v_resp = await self.provider.chat(v_req)
        self.assertEqual(v_resp.content, "Local Ollama reply.")
        self.assertIn("images", self.server.last_chat_payload["messages"][0])

    async def test_streaming_and_tool_calling(self) -> None:
        req = ChatRequest(
            model="qwen2.5:7b",
            messages=[Message(role="user", content="Hi")],
            stream=True,
        )
        deltas: list[str] = []
        async for chunk in self.provider.stream_chat(req):
            if chunk.content_delta:
                deltas.append(chunk.content_delta)
        self.assertEqual("".join(deltas), "Hello from Ollama!")

        t_req = ChatRequest(
            model="qwen2.5:7b",
            messages=[Message(role="user", content="Read notes.txt")],
            tools=[ToolDefinition(name="read_file", description="Read a file", parameters={"type": "object"})],
            stream=False,
            require_tools=True,
        )
        t_resp = await self.provider.chat(t_req)
        self.assertEqual(len(t_resp.tool_calls), 1)
        self.assertEqual(t_resp.tool_calls[0].name, "read_file")
        self.assertEqual(t_resp.tool_calls[0].arguments["path"], "notes.txt")

    async def test_timeout_cancellation_and_unavailable(self) -> None:
        # Pre-warm capability cache so timeout hits /api/chat cleanly
        await self.provider.get_capabilities("qwen2.5:7b")
        self.server.delay_sec = 0.5
        req = ChatRequest(
            model="qwen2.5:7b",
            messages=[Message(role="user", content="Slow")],
            stream=False,
            timeout_sec=0.05,
        )
        with self.assertRaises(ProviderTimeoutError):
            await self.provider.chat(req)

        cancel_event = asyncio.Event()
        cancel_event.set()
        with self.assertRaises(ProviderCancelledError):
            await self.provider.chat(req, cancel_event=cancel_event)

        bad_provider = OllamaProvider(host="127.0.0.1", port=1)
        health = await bad_provider.health_check()
        self.assertFalse(health.available)
        with self.assertRaises(ProviderUnavailableError):
            await bad_provider.list_models()


class TestModelRouterAndContext(unittest.IsolatedAsyncioTestCase):
    async def test_router_never_silently_falls_back_to_cloud(self) -> None:
        cfg = JothiConfig(
            provider="ollama",
            fallback_provider="gemini",
            allow_cloud_fallback=False,
            allow_cloud_screen_upload=False,
        )
        ollama_down = MockProvider(available=False)
        gemini_up = MockProvider(models=["gemini-2.5-flash"], available=True)
        gemini_up.is_local = False
        router = ModelRouter(cfg, {"ollama": ollama_down, "gemini": gemini_up})

        with self.assertRaises(ProviderUnavailableError):
            await router.route()

    async def test_router_blocks_cloud_screen_upload_without_consent(self) -> None:
        cfg = JothiConfig(
            provider="ollama",
            fallback_provider="gemini",
            allow_cloud_fallback=True,
            allow_cloud_screen_upload=False,
        )
        ollama_down = MockProvider(available=False)
        gemini_up = MockProvider(
            models=["gemini-2.5-flash"],
            capabilities=ModelCapabilities(vision=True, tools=True),
            available=True,
        )
        gemini_up.is_local = False
        router = ModelRouter(cfg, {"ollama": ollama_down, "gemini": gemini_up})

        # Text-only fallback succeeds when explicitly opted in
        decision = await router.route(require_vision=False)
        self.assertTrue(decision.is_fallback)

        # Vision fallback is still blocked when allow_cloud_screen_upload=False
        with self.assertRaises(CapabilityUnsupportedError):
            await router.route(require_vision=True)

    def test_context_manager_bounds_history_and_summarizes(self) -> None:
        cm = ContextManager(max_recent_turns=4, max_total_chars=800)
        history = [
            Message(role="user" if i % 2 == 0 else "assistant", content=f"Turn {i}: " + ("x" * 120))
            for i in range(12)
        ]
        snap = cm.build_messages(
            base_system_prompt="You are Jothi.",
            conversation=history,
            user_preferences={"editor": "VS Code"},
            relevant_memories=["User prefers concise answers."],
        )
        self.assertTrue(snap.summary_applied)
        self.assertLessEqual(len(snap.messages), 5)  # system + up to 4 recent
        self.assertIn("EARLIER CONVERSATION SUMMARY", snap.system_prompt)
        self.assertIn("VS Code", snap.system_prompt)


if __name__ == "__main__":
    unittest.main()
