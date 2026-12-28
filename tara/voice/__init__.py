"""Tara 2.0 Voice Engine — provider-independent VAD, STT, TTS, and barge-in pipeline."""

from tara.voice.pipeline import VoicePipeline
from tara.voice.stt import FasterWhisperSTT, MockSTT, STTBackend, TranscriptionResult
from tara.voice.tts import EdgeTTSBackend, MockTTS, SynthesisResult, TTSBackend
from tara.voice.vad import VADEvent, VoiceActivityDetector

__all__ = [
    "EdgeTTSBackend",
    "FasterWhisperSTT",
    "MockSTT",
    "MockTTS",
    "STTBackend",
    "SynthesisResult",
    "TTSBackend",
    "TranscriptionResult",
    "VADEvent",
    "VoiceActivityDetector",
    "VoicePipeline",
]
