"""Lightweight RMS/energy Voice Activity Detector with barge-in and utterance framing."""

from __future__ import annotations

import struct
from dataclasses import dataclass


@dataclass(frozen=True)
class VADEvent:
    is_speech: bool
    rms: float
    speech_started: bool = False
    utterance_complete: bool = False
    utterance_pcm: bytes = b""


class VoiceActivityDetector:
    """Segments 16 kHz PCM16 audio chunks into complete spoken utterances."""

    def __init__(
        self,
        *,
        energy_threshold: float = 0.015,
        min_speech_chunks: int = 3,
        silence_chunks_to_end: int = 12,
        max_utterance_chunks: int = 400,
    ) -> None:
        self.energy_threshold = energy_threshold
        self.min_speech_chunks = min_speech_chunks
        self.silence_chunks_to_end = silence_chunks_to_end
        self.max_utterance_chunks = max_utterance_chunks

        self._in_speech = False
        self._speech_count = 0
        self._silence_count = 0
        self._buffer = bytearray()

    @staticmethod
    def compute_rms(pcm16_bytes: bytes) -> float:
        if len(pcm16_bytes) < 2:
            return 0.0
        n = len(pcm16_bytes) // 2
        samples = struct.unpack(f"<{n}h", pcm16_bytes[: n * 2])
        mean_sq = sum(s * s for s in samples) / float(n)
        return (mean_sq ** 0.5) / 32768.0

    def reset(self) -> None:
        self._in_speech = False
        self._speech_count = 0
        self._silence_count = 0
        self._buffer.clear()

    def process_chunk(self, pcm16_bytes: bytes) -> VADEvent:
        rms = self.compute_rms(pcm16_bytes)
        is_speech = rms >= self.energy_threshold
        speech_started = False

        if is_speech:
            self._speech_count += 1
            self._silence_count = 0
            self._buffer.extend(pcm16_bytes)
            if not self._in_speech and self._speech_count >= self.min_speech_chunks:
                self._in_speech = True
                speech_started = True
        else:
            if self._in_speech:
                self._silence_count += 1
                self._buffer.extend(pcm16_bytes)
                if self._silence_count >= self.silence_chunks_to_end:
                    pcm = bytes(self._buffer)
                    self.reset()
                    return VADEvent(
                        is_speech=False,
                        rms=rms,
                        speech_started=False,
                        utterance_complete=True,
                        utterance_pcm=pcm,
                    )
            else:
                self._speech_count = 0
                self._buffer.clear()

        if self._in_speech and (len(self._buffer) // max(1, len(pcm16_bytes))) >= self.max_utterance_chunks:
            pcm = bytes(self._buffer)
            self.reset()
            return VADEvent(
                is_speech=is_speech,
                rms=rms,
                speech_started=speech_started,
                utterance_complete=True,
                utterance_pcm=pcm,
            )

        return VADEvent(is_speech=is_speech, rms=rms, speech_started=speech_started)
