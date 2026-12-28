"""Optional OCR engine interface with graceful degradation when no OCR backend is installed."""

from __future__ import annotations

import io
from dataclasses import dataclass


@dataclass(frozen=True)
class OCRResult:
    available: bool
    text: str = ""
    backend: str = "none"
    note: str = ""


class OCREngine:
    """Optional OCR helper using pytesseract if installed, otherwise degrading cleanly."""

    def __init__(self) -> None:
        self._backend = self._detect_backend()

    @staticmethod
    def _detect_backend() -> str:
        try:
            import pytesseract  # type: ignore[import-not-found]
            _ = pytesseract
            return "pytesseract"
        except ImportError:
            return "none"

    @property
    def available(self) -> bool:
        return self._backend != "none"

    def extract_text(self, image_bytes: bytes) -> OCRResult:
        if not image_bytes:
            return OCRResult(available=self.available, text="", backend=self._backend, note="No image bytes provided.")
        if self._backend == "pytesseract":
            try:
                import pytesseract  # type: ignore[import-not-found]
                from PIL import Image  # type: ignore[import-not-found]

                img = Image.open(io.BytesIO(image_bytes))
                txt = pytesseract.image_to_string(img) or ""
                return OCRResult(available=True, text=txt.strip(), backend="pytesseract")
            except Exception as exc:
                return OCRResult(available=False, text="", backend="pytesseract", note=f"OCR error: {exc}")
        return OCRResult(
            available=False,
            text="",
            backend="none",
            note="Optional OCR backend (pytesseract) is not installed.",
        )
