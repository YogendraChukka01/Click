"""Pluggable Speech-to-Text (STT) backends (FasterWhisperSTT and MockSTT)."""

from __future__ import annotations

import asyncio
import io
import wave
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    language: str = "en"
    backend: str = ""
    confidence: float = 1.0


class STTBackend(ABC):
    name: str = "base"

    @abstractmethod
    async def transcribe(self, pcm16_bytes: bytes, sample_rate: int = 16000) -> TranscriptionResult:
        """Transcribe 16-bit mono PCM audio into text."""


class FasterWhisperSTT(STTBackend):
    """Local offline Speech-to-Text powered by faster-whisper (lazy model load)."""

    name = "faster_whisper"

    def __init__(self, model_size: str = "base", device: str = "cpu", compute_type: str = "int8") -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model = None

    def _get_model(self):
        if self._model is None:
            from faster_whisper import WhisperModel  # type: ignore[import-not-found]

            self._model = WhisperModel(self.model_size, device=self.device, compute_type=self.compute_type)
        return self._model

    @staticmethod
    def _pcm_to_wav_buffer(pcm16_bytes: bytes, sample_rate: int) -> io.BytesIO:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm16_bytes)
        buf.seek(0)
        return buf

    async def transcribe(self, pcm16_bytes: bytes, sample_rate: int = 16000) -> TranscriptionResult:
        if not pcm16_bytes:
            return TranscriptionResult(text="", backend=self.name)

        def _run() -> TranscriptionResult:
            model = self._get_model()
            wav_buf = self._pcm_to_wav_buffer(pcm16_bytes, sample_rate)
            segments, info = model.transcribe(wav_buf, beam_size=1)
            text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
            lang = getattr(info, "language", "en") or "en"
            return TranscriptionResult(text=text, language=lang, backend=self.name)

        return await asyncio.to_thread(_run)


class MockSTT(STTBackend):
    """Deterministic STT backend for automated tests."""

    name = "mock_stt"

    def __init__(self, transcripts: list[str] | None = None) -> None:
        self._queue: deque[str] = deque(transcripts or [])
        self.calls: int = 0

    def enqueue(self, text: str) -> None:
        self._queue.append(text)

    async def transcribe(self, pcm16_bytes: bytes, sample_rate: int = 16000) -> TranscriptionResult:
        self.calls += 1
        text = self._queue.popleft() if self._queue else ""
        return TranscriptionResult(text=text, language="en", backend=self.name)
