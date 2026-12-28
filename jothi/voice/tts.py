"""Pluggable Text-to-Speech (TTS) backends (EdgeTTSBackend and MockTTS)."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class SynthesisResult:
    audio_bytes: bytes
    mime_type: str = "audio/mpeg"
    backend: str = ""


class TTSBackend(ABC):
    name: str = "base"

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        *,
        voice: str = "",
        cancel_event: asyncio.Event | None = None,
    ) -> SynthesisResult:
        """Convert plain text into playable audio bytes."""


class EdgeTTSBackend(TTSBackend):
    """Lightweight neural TTS using edge-tts with cancellation support."""

    name = "edge_tts"

    def __init__(self, default_voice: str = "en-US-AriaNeural") -> None:
        self.default_voice = default_voice

    async def synthesize(
        self,
        text: str,
        *,
        voice: str = "",
        cancel_event: asyncio.Event | None = None,
    ) -> SynthesisResult:
        clean = (text or "").strip()
        if not clean:
            return SynthesisResult(audio_bytes=b"", backend=self.name)
        import edge_tts  # type: ignore[import-not-found]

        selected_voice = voice.strip() or self.default_voice
        communicate = edge_tts.Communicate(clean, selected_voice)
        buf = bytearray()
        async for chunk in communicate.stream():
            if cancel_event is not None and cancel_event.is_set():
                return SynthesisResult(audio_bytes=b"", backend=self.name)
            if chunk.get("type") == "audio" and chunk.get("data"):
                buf.extend(chunk["data"])
        return SynthesisResult(audio_bytes=bytes(buf), mime_type="audio/mpeg", backend=self.name)


class MockTTS(TTSBackend):
    """Deterministic TTS backend for unit and integration tests."""

    name = "mock_tts"

    def __init__(self) -> None:
        self.spoken_texts: list[str] = []

    async def synthesize(
        self,
        text: str,
        *,
        voice: str = "",
        cancel_event: asyncio.Event | None = None,
    ) -> SynthesisResult:
        if cancel_event is not None and cancel_event.is_set():
            return SynthesisResult(audio_bytes=b"", mime_type="audio/pcm", backend=self.name)
        self.spoken_texts.append(text)
        # Return non-empty mock PCM16 audio proportional to text length
        return SynthesisResult(
            audio_bytes=b"\x01\x00" * max(8, min(512, len(text) * 4)),
            mime_type="audio/pcm",
            backend=self.name,
        )
