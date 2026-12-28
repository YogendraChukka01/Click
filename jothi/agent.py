"""Unified Tara Agent — local-first Ollama AgentRuntime + optional Gemini Live compatibility.

Runs on a dedicated background asyncio thread and communicates with the PyQt6
UI thread exclusively via Qt signals so the UI thread is never blocked.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal

from jothi.audio import AudioIO
from jothi.config import JothiConfig
from jothi.controller import DesktopController
from jothi.intelligence.manager import IntelligenceManager
from jothi.memory.manager import MemoryManager
from jothi.perception.analyzer import ScreenPerception
from jothi.runtime.engine import AgentRuntime
from jothi.runtime.metrics import MetricsCollector
from jothi.runtime.persistence import TaskStateStore
from jothi.runtime.verifier import VerificationEngine
from jothi.safety.approval import ApprovalManager, ApprovalRequest, ApprovalResponse
from jothi.safety.audit import AuditLogger
from jothi.safety.permissions import PermissionManager
from jothi.screen import ScreenCapturer
from jothi.tools import create_default_registry
from jothi.tools.executor import ToolExecutor
from jothi.tools.legacy import SYSTEM_PROMPT, build_function_declarations, dispatch_tool
from jothi.voice.pipeline import VoicePipeline
from jothi.voice.stt import FasterWhisperSTT
from jothi.voice.tts import EdgeTTSBackend


class JothiAgent(QObject):
    """Bridges Tara's AgentRuntime (Ollama local-first) or optional Gemini Live with PyQt6 UI."""

    # Existing Jothi 1.0 signals (preserved)
    status_changed = pyqtSignal(str, str)  # (state, detail)
    transcript_received = pyqtSignal(str, str)  # (role: user|assistant|system, text)
    action_logged = pyqtSignal(str, str, bool)  # (tool_name, summary, ok)
    overlay_event = pyqtSignal(dict)
    mic_level = pyqtSignal(float)
    speaker_level = pyqtSignal(float)
    stats_updated = pyqtSignal(float, int)  # (fps_sent, latency_ms)
    error_occurred = pyqtSignal(str)
    session_stopped = pyqtSignal()

    # New Jothi 2.0 signals
    task_updated = pyqtSignal(dict)  # Task Monitor payload
    approval_requested = pyqtSignal(dict)  # ApprovalRequest serialized for UI dialog
    stream_delta = pyqtSignal(str)  # Streaming token updates

    def __init__(self, config: JothiConfig) -> None:
        super().__init__()
        self.config = config
        self.capturer = ScreenCapturer(
            monitor_index=config.monitor_index,
            max_width=config.max_width,
            jpeg_quality=config.jpeg_quality,
            diff_threshold=config.diff_threshold,
        )
        self.controller = DesktopController(
            get_rect=self.capturer.get_monitor_rect,
            on_overlay_event=lambda ev: self.overlay_event.emit(ev),
            allow_control=config.allow_control,
            takeover_sensitivity_px=config.takeover_sensitivity_px,
            action_delay_ms=config.action_delay_ms,
        )
        self.audio = AudioIO(
            on_mic_chunk=self._enqueue_mic_chunk,
            on_mic_level=lambda lv: self.mic_level.emit(lv),
            on_speaker_level=lambda lv: self.speaker_level.emit(lv),
        )
        self.audio.mic_enabled = config.voice_enabled
        self.audio.speaker_enabled = config.speaker_enabled

        # Jothi 2.0 core layers
        self.permissions = PermissionManager(
            policy=config.permission_policy,
            allow_control=config.allow_control,
            allowed_directories=list(config.allowed_directories),
        )
        self.audit = AuditLogger(log_path=config.resolved_audit_log_path())
        self.approvals = ApprovalManager(handler=self._await_ui_approval, timeout_sec=60.0)
        self.registry = create_default_registry(controller=self.controller, capturer=self.capturer)
        self.executor = ToolExecutor(
            registry=self.registry,
            permissions=self.permissions,
            approvals=self.approvals,
            audit=self.audit,
        )
        self.intelligence = IntelligenceManager(config=config)
        self.memory = MemoryManager(db_path=config.resolved_memory_db_path())
        self.task_store = TaskStateStore(db_path=config.resolved_task_db_path())
        self.perception = ScreenPerception(capturer=self.capturer)
        self.verifier = VerificationEngine(capturer=self.capturer, diff_threshold=config.diff_threshold)
        self.metrics = MetricsCollector()
        self.runtime = AgentRuntime(
            intelligence=self.intelligence,
            executor=self.executor,
            memory=self.memory,
            task_store=self.task_store,
            perception=self.perception,
            verifier=self.verifier,
            metrics=self.metrics,
            on_event=self._on_runtime_event,
        )

        # Provider-independent voice pipeline for Ollama mode
        stt_backend = (
            FasterWhisperSTT(model_size=config.stt_model_size)
            if config.stt_backend == "faster_whisper"
            else None
        )
        tts_backend = (
            EdgeTTSBackend(default_voice=config.tts_voice)
            if config.tts_backend == "edge_tts"
            else None
        )
        self.voice_pipeline = VoicePipeline(
            stt=stt_backend,
            tts=tts_backend,
            on_transcript=self._on_voice_transcript,
            on_barge_in=self.audio.clear_playback,
        )

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop_event: asyncio.Event | None = None
        self._mic_queue: asyncio.Queue[bytes] | None = None
        self._text_queue: asyncio.Queue[str] | None = None
        self._pending_approvals: dict[str, asyncio.Future[ApprovalResponse]] = {}
        self._running = False
        self._paused = False
        self._frames_sent_window: list[float] = []
        self._resumption_handle: str | None = None
        self._go_away_received: bool = False

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_paused(self) -> bool:
        return self._paused

    def update_config(self, config: JothiConfig) -> None:
        self.config = config
        self.capturer.monitor_index = config.monitor_index
        self.capturer.max_width = config.max_width
        self.capturer.jpeg_quality = config.jpeg_quality
        self.capturer.diff_threshold = config.diff_threshold
        self.controller.allow_control = config.allow_control
        self.controller.takeover_sensitivity_px = config.takeover_sensitivity_px
        self.controller.action_delay_ms = config.action_delay_ms
        self.audio.mic_enabled = config.voice_enabled
        self.audio.speaker_enabled = config.speaker_enabled
        self.permissions.policy = config.permission_policy
        self.permissions.allow_control = config.allow_control
        self.intelligence.update_config(config)

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.controller.paused = paused
        if paused:
            self.runtime.pause()
            self.voice_pipeline.interrupt_speaking()
            self.audio.clear_playback()
            self.status_changed.emit("paused", "Paused — you have full control")
        else:
            self.runtime.resume()
            if self._running:
                self.capturer.reset_diff()
                self.status_changed.emit("live", f"Ready ({self.config.provider})")
            else:
                self.status_changed.emit("idle", "Ready")

    def emergency_stop(self) -> None:
        """Immediately halt active tasks, tools, and audio playback."""
        self.permissions.trigger_emergency_stop()
        self.runtime.stop_all("Emergency stop triggered by user.")
        self.voice_pipeline.interrupt_speaking()
        self.audio.clear_playback()
        self._paused = True
        self.controller.paused = True
        self.status_changed.emit("paused", "Emergency Stop — you have full control")

    def cancel_active_task(self) -> None:
        self.runtime.stop_all("Cancelled from Task Monitor.")
        self.voice_pipeline.interrupt_speaking()

    def resolve_approval(self, request_id: str, approved: bool, note: str = "") -> None:
        """Called from the Qt UI thread when the user responds to an ApprovalDialog."""
        fut = self._pending_approvals.pop(request_id, None)
        if fut is not None and self._loop is not None and not fut.done():
            resp = ApprovalResponse(request_id=request_id, approved=approved, note=note)
            self._loop.call_soon_threadsafe(fut.set_result, resp)

    async def _await_ui_approval(self, req: ApprovalRequest) -> ApprovalResponse:
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[ApprovalResponse] = loop.create_future()
        self._pending_approvals[req.request_id] = fut
        self.approval_requested.emit(
            {
                "request_id": req.request_id,
                "tool_name": req.tool_name,
                "level": int(req.level),
                "summary": req.summary,
                "arguments": req.arguments,
                "reason": req.reason,
            }
        )
        try:
            return await fut
        finally:
            self._pending_approvals.pop(req.request_id, None)

    def _on_runtime_event(self, event_type: str, payload: dict[str, Any]) -> None:
        if event_type in ("task_state_changed", "plan_created", "step_started", "step_verified", "step_failed"):
            self.task_updated.emit({"event": event_type, **payload})
            state = payload.get("state", "")
            if state == "planning":
                self.status_changed.emit("thinking", "Planning task...")
            elif state == "executing":
                self.status_changed.emit("acting", "Executing step...")
            elif state == "verifying":
                self.status_changed.emit("verifying", "Verifying outcome...")
            elif state == "awaiting_approval":
                self.status_changed.emit("paused", "Awaiting user approval...")
            elif state == "failed":
                self.status_changed.emit("error", payload.get("reason", "Task failed")[:60])
            elif state in ("completed", "cancelled") and self._running:
                self.status_changed.emit("live", f"Live ({self.config.provider})")
        if event_type in ("step_verified", "step_failed"):
            step = payload.get("step") or {}
            self.action_logged.emit(
                str(step.get("tool_name", "step")),
                str(step.get("description", ""))[:40],
                event_type == "step_verified",
            )

    def _on_voice_transcript(self, text: str) -> None:
        self.send_text(text)

    def set_mic_enabled(self, enabled: bool) -> None:
        self.config.voice_enabled = enabled
        self.audio.mic_enabled = enabled

    def set_control_enabled(self, enabled: bool) -> None:
        self.config.allow_control = enabled
        self.controller.allow_control = enabled
        self.permissions.allow_control = enabled

    def send_text(self, text: str) -> None:
        clean = text.strip()
        if not clean:
            return
        self.transcript_received.emit("user", clean)
        if self._loop and self._text_queue and self._running:
            self._loop.call_soon_threadsafe(self._text_queue.put_nowait, clean)

    def start(self) -> None:
        if self._running:
            return

        provider = (self.config.provider or "ollama").strip().lower()
        if provider == "gemini":
            api_key = self.config.resolved_api_key()
            if not api_key:
                self.error_occurred.emit(
                    "No Gemini API key set. Switch to local Ollama in Settings (⚙) or add GEMINI_API_KEY."
                )
                self.status_changed.emit("idle", "API key required for Gemini")
                return

        self.permissions.reset_emergency_stop()
        self._running = True
        self._paused = False
        self.controller.paused = False
        self.status_changed.emit("connecting", f"Starting Tara ({provider})...")
        self._thread = threading.Thread(target=self._run_thread, args=(provider,), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self.runtime.stop_all("Session stopped.")
        self.voice_pipeline.interrupt_speaking()
        self.audio.stop()
        if self._loop and self._stop_event:
            self._loop.call_soon_threadsafe(self._stop_event.set)
        self.status_changed.emit("idle", "Stopped")
        self.overlay_event.emit({"type": "clear"})

    def _enqueue_mic_chunk(self, pcm_bytes: bytes) -> None:
        if self._paused or not self._running:
            return
        if self._loop and self._mic_queue:
            def _push() -> None:
                q = self._mic_queue
                if q is None:
                    return
                if q.full():
                    with contextlib.suppress(asyncio.QueueEmpty):
                        q.get_nowait()
                with contextlib.suppress(asyncio.QueueFull):
                    q.put_nowait(pcm_bytes)

            try:
                self._loop.call_soon_threadsafe(_push)
            except RuntimeError:
                pass

    def _run_thread(self, provider: str) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._stop_event = asyncio.Event()
        self._mic_queue = asyncio.Queue(maxsize=40)
        self._text_queue = asyncio.Queue()

        try:
            if provider == "gemini":
                loop.run_until_complete(self._gemini_live_session(self.config.resolved_api_key()))
            else:
                loop.run_until_complete(self._local_agent_session())
        except Exception as exc:
            self.error_occurred.emit(str(exc))
            self.status_changed.emit("error", f"Error: {str(exc)[:60]}")
        finally:
            self.audio.stop()
            self._running = False
            self.status_changed.emit("idle", "Ready")
            self.session_stopped.emit()
            with contextlib.suppress(Exception):
                loop.close()
            self._loop = None

    async def _local_agent_session(self) -> None:
        """Primary Jothi 2.0 local-first session powered by Ollama + AgentRuntime."""
        health = await self.intelligence.check_health(self.config.provider)
        if not health.available:
            self.error_occurred.emit(health.detail)
            self.status_changed.emit("error", "Local model unavailable")
            return

        model_label = self.config.ollama_model or "auto"
        self.status_changed.emit("live", f"Local Ollama ({model_label}) — Ready")
        self.transcript_received.emit(
            "system",
            f"Connected locally: {health.detail}. Type or speak a goal anytime.",
        )

        # Report any recoverable unfinished tasks from prior crash/restart
        recoverable = self.runtime.list_recoverable_tasks()
        if recoverable:
            self.transcript_received.emit(
                "system",
                f"Found {len(recoverable)} unfinished task(s) from a previous session.",
            )

        self.audio.start()
        if self.audio.last_error:
            self.transcript_received.emit("system", f"Audio notice: {self.audio.last_error}")

        tasks = [
            asyncio.create_task(self._local_text_loop()),
            asyncio.create_task(self._local_voice_loop()),
            asyncio.create_task(self._stop_event.wait()),
        ]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await t
        for t in done:
            if t.exception():
                raise t.exception()

    async def _local_text_loop(self) -> None:
        assert self._text_queue is not None
        while self._running:
            text = await self._text_queue.get()
            if not self._running:
                return
            self.status_changed.emit("thinking", "Thinking...")
            record = await self.runtime.handle_user_input(
                text,
                stream_callback=lambda delta: self.stream_delta.emit(delta),
            )
            if record.response_text:
                self.transcript_received.emit("assistant", record.response_text)
                if self.config.speaker_enabled and self.voice_pipeline.tts is not None:
                    self.status_changed.emit("speaking", "Speaking...")
                    with contextlib.suppress(Exception):
                        await self.voice_pipeline.speak(record.response_text, voice=self.config.tts_voice)
            if self._running and not self._paused:
                self.status_changed.emit("live", f"Local Ollama ({self.config.ollama_model or 'auto'}) — Ready")

    async def _local_voice_loop(self) -> None:
        assert self._mic_queue is not None
        while self._running:
            chunk = await self._mic_queue.get()
            if self._paused or not self.config.voice_enabled:
                continue
            with contextlib.suppress(Exception):
                await self.voice_pipeline.feed_mic_chunk(chunk)

    async def _gemini_live_session(self, api_key: str) -> None:
        """Optional Jothi 1.0 Gemini Live compatibility session (lazy SDK import)."""
        from google import genai  # type: ignore[import-not-found]
        from google.genai import types  # type: ignore[import-not-found]

        client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        self.audio.start()
        sys_text = SYSTEM_PROMPT
        if self.config.system_prompt_extra.strip():
            sys_text += "\n\nUSER INSTRUCTIONS:\n" + self.config.system_prompt_extra.strip()

        live_cfg = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            system_instruction=types.Content(parts=[types.Part(text=sys_text)]),
            tools=[types.Tool(function_declarations=build_function_declarations())],
        )

        async with client.aio.live.connect(model=self.config.model, config=live_cfg) as session:
            self.status_changed.emit("live", f"Gemini Live ({self.config.model})")
            self.transcript_received.emit("system", f"Connected to optional Gemini Live ({self.config.model})")
            assert self._stop_event is not None
            await self._stop_event.wait()


# Primary Tara alias (preserves JothiAgent for backward compatibility)
TaraAgent = JothiAgent
