"""Provider-independent VoicePipeline connecting VAD, STT, TTS, and barge-in interruption."""

from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

from jothi.voice.stt import STTBackend
from jothi.voice.tts import SynthesisResult, TTSBackend
from jothi.voice.vad import VoiceActivityDetector

TranscriptCallback = Callable[[str], None | Awaitable[None]]
InterruptCallback = Callable[[], None]
PlaybackCallback = Callable[[SynthesisResult], None]


class VoicePipeline:
    """Decouples speech I/O from any model provider (Ollama or Gemini).

    - Runs VAD on incoming 16 kHz mic chunks.
    - Immediately interrupts TTS playback on barge-in (user starts speaking while Jothi speaks).
    - Emits finalized transcripts to the shared AgentRuntime so typing and speaking share context.
    """

    def __init__(
        self,
        *,
        stt: STTBackend | None = None,
        tts: TTSBackend | None = None,
        vad: VoiceActivityDetector | None = None,
        on_transcript: TranscriptCallback | None = None,
        on_barge_in: InterruptCallback | None = None,
        on_audio_output: PlaybackCallback | None = None,
    ) -> None:
        self.stt = stt
        self.tts = tts
        self.vad = vad or VoiceActivityDetector()
        self._on_transcript = on_transcript
        self._on_barge_in = on_barge_in
        self._on_audio_output = on_audio_output

        self.speaking = False
        self._tts_cancel = asyncio.Event()
        self.barge_in_count = 0

    def interrupt_speaking(self) -> None:
        """Stop active TTS synthesis/playback immediately."""
        if self.speaking:
            self.barge_in_count += 1
        self._tts_cancel.set()
        self.speaking = False
        if self._on_barge_in is not None:
            self._on_barge_in()

    async def feed_mic_chunk(self, pcm16_bytes: bytes) -> str | None:
        """Process one microphone chunk; returns transcribed text when an utterance finishes."""
        ev = self.vad.process_chunk(pcm16_bytes)

        # Barge-in: user begins speaking while assistant is talking
        if ev.speech_started and self.speaking:
            self.interrupt_speaking()

        if ev.utterance_complete and ev.utterance_pcm and self.stt is not None:
            result = await self.stt.transcribe(ev.utterance_pcm, sample_rate=16000)
            clean = result.text.strip()
            if clean:
                if self._on_transcript is not None:
                    maybe = self._on_transcript(clean)
                    if asyncio.iscoroutine(maybe):
                        await maybe
                return clean
        return None

    async def speak(self, text: str, voice: str = "") -> SynthesisResult | None:
        """Synthesize and emit speech output unless interrupted by barge-in."""
        if self.tts is None or not (text or "").strip():
            return None
        self._tts_cancel.clear()
        self.speaking = True
        try:
            res = await self.tts.synthesize(text, voice=voice, cancel_event=self._tts_cancel)
            if self._tts_cancel.is_set() or not res.audio_bytes:
                return None
            if self._on_audio_output is not None:
                self._on_audio_output(res)
            return res
        finally:
            self.speaking = False
