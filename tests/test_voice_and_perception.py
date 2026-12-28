"""Tests for Jothi 2.0 Voice Engine (VAD, pipeline, barge-in) and Screen Perception."""

from __future__ import annotations

import struct
import unittest

from jothi.config import JothiConfig
from jothi.intelligence.base import ChatResponse
from jothi.intelligence.capabilities import ModelCapabilities
from jothi.intelligence.manager import IntelligenceManager
from jothi.intelligence.providers.mock import MockProvider
from jothi.perception.analyzer import ScreenPerception
from jothi.voice.pipeline import VoicePipeline
from jothi.voice.stt import STTBackend, TranscriptionResult
from jothi.voice.tts import SynthesisResult, TTSBackend
from jothi.voice.vad import VoiceActivityDetector


def _make_pcm(amplitude: int, samples: int = 320) -> bytes:
    return struct.pack(f"<{samples}h", *([amplitude] * samples))


class _DummySTT(STTBackend):
    async def transcribe(self, pcm_16khz: bytes, sample_rate: int = 16000) -> TranscriptionResult:
        return TranscriptionResult(text="open notepad")


class _DummyTTS(TTSBackend):
    async def synthesize(self, text: str, voice: str = "", cancel_event=None) -> SynthesisResult:
        return SynthesisResult(audio_bytes=b"audio-bytes-" + text.encode("utf-8"))


class _DummyFrame:
    def __init__(self) -> None:
        self.jpeg_bytes = b"\xff\xd8\xff\xe0fakejpeg"
        self.width = 1280
        self.height = 720
        self.diff_score = 0.05


class _DummyCapturer:
    def capture(self, *args, **kwargs) -> _DummyFrame:
        return _DummyFrame()


class TestVoiceAndPerception(unittest.IsolatedAsyncioTestCase):
    async def test_vad_detects_speech_and_utterance_completion(self) -> None:
        vad = VoiceActivityDetector(energy_threshold=0.05, min_speech_chunks=2, silence_chunks_to_end=2)
        loud = _make_pcm(8000)
        quiet = _make_pcm(0)

        ev1 = vad.process_chunk(loud)
        self.assertTrue(ev1.is_speech)
        ev2 = vad.process_chunk(loud)
        self.assertTrue(ev2.speech_started)

        vad.process_chunk(quiet)
        ev_end = vad.process_chunk(quiet)
        self.assertTrue(ev_end.utterance_complete)
        self.assertGreater(len(ev_end.utterance_pcm), 0)

    async def test_voice_pipeline_barge_in_and_transcript(self) -> None:
        transcripts: list[str] = []
        barged_in: list[bool] = []

        vad = VoiceActivityDetector(energy_threshold=0.05, min_speech_chunks=2, silence_chunks_to_end=2)
        pipeline = VoicePipeline(
            stt=_DummySTT(),
            tts=_DummyTTS(),
            vad=vad,
            on_transcript=lambda t: transcripts.append(t),
            on_barge_in=lambda: barged_in.append(True),
        )

        # Simulate speaking state so loud mic triggers barge-in
        pipeline.speaking = True
        loud = _make_pcm(9000)
        quiet = _make_pcm(0)
        await pipeline.feed_mic_chunk(loud)
        await pipeline.feed_mic_chunk(loud)
        self.assertTrue(barged_in)
        self.assertFalse(pipeline.speaking)

        await pipeline.feed_mic_chunk(quiet)
        text = await pipeline.feed_mic_chunk(quiet)
        self.assertEqual(text, "open notepad")
        self.assertEqual(transcripts, ["open notepad"])

    async def test_screen_perception_honest_on_non_vision_and_grounded_on_vision(self) -> None:
        perception = ScreenPerception(capturer=_DummyCapturer())

        # Non-vision model must not claim to inspect screenshot pixels
        non_vision = MockProvider(
            models=["qwen2.5:7b"],
            capabilities=ModelCapabilities(vision=False, tools=True),
        )
        intel_no_vis = IntelligenceManager(JothiConfig(provider="mock"), providers={"mock": non_vision})
        desc_no_vis, _ = await perception.describe_screen(intel_no_vis)
        self.assertIn("vision", desc_no_vis.lower())

        # Vision-capable model inspects screenshot
        vision = MockProvider(
            models=["llava:7b"],
            capabilities=ModelCapabilities(vision=True, tools=False),
            responses=[ChatResponse(model="llava:7b", provider="mock", content="I see a code editor open.")],
        )
        intel_vis = IntelligenceManager(JothiConfig(provider="mock"), providers={"mock": vision})
        desc_vis, _ = await perception.describe_screen(intel_vis)
        self.assertIn("code editor", desc_vis)


if __name__ == "__main__":
    unittest.main()
