"""Real-time Gemini Live API agent loop for Jothi.

Runs on a dedicated background asyncio thread and communicates with the PyQt6
UI thread exclusively via Qt signals.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from typing import Any

from google import genai
from google.genai import types
from PyQt6.QtCore import QObject, pyqtSignal

from jothi.audio import AudioIO
from jothi.config import JothiConfig
from jothi.controller import DesktopController
from jothi.screen import ScreenCapturer
from jothi.tools import SYSTEM_PROMPT, build_function_declarations, dispatch_tool


class JothiAgent(QObject):
    """Bridges Gemini Live API (gemini-4-live) with screen, audio, overlay, and input."""

    status_changed = pyqtSignal(str, str)  # (state, detail)
    transcript_received = pyqtSignal(str, str)  # (role: user|assistant|system, text)
    action_logged = pyqtSignal(str, str, bool)  # (tool_name, summary, ok)
    overlay_event = pyqtSignal(dict)
    mic_level = pyqtSignal(float)
    speaker_level = pyqtSignal(float)
    stats_updated = pyqtSignal(float, int)  # (fps_sent, latency_ms)
    error_occurred = pyqtSignal(str)
    session_stopped = pyqtSignal()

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

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop_event: asyncio.Event | None = None
        self._mic_queue: asyncio.Queue[bytes] | None = None
        self._text_queue: asyncio.Queue[str] | None = None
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

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.controller.paused = paused
        if paused:
            self.audio.clear_playback()
            self.status_changed.emit("paused", "Paused — you have full control")
        else:
            if self._running:
                self.capturer.reset_diff()
                self.status_changed.emit("live", "Live — watching screen & listening")
            else:
                self.status_changed.emit("idle", "Ready")

    def set_mic_enabled(self, enabled: bool) -> None:
        self.config.voice_enabled = enabled
        self.audio.mic_enabled = enabled

    def set_control_enabled(self, enabled: bool) -> None:
        self.config.allow_control = enabled
        self.controller.allow_control = enabled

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
        api_key = self.config.resolved_api_key()
        if not api_key:
            self.error_occurred.emit(
                "No Gemini API key set. Open Settings (⚙) and add your GEMINI_API_KEY, or try Demo Mode!"
            )
            self.status_changed.emit("idle", "API key required")
            return

        self._running = True
        self._paused = False
        self.controller.paused = False
        self.status_changed.emit("connecting", f"Connecting to {self.config.model}...")
        self._thread = threading.Thread(target=self._run_thread, args=(api_key,), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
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

    @staticmethod
    def _is_transient_disconnect(exc: Exception) -> bool:
        """Return True for recoverable WebSocket/network drops (e.g. 1006, 1011)."""
        err_l = str(exc).lower()
        non_retryable = (
            "1007",
            "1008",
            "api key",
            "unauthenticated",
            "permission",
            "quota",
            "invalid",
            "unsupported",
            "not found",
            "unknown field",
        )
        if any(tok in err_l for tok in non_retryable):
            return False
        retryable = (
            "1006",
            "1011",
            "abnormal closure",
            "connection closed",
            "connectionclosed",
            "connection reset",
            "broken pipe",
            "timed out",
            "timeout",
            "eof",
            "goaway",
            "go_away",
            "internal error",
            "service unavailable",
        )
        return any(tok in err_l for tok in retryable)

    def _build_live_config(
        self,
        safe_fallback: bool = False,
        resumption_handle: str | None = None,
    ) -> types.LiveConnectConfig:
        sys_text = SYSTEM_PROMPT
        if self.config.system_prompt_extra.strip():
            sys_text += "\n\nUSER INSTRUCTIONS:\n" + self.config.system_prompt_extra.strip()

        kwargs: dict[str, Any] = {
            "response_modalities": ["AUDIO"],
            "system_instruction": types.Content(parts=[types.Part(text=sys_text)]),
            "tools": [types.Tool(function_declarations=build_function_declarations())],
            "input_audio_transcription": types.AudioTranscriptionConfig(),
            "output_audio_transcription": types.AudioTranscriptionConfig(),
            "session_resumption": types.SessionResumptionConfig(handle=resumption_handle),
        }

        if not safe_fallback:
            kwargs["context_window_compression"] = types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()
            )
            kwargs["media_resolution"] = types.MediaResolution.MEDIA_RESOLUTION_HIGH
            kwargs["realtime_input_config"] = types.RealtimeInputConfig(
                turn_coverage=types.TurnCoverage.TURN_INCLUDES_AUDIO_ACTIVITY_AND_ALL_VIDEO,
                automatic_activity_detection=types.AutomaticActivityDetection(
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                    prefix_padding_ms=250,
                    silence_duration_ms=650,
                ),
            )

        if self.config.voice_name:
            kwargs["speech_config"] = types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.config.voice_name)
                )
            )

        if self.config.thinking_level and self.config.thinking_level.lower() in ("low", "medium", "high"):
            kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_level=self.config.thinking_level.lower()
            )

        if self.config.proactive_video:
            kwargs["proactivity"] = types.ProactivityConfig(proactive_video=True)

        return types.LiveConnectConfig(**kwargs)

    def _run_thread(self, api_key: str) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._stop_event = asyncio.Event()
        self._mic_queue = asyncio.Queue(maxsize=40)
        self._text_queue = asyncio.Queue()

        try:
            loop.run_until_complete(self._session_main(api_key))
        except Exception as exc:
            print(f"[Jothi] Session error: {exc}", flush=True)
            self.error_occurred.emit(str(exc))
        finally:
            self.audio.stop()
            self._running = False
            self.status_changed.emit("idle", "Ready")
            self.session_stopped.emit()
            with contextlib.suppress(Exception):
                loop.close()
            self._loop = None

    async def _sleep_or_stop(self, seconds: float) -> bool:
        """Sleep for `seconds` unless stopped; return True if still running."""
        if not self._running or not self._stop_event:
            return False
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=seconds)
            return False
        except asyncio.TimeoutError:
            return self._running

    async def _session_main(self, api_key: str) -> None:
        # IMPORTANT: Live API requires v1beta
        client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        self._resumption_handle = None
        safe_fallback = False
        greeted = False
        reconnect_attempts = 0
        max_reconnects = 5

        self.audio.start()
        if self.audio.last_error:
            self.transcript_received.emit("system", f"Audio notice: {self.audio.last_error}")

        while self._running and not (self._stop_event and self._stop_event.is_set()):
            self._go_away_received = False
            resuming = bool(self._resumption_handle)
            config = self._build_live_config(
                safe_fallback=safe_fallback,
                resumption_handle=self._resumption_handle,
            )
            connected_at: float | None = None
            try:
                async with client.aio.live.connect(model=self.config.model, config=config) as session:
                    connected_at = time.monotonic()
                    send_greeting = not greeted and not resuming
                    greeted = True
                    await self._run_session_tasks(session, send_greeting=send_greeting, resumed=resuming)

                if not self._running or (self._stop_event and self._stop_event.is_set()):
                    break
                if self._go_away_received:
                    reconnect_attempts = 0
                    if not await self._sleep_or_stop(0.5):
                        break
                    continue
                break
            except Exception as exc:
                if not self._running or (self._stop_event and self._stop_event.is_set()):
                    break
                if connected_at is not None and (time.monotonic() - connected_at) > 15.0:
                    reconnect_attempts = 0

                err_l = str(exc).lower()
                if not safe_fallback and any(
                    tok in err_l for tok in ("1007", "invalid", "unsupported", "not found", "unknown field")
                ):
                    print(f"[Jothi] Retrying with compatible Live config after: {exc}", flush=True)
                    self.transcript_received.emit(
                        "system",
                        "Retrying with compatible Live API config...",
                    )
                    safe_fallback = True
                    self._resumption_handle = None
                    continue

                if self._is_transient_disconnect(exc) and reconnect_attempts < max_reconnects:
                    reconnect_attempts += 1
                    delay = min(1.0 * (2 ** (reconnect_attempts - 1)), 8.0)
                    print(
                        f"[Jothi] Transient disconnect ({exc}); reconnecting "
                        f"{reconnect_attempts}/{max_reconnects} in {delay:.1f}s...",
                        flush=True,
                    )
                    self.status_changed.emit(
                        "connecting",
                        f"Reconnecting ({reconnect_attempts}/{max_reconnects})...",
                    )
                    self.transcript_received.emit(
                        "system",
                        f"Connection dropped — reconnecting ({reconnect_attempts}/{max_reconnects})...",
                    )
                    if not await self._sleep_or_stop(delay):
                        break
                    continue

                raise

    async def _run_session_tasks(
        self,
        session,
        send_greeting: bool = True,
        resumed: bool = False,
    ) -> None:
        self.status_changed.emit("live", "Live — watching screen & listening")
        if resumed:
            self.transcript_received.emit("system", f"Reconnected to {self.config.model} (session resumed)")
        else:
            self.transcript_received.emit("system", f"Connected to {self.config.model} (v1beta)")

        # Send a warm, personalized introduction when starting a fresh voice session
        if send_greeting and self._text_queue is not None and self._text_queue.empty():
            with contextlib.suppress(Exception):
                await session.send_realtime_input(
                    text=(
                        "Please briefly greet the user warmly in 1-2 friendly sentences, "
                        "introduce yourself as Jothi, and ask how you can help them today."
                    )
                )

        tasks = [
            asyncio.create_task(self._receive_loop(session)),
            asyncio.create_task(self._video_loop(session)),
            asyncio.create_task(self._audio_loop(session)),
            asyncio.create_task(self._text_loop(session)),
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

    async def _video_loop(self, session) -> None:
        first_frame = True
        while self._running:
            interval = 1.0 / max(0.25, min(5.0, float(self.config.fps)))
            t0 = time.monotonic()
            if not self._paused:
                frame = await asyncio.to_thread(
                    self.capturer.capture,
                    first_frame,
                    self.config.show_grid_to_model,
                    None,
                )
                if frame is not None:
                    first_frame = False
                    await session.send_realtime_input(
                        video=types.Blob(data=frame.jpeg_bytes, mime_type="image/jpeg")
                    )
                    now = time.monotonic()
                    self._frames_sent_window = [ts for ts in self._frames_sent_window if now - ts < 5.0]
                    self._frames_sent_window.append(now)
                    fps_actual = len(self._frames_sent_window) / 5.0
                    self.stats_updated.emit(fps_actual, int((now - t0) * 1000))
            elapsed = time.monotonic() - t0
            await asyncio.sleep(max(0.05, interval - elapsed))

    async def _audio_loop(self, session) -> None:
        assert self._mic_queue is not None
        while self._running:
            chunk = await self._mic_queue.get()
            if self._paused or not self.config.voice_enabled:
                continue
            await session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
            )

    async def _text_loop(self, session) -> None:
        assert self._text_queue is not None
        while self._running:
            text = await self._text_queue.get()
            # Force a fresh screenshot when user sends a text command
            frame = await asyncio.to_thread(
                self.capturer.capture,
                True,
                self.config.show_grid_to_model,
                None,
            )
            if frame is not None:
                await session.send_realtime_input(
                    video=types.Blob(data=frame.jpeg_bytes, mime_type="image/jpeg")
                )
            await session.send_realtime_input(text=text)

    async def _receive_loop(self, session) -> None:
        user_buf = ""
        ai_buf = ""
        while self._running:
            async for message in session.receive():
                if not self._running:
                    return

                resumption_update = getattr(message, "session_resumption_update", None)
                if resumption_update is not None:
                    new_handle = getattr(resumption_update, "new_handle", None)
                    if getattr(resumption_update, "resumable", False) and new_handle:
                        self._resumption_handle = new_handle

                if getattr(message, "go_away", None):
                    tl = getattr(message.go_away, "time_left", "")
                    self._go_away_received = True
                    self.transcript_received.emit("system", f"Server GoAway ({tl}); reconnecting...")
                    return

                sc = message.server_content
                if sc:
                    if sc.interrupted:
                        self.audio.clear_playback()
                        self.transcript_received.emit("system", "Interrupted — listening...")

                    if sc.model_turn and sc.model_turn.parts:
                        for part in sc.model_turn.parts:
                            if part.inline_data and part.inline_data.data:
                                self.audio.push_audio(part.inline_data.data)

                    if sc.input_transcription and sc.input_transcription.text:
                        user_buf += sc.input_transcription.text
                    if sc.output_transcription and sc.output_transcription.text:
                        ai_buf += sc.output_transcription.text

                    if sc.turn_complete:
                        if user_buf.strip():
                            self.transcript_received.emit("user", user_buf.strip())
                            user_buf = ""
                        if ai_buf.strip():
                            self.transcript_received.emit("assistant", ai_buf.strip())
                            ai_buf = ""

                if message.tool_call and message.tool_call.function_calls:
                    if user_buf.strip():
                        self.transcript_received.emit("user", user_buf.strip())
                        user_buf = ""
                    responses: list[types.FunctionResponse] = []
                    for call in message.tool_call.function_calls:
                        # Human-in-the-loop takeover guard
                        if (
                            call.name in ("click", "drag", "scroll", "type_text", "hotkey")
                            and self.controller.check_user_takeover()
                        ):
                            self.set_paused(True)
                            self.transcript_received.emit(
                                "system",
                                "Mouse takeover detected — paused so you stay in control.",
                            )
                            res = {"ok": False, "error": "User moved the mouse to take over. Wait until resumed."}
                        else:
                            args = dict(call.args) if call.args else {}
                            res = await asyncio.to_thread(dispatch_tool, self.controller, call.name, args)

                            if call.name == "zoom_region" and res.get("ok"):
                                crop_frame, (x1_n, y1_n, x2_n, y2_n) = await asyncio.to_thread(
                                    self.capturer.capture_crop,
                                    res["x"],
                                    res["y"],
                                    res["width"],
                                    res["height"],
                                )
                                await session.send_realtime_input(
                                    video=types.Blob(data=crop_frame.jpeg_bytes, mime_type="image/jpeg")
                                )
                                res["bounds_norm"] = [round(x1_n, 1), round(y1_n, 1), round(x2_n, 1), round(y2_n, 1)]
                                res["note"] = "Zoomed native-resolution frame sent with GLOBAL 0..1000 labels."
                            elif (
                                self.config.post_action_verify
                                and res.get("ok")
                                and call.name in ("click", "drag", "scroll", "type_text", "press_key", "hotkey")
                            ):
                                await asyncio.sleep(0.18)
                                marker = self.controller.last_click_norm if call.name == "click" else None
                                verify_frame = await asyncio.to_thread(
                                    self.capturer.capture,
                                    True,
                                    self.config.show_grid_to_model,
                                    marker,
                                )
                                if verify_frame is not None:
                                    await session.send_realtime_input(
                                        video=types.Blob(data=verify_frame.jpeg_bytes, mime_type="image/jpeg")
                                    )
                                    res["screen_changed"] = bool(verify_frame.diff_score >= self.config.diff_threshold)
                                    res["diff_score"] = round(verify_frame.diff_score, 4)

                        summary = self._summarize_call(call.name, call.args or {})
                        self.action_logged.emit(call.name, summary, bool(res.get("ok", False)))
                        responses.append(
                            types.FunctionResponse(
                                id=call.id,
                                name=call.name,
                                response=res,
                            )
                        )
                    await session.send_tool_response(function_responses=responses)

    @staticmethod
    def _summarize_call(name: str, args: dict[str, Any]) -> str:
        if name == "click":
            return f"({int(args.get('x', 0))}, {int(args.get('y', 0))}) {args.get('button', 'left')}"
        if name == "zoom_region":
            return f"({int(args.get('x', 0))}, {int(args.get('y', 0))}) zoom"
        if name == "type_text":
            txt = str(args.get("text", ""))
            return f'"{txt[:32]}"'
        if name == "hotkey":
            return "+".join(str(k) for k in args.get("keys", []))
        if name == "highlight_region":
            return str(args.get("label", "region"))
        if name == "show_annotation":
            return str(args.get("text", ""))[:32]
        if name == "open_app":
            return str(args.get("app_name", ""))
        return ", ".join(f"{k}={v}" for k, v in list(args.items())[:2])
