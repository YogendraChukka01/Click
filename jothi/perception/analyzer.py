"""ScreenPerception combining screen capture, window metadata, optional OCR, and vision models."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from jothi.intelligence.base import CapabilityUnsupportedError, Message
from jothi.intelligence.manager import IntelligenceManager
from jothi.perception.ocr import OCREngine
from jothi.perception.windows_ui import WindowInfo, get_active_window_info, list_open_windows


@dataclass
class ScreenObservation:
    """Structured snapshot of what is currently visible on the user's desktop."""

    active_window: WindowInfo | None = None
    open_windows: list[WindowInfo] = field(default_factory=list)
    screenshot_bytes: bytes | None = None
    width: int = 0
    height: int = 0
    diff_score: float = 0.0
    ocr_text: str = ""

    def summary_text(self) -> str:
        lines: list[str] = []
        if self.active_window:
            lines.append(f"Active window: {self.active_window.title}")
        if self.open_windows:
            titles = [w.title for w in self.open_windows[:10]]
            lines.append("Visible windows: " + ", ".join(titles))
        if self.ocr_text:
            lines.append(f"Visible OCR text excerpt: {self.ocr_text[:400]}")
        return "\n".join(lines) if lines else "No window metadata available."


class ScreenPerception:
    """Grounded screen observation and multimodal analysis."""

    def __init__(
        self,
        capturer: Any | None = None,
        ocr: OCREngine | None = None,
    ) -> None:
        self.capturer = capturer
        self.ocr = ocr or OCREngine()

    async def observe(
        self,
        *,
        capture_screenshot: bool = True,
        show_grid: bool = False,
        run_ocr: bool = False,
    ) -> ScreenObservation:
        active = await asyncio.to_thread(get_active_window_info)
        windows = await asyncio.to_thread(list_open_windows, 15)

        img_bytes: bytes | None = None
        w = h = 0
        diff = 0.0
        if capture_screenshot and self.capturer is not None:
            frame = await asyncio.to_thread(self.capturer.capture, True, show_grid, None)
            if frame is not None:
                img_bytes = frame.jpeg_bytes
                w = int(frame.width)
                h = int(frame.height)
                diff = float(frame.diff_score)

        ocr_text = ""
        if run_ocr and img_bytes and self.ocr.available:
            ocr_res = await asyncio.to_thread(self.ocr.extract_text, img_bytes)
            if ocr_res.available:
                ocr_text = ocr_res.text

        return ScreenObservation(
            active_window=active,
            open_windows=windows,
            screenshot_bytes=img_bytes,
            width=w,
            height=h,
            diff_score=diff,
            ocr_text=ocr_text,
        )

    async def describe_screen(
        self,
        intelligence: IntelligenceManager,
        question: str = "What is currently open on my screen?",
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> tuple[str, ScreenObservation]:
        """Observe the screen and answer using a vision-capable model (honest capability check)."""
        obs = await self.observe(capture_screenshot=True, show_grid=False, run_ocr=False)

        if obs.screenshot_bytes is None:
            return (
                f"I could not capture a screenshot right now. Based on window metadata:\n{obs.summary_text()}",
                obs,
            )

        messages = [
            Message(
                role="system",
                content=(
                    "You are Jothi, a desktop assistant. Answer the user's question strictly based on "
                    "the attached screenshot and window metadata. Do not invent elements that are not visible."
                ),
            ),
            Message(
                role="user",
                content=f"{question}\n\nWindow metadata:\n{obs.summary_text()}",
                images=[obs.screenshot_bytes],
            ),
        ]

        try:
            resp = await intelligence.generate(
                messages,
                require_vision=True,
                cancel_event=cancel_event,
            )
            return resp.content, obs
        except CapabilityUnsupportedError as exc:
            # Honest fallback: never pretend a text-only model saw the screenshot
            fallback_msg = (
                f"Vision unavailable: {exc}\n\n"
                f"I can still report window metadata without image analysis:\n{obs.summary_text()}"
            )
            return fallback_msg, obs
