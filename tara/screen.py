"""Fast desktop screen capture, frame diffing, JPEG encoding, and coordinate mapping."""

from __future__ import annotations

import io
import time
from dataclasses import dataclass
from typing import Tuple

import mss
import numpy as np
from PIL import Image, ImageDraw

_MSS = getattr(mss, "MSS", mss.mss)


@dataclass(frozen=True)
class MonitorRect:
    left: int
    top: int
    width: int
    height: int


@dataclass
class CapturedFrame:
    jpeg_bytes: bytes
    width: int
    height: int
    monitor: MonitorRect
    timestamp: float
    diff_score: float


def _open_sct():
    return _MSS()


def annotate_frame_grid(
    img: Image.Image,
    show_grid: bool = True,
    click_marker: tuple[float, float] | None = None,
) -> Image.Image:
    """Overlay a subtle 0..1000 coordinate grid and/or last-click crosshair on a model frame.

    Drawn strictly on the image sent to the model — never on the user's real screen.
    """
    if not show_grid and click_marker is None:
        return img

    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    if show_grid:
        # Subtle minor tick marks every 50 units (5% of screen) for finer interpolation
        for val in range(50, 1000, 100):
            gx = int(round((val / 1000.0) * (w - 1)))
            gy = int(round((val / 1000.0) * (h - 1)))
            tick_color = (56, 189, 248, 24)
            draw.line([(gx, 0), (gx, h - 1)], fill=tick_color, width=1)
            draw.line([(0, gy), (w - 1, gy)], fill=tick_color, width=1)

        # Major grid lines every 100 units (10% of screen) with labels on ALL 4 edges
        for val in range(100, 1000, 100):
            gx = int(round((val / 1000.0) * (w - 1)))
            gy = int(round((val / 1000.0) * (h - 1)))
            is_center = val == 500
            line_alpha = 80 if is_center else 46
            color = (56, 189, 248, line_alpha)
            draw.line([(gx, 0), (gx, h - 1)], fill=color, width=1)
            draw.line([(0, gy), (w - 1, gy)], fill=color, width=1)

            label = str(val)
            lx = max(2, min(w - 28, gx - 10))
            # Top & bottom edge labels
            draw.rectangle([lx, 1, lx + 24, 13], fill=(15, 23, 42, 175))
            draw.text((lx + 2, 1), label, fill=(186, 230, 253, 240))
            draw.rectangle([lx, h - 14, lx + 24, h - 2], fill=(15, 23, 42, 175))
            draw.text((lx + 2, h - 14), label, fill=(186, 230, 253, 240))

            ly = max(15, min(h - 26, gy - 6))
            # Left & right edge labels
            draw.rectangle([1, ly, 25, ly + 12], fill=(15, 23, 42, 175))
            draw.text((3, ly), label, fill=(186, 230, 253, 240))
            draw.rectangle([w - 26, ly, w - 2, ly + 12], fill=(15, 23, 42, 175))
            draw.text((w - 24, ly), label, fill=(186, 230, 253, 240))

    if click_marker is not None:
        mx = int(round((max(0.0, min(1000.0, float(click_marker[0]))) / 1000.0) * (w - 1)))
        my = int(round((max(0.0, min(1000.0, float(click_marker[1]))) / 1000.0) * (h - 1)))
        r_outer = 14
        r_inner = 4
        # High-contrast double ring + crosshair so the model instantly sees where it clicked
        draw.ellipse([mx - r_outer, my - r_outer, mx + r_outer, my + r_outer], outline=(244, 63, 94, 235), width=2)
        draw.ellipse([mx - r_inner, my - r_inner, mx + r_inner, my + r_inner], fill=(244, 63, 94, 220))
        draw.line([(mx - 20, my), (mx - r_inner - 2, my)], fill=(255, 255, 255, 235), width=2)
        draw.line([(mx + r_inner + 2, my), (mx + 20, my)], fill=(255, 255, 255, 235), width=2)
        draw.line([(mx, my - 20), (mx, my - r_inner - 2)], fill=(255, 255, 255, 235), width=2)
        draw.line([(mx, my + r_inner + 2), (mx, my + 20)], fill=(255, 255, 255, 235), width=2)

    composited = Image.alpha_composite(img.convert("RGBA"), overlay)
    return composited.convert("RGB")


def annotate_crop_grid(
    img: Image.Image,
    x1_norm: float,
    y1_norm: float,
    x2_norm: float,
    y2_norm: float,
    steps: int = 5,
) -> Image.Image:
    """Draw a coordinate grid on a zoomed crop using GLOBAL 0..1000 labels."""
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    span_x = max(1e-6, x2_norm - x1_norm)
    span_y = max(1e-6, y2_norm - y1_norm)

    for i in range(steps + 1):
        frac = i / float(steps)
        gx_norm = x1_norm + frac * span_x
        gy_norm = y1_norm + frac * span_y
        px = int(round(frac * (w - 1)))
        py = int(round(frac * (h - 1)))
        if 0 < i < steps:
            draw.line([(px, 0), (px, h - 1)], fill=(251, 191, 36, 75), width=1)
            draw.line([(0, py), (w - 1, py)], fill=(251, 191, 36, 75), width=1)
        x_lbl = f"{int(round(gx_norm))}"
        y_lbl = f"{int(round(gy_norm))}"
        lx = max(2, min(w - 30, px - 12))
        draw.rectangle([lx, 1, lx + 26, 13], fill=(15, 23, 42, 200))
        draw.text((lx + 2, 1), x_lbl, fill=(253, 224, 71, 255))
        ly = max(14, min(h - 14, py - 6))
        draw.rectangle([1, ly, 27, ly + 12], fill=(15, 23, 42, 200))
        draw.text((3, ly), y_lbl, fill=(253, 224, 71, 255))

    composited = Image.alpha_composite(img.convert("RGBA"), overlay)
    return composited.convert("RGB")


class ScreenCapturer:
    """Thread-safe-per-call screen capturer using mss + Pillow."""

    def __init__(
        self,
        monitor_index: int = 1,
        max_width: int = 1600,
        jpeg_quality: int = 82,
        diff_threshold: float = 0.006,
    ) -> None:
        self.monitor_index = monitor_index
        self.max_width = max_width
        self.jpeg_quality = jpeg_quality
        self.diff_threshold = diff_threshold
        self._last_thumb: np.ndarray | None = None
        self._last_rect = MonitorRect(0, 0, 1920, 1080)

    def get_monitor_rect(self) -> MonitorRect:
        with _open_sct() as sct:
            idx = self.monitor_index
            if idx < 0 or idx >= len(sct.monitors):
                idx = 1 if len(sct.monitors) > 1 else 0
            m = sct.monitors[idx]
            rect = MonitorRect(
                left=int(m["left"]),
                top=int(m["top"]),
                width=int(m["width"]),
                height=int(m["height"]),
            )
            self._last_rect = rect
            return rect

    def list_monitors(self) -> list[dict]:
        with _open_sct() as sct:
            return [
                {
                    "index": i,
                    "left": int(m["left"]),
                    "top": int(m["top"]),
                    "width": int(m["width"]),
                    "height": int(m["height"]),
                }
                for i, m in enumerate(sct.monitors)
            ]

    @property
    def last_rect(self) -> MonitorRect:
        return self._last_rect

    def capture(
        self,
        force: bool = False,
        show_grid: bool = False,
        click_marker: tuple[float, float] | None = None,
    ) -> CapturedFrame | None:
        """Capture the target monitor.

        Returns None when the frame hasn't changed enough (unless force=True).
        When show_grid=True or click_marker is given, annotates the encoded JPEG
        sent to the model without affecting the user's real screen.
        """
        with _open_sct() as sct:
            idx = self.monitor_index
            if idx < 0 or idx >= len(sct.monitors):
                idx = 1 if len(sct.monitors) > 1 else 0
            m = sct.monitors[idx]
            rect = MonitorRect(
                left=int(m["left"]),
                top=int(m["top"]),
                width=int(m["width"]),
                height=int(m["height"]),
            )
            self._last_rect = rect
            shot = sct.grab(m)

        # Convert BGRA -> RGB Pillow image
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

        # Fast grayscale thumbnail diffing (128x72) combining global mean + localized tile max
        # so small UI changes (menus, checkboxes, popups) always trigger a fresh frame.
        thumb = np.asarray(img.resize((128, 72), Image.Resampling.BILINEAR).convert("L"), dtype=np.float32)
        if self._last_thumb is not None:
            abs_diff = np.abs(thumb - self._last_thumb) / 255.0
            mean_diff = float(np.mean(abs_diff))
            # 8x6 tile grid (each tile = 16x12 px on thumb)
            tiles = abs_diff.reshape(6, 12, 8, 16)
            tile_max = float(np.max(np.mean(tiles, axis=(1, 3))))
            diff_score = max(mean_diff, tile_max * 0.35)
            if not force and diff_score < self.diff_threshold:
                return None
        else:
            diff_score = 1.0
        self._last_thumb = thumb

        # Resize for streaming efficiency while keeping aspect ratio
        if img.width > self.max_width:
            scale = self.max_width / float(img.width)
            new_size = (self.max_width, max(1, int(round(img.height * scale))))
            img = img.resize(new_size, Image.Resampling.LANCZOS)

        if show_grid or click_marker is not None:
            img = annotate_frame_grid(img, show_grid=show_grid, click_marker=click_marker)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=self.jpeg_quality, subsampling=0, optimize=True)
        return CapturedFrame(
            jpeg_bytes=buf.getvalue(),
            width=img.width,
            height=img.height,
            monitor=rect,
            timestamp=time.monotonic(),
            diff_score=diff_score,
        )

    def capture_crop(
        self,
        center_x_norm: float,
        center_y_norm: float,
        width_norm: float = 220.0,
        height_norm: float = 220.0,
        jpeg_quality: int = 90,
    ) -> tuple[CapturedFrame, tuple[float, float, float, float]]:
        """Capture a native-resolution zoomed crop with GLOBAL 0..1000 coordinate labels.

        Returns (frame, (x1_norm, y1_norm, x2_norm, y2_norm)).
        """
        cx = max(0.0, min(1000.0, float(center_x_norm)))
        cy = max(0.0, min(1000.0, float(center_y_norm)))
        half_w = max(25.0, min(400.0, float(width_norm) / 2.0))
        half_h = max(25.0, min(400.0, float(height_norm) / 2.0))

        x1_n = max(0.0, cx - half_w)
        y1_n = max(0.0, cy - half_h)
        x2_n = min(1000.0, cx + half_w)
        y2_n = min(1000.0, cy + half_h)

        with _open_sct() as sct:
            idx = self.monitor_index
            if idx < 0 or idx >= len(sct.monitors):
                idx = 1 if len(sct.monitors) > 1 else 0
            m = sct.monitors[idx]
            rect = MonitorRect(
                left=int(m["left"]),
                top=int(m["top"]),
                width=int(m["width"]),
                height=int(m["height"]),
            )
            self._last_rect = rect
            px1, py1 = norm_to_screen(x1_n, y1_n, rect)
            px2, py2 = norm_to_screen(x2_n, y2_n, rect)
            crop_w = max(32, px2 - px1)
            crop_h = max(32, py2 - py1)
            region = {"left": px1, "top": py1, "width": crop_w, "height": crop_h}
            shot = sct.grab(region)

        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        # Upscale small crops so tiny icons/text are super easy for the model to read
        min_dim = 480
        if img.width < min_dim and img.height < min_dim:
            scale = min(3.0, min_dim / float(max(1, min(img.width, img.height))))
            img = img.resize(
                (max(1, int(round(img.width * scale))), max(1, int(round(img.height * scale)))),
                Image.Resampling.LANCZOS,
            )

        img = annotate_crop_grid(img, x1_n, y1_n, x2_n, y2_n, steps=5)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=jpeg_quality, subsampling=0, optimize=True)
        frame = CapturedFrame(
            jpeg_bytes=buf.getvalue(),
            width=img.width,
            height=img.height,
            monitor=rect,
            timestamp=time.monotonic(),
            diff_score=1.0,
        )
        return frame, (x1_n, y1_n, x2_n, y2_n)

    def reset_diff(self) -> None:
        self._last_thumb = None


def norm_to_screen(x_norm: float, y_norm: float, rect: MonitorRect) -> Tuple[int, int]:
    """Convert normalized [0..1000] coordinates to absolute desktop pixels."""
    x_clamped = max(0.0, min(1000.0, float(x_norm)))
    y_clamped = max(0.0, min(1000.0, float(y_norm)))
    px = rect.left + int(round((x_clamped / 1000.0) * max(1, rect.width - 1)))
    py = rect.top + int(round((y_clamped / 1000.0) * max(1, rect.height - 1)))
    return px, py


def screen_to_norm(px: float, py: float, rect: MonitorRect) -> Tuple[float, float]:
    """Convert absolute desktop pixels back to normalized [0..1000] coordinates."""
    nx = ((float(px) - rect.left) / max(1.0, float(rect.width - 1))) * 1000.0
    ny = ((float(py) - rect.top) / max(1.0, float(rect.height - 1))) * 1000.0
    return max(0.0, min(1000.0, nx)), max(0.0, min(1000.0, ny))


def norm_box_to_screen(
    x_norm: float,
    y_norm: float,
    w_norm: float,
    h_norm: float,
    rect: MonitorRect,
) -> Tuple[int, int, int, int]:
    """Convert normalized [0..1000] rectangle to absolute desktop (x, y, w, h)."""
    x1, y1 = norm_to_screen(x_norm, y_norm, rect)
    x2, y2 = norm_to_screen(x_norm + w_norm, y_norm + h_norm, rect)
    return x1, y1, max(8, x2 - x1), max(8, y2 - y1)
