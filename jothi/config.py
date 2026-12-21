"""Configuration management for Jothi."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

CONFIG_DIR = Path.home() / ".jothi"
CONFIG_PATH = CONFIG_DIR / "config.json"


@dataclass
class JothiConfig:
    """Persistent user settings."""

    api_key: str = ""
    model: str = "gemini-4-live"
    voice_name: str = "Puck"
    thinking_level: str = "low"  # minimal | low | medium | high
    fps: float = 1.5
    max_width: int = 1600
    jpeg_quality: int = 88
    diff_threshold: float = 0.003
    show_grid_to_model: bool = True
    post_action_verify: bool = True
    monitor_index: int = 1
    proactive_video: bool = True
    allow_control: bool = True
    overlay_enabled: bool = True
    voice_enabled: bool = True
    speaker_enabled: bool = True
    takeover_sensitivity_px: int = 38
    action_delay_ms: int = 60
    system_prompt_extra: str = ""
    hotkeys: dict[str, str] = field(
        default_factory=lambda: {
            "toggle_live": "<ctrl>+<shift>+<space>",
            "emergency_stop": "<esc>",
        }
    )

    def resolved_api_key(self) -> str:
        """Return configured key, falling back to environment variables."""
        if self.api_key and self.api_key.strip():
            return self.api_key.strip()
        for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        return ""

    @classmethod
    def load(cls, path: Path | None = None) -> "JothiConfig":
        target = path or CONFIG_PATH
        if not target.exists():
            return cls()
        try:
            raw: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        return cls(**filtered)

    def save(self, path: Path | None = None) -> Path:
        target = path or CONFIG_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return target
