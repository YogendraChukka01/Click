"""Full-duplex real-time audio I/O for Gemini Live API.

Input : 16 kHz mono 16-bit little-endian PCM (microphone)
Output: 24 kHz mono 16-bit little-endian PCM (speaker)
"""

from __future__ import annotations

import asyncio
import collections
import threading
import time
from typing import Callable

import numpy as np
import sounddevice as sd

INPUT_SAMPLE_RATE = 16000
OUTPUT_SAMPLE_RATE = 24000
CHANNELS = 1
INPUT_CHUNK_SAMPLES = 640  # 40 ms @ 16 kHz for crisper barge-in & wave sync


class AudioIO:
    """Manages mic capture and interruptible speaker playback."""

    def __init__(
        self,
        on_mic_chunk: Callable[[bytes], None] | None = None,
        on_mic_level: Callable[[float], None] | None = None,
        on_speaker_level: Callable[[float], None] | None = None,
    ) -> None:
        self._on_mic_chunk = on_mic_chunk
        self._on_mic_level = on_mic_level
        self._on_speaker_level = on_speaker_level

        self.mic_enabled = True
        self.speaker_enabled = True

        self._in_stream: sd.InputStream | None = None
        self._out_stream: sd.OutputStream | None = None
        self._play_lock = threading.Lock()
        self._play_buffer = bytearray()
        self._speaker_active_until = 0.0
        self._running = False
        self._mic_error: str | None = None
        self._out_error: str | None = None

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def last_error(self) -> str | None:
        return self._mic_error or self._out_error

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._mic_error = None
        self._out_error = None

        try:
            self._in_stream = sd.InputStream(
                samplerate=INPUT_SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                blocksize=INPUT_CHUNK_SAMPLES,
                callback=self._input_callback,
            )
            self._in_stream.start()
        except Exception as exc:
            self._mic_error = f"Microphone unavailable: {exc}"
            self._in_stream = None

        try:
            self._out_stream = sd.OutputStream(
                samplerate=OUTPUT_SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                blocksize=1200,  # 50 ms @ 24 kHz
                callback=self._output_callback,
            )
            self._out_stream.start()
        except Exception as exc:
            self._out_error = f"Speaker unavailable: {exc}"
            self._out_stream = None

    def stop(self) -> None:
        self._running = False
        if self._in_stream is not None:
            try:
                self._in_stream.stop()
                self._in_stream.close()
            except Exception:
                pass
            self._in_stream = None
        if self._out_stream is not None:
            try:
                self._out_stream.stop()
                self._out_stream.close()
            except Exception:
                pass
            self._out_stream = None
        self.clear_playback()

    def push_audio(self, pcm24k_bytes: bytes) -> None:
        """Queue 24 kHz 16-bit LE mono PCM audio for playback."""
        if not self.speaker_enabled or not pcm24k_bytes:
            return
        with self._play_lock:
            self._play_buffer.extend(pcm24k_bytes)

    def clear_playback(self) -> None:
        """Immediately flush queued playback audio (used on barge-in/interrupt)."""
        with self._play_lock:
            self._play_buffer.clear()
        if self._on_speaker_level:
            self._on_speaker_level(0.0)

    def _input_callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:
        if not self._running or not self.mic_enabled:
            if self._on_mic_level:
                self._on_mic_level(0.0)
            return
        samples = indata[:, 0] if indata.ndim > 1 else indata
        rms = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2))) / 32768.0
        level = min(1.0, rms * 6.0)
        # Gentle echo guard: while Jothi is speaking, suppress very quiet speaker bleed
        # so it doesn't corrupt transcription, while loud clear user speech still barges in.
        if time.monotonic() < self._speaker_active_until and rms < 0.025:
            if self._on_mic_level:
                self._on_mic_level(0.0)
            return
        if self._on_mic_level:
            self._on_mic_level(level)
        if self._on_mic_chunk:
            self._on_mic_chunk(indata.tobytes())

    def _output_callback(self, outdata: np.ndarray, frames: int, time_info, status) -> None:
        bytes_needed = frames * 2  # int16 mono
        with self._play_lock:
            available = len(self._play_buffer)
            if available >= bytes_needed:
                chunk = bytes(self._play_buffer[:bytes_needed])
                del self._play_buffer[:bytes_needed]
            elif available > 0:
                chunk = bytes(self._play_buffer) + b"\x00" * (bytes_needed - available)
                self._play_buffer.clear()
            else:
                chunk = b"\x00" * bytes_needed

        arr = np.frombuffer(chunk, dtype=np.int16)
        outdata[:, 0] = arr
        rms = float(np.sqrt(np.mean(arr.astype(np.float32) ** 2))) / 32768.0
        if rms > 0.008:
            self._speaker_active_until = time.monotonic() + 0.18
        if self._on_speaker_level:
            self._on_speaker_level(min(1.0, rms * 6.0))
