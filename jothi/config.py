"""Configuration management for Tara (local-first personal AI desktop agent).

Local-first defaults:
- Primary provider: Ollama (local server)
- Optional cloud fallback (Gemini): disabled by default, requires explicit opt-in
- Non-destructive data directory resolution: prefers ~/.tara, automatically falling back
  to existing ~/.jothi data if present so prior user config/memory/tasks are preserved.
- Secrets are never included in redacted exports or logs
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

TARA_CONFIG_DIR = Path.home() / ".tara"
LEGACY_CONFIG_DIR = Path.home() / ".jothi"


def resolve_data_dir(home: Path | None = None) -> Path:
    """Return ~/.tara by default, preserving existing ~/.jothi data if ~/.tara does not exist yet."""
    base = home or Path.home()
    tara_dir = base / ".tara"
    legacy_dir = base / ".jothi"
    if tara_dir.exists():
        return tara_dir
    if legacy_dir.exists():
        return legacy_dir
    return tara_dir


CONFIG_DIR = resolve_data_dir()
CONFIG_PATH = CONFIG_DIR / "config.json"


def default_allowed_directories() -> list[str]:
    """Return conservative default user directories for file tools."""
    home = Path.home()
    candidates = [
        home / "Desktop",
        home / "Documents",
        home / "Downloads",
    ]
    return [str(p) for p in candidates]


@dataclass
class JothiConfig:
    """Persistent user settings for Tara (class name retained for backward compatibility; aliased as TaraConfig)."""

    # --- Intelligence & Provider settings (local-first) ---
    provider: str = "ollama"  # ollama | gemini | mock
    ollama_host: str = "127.0.0.1"
    ollama_port: int = 11434
    ollama_base_url: str = ""  # Optional full base URL override
    ollama_model: str = ""  # Empty = auto-select from installed Ollama models
    ollama_timeout_sec: float = 120.0
    ollama_num_ctx: int = 16384

    # Optional cloud compatibility (explicit opt-in only)
    fallback_provider: str = ""  # "" | "gemini"
    allow_cloud_fallback: bool = False
    allow_cloud_screen_upload: bool = False

    # Legacy Gemini Live fields (preserved for backward compatibility)
    api_key: str = ""
    model: str = "gemini-4-live"
    voice_name: str = "Puck"
    thinking_level: str = "low"  # minimal | low | medium | high

    # --- Screen & Vision settings ---
    fps: float = 1.5
    max_width: int = 1600
    jpeg_quality: int = 88
    diff_threshold: float = 0.003
    show_grid_to_model: bool = True
    post_action_verify: bool = True
    monitor_index: int = 1
    proactive_video: bool = True

    # --- Control & Safety settings ---
    allow_control: bool = True
    overlay_enabled: bool = True
    permission_policy: str = "balanced"  # strict | balanced | permissive
    allowed_directories: list[str] = field(default_factory=default_allowed_directories)
    takeover_sensitivity_px: int = 38
    action_delay_ms: int = 60

    # --- Voice Engine settings (provider-independent) ---
    voice_enabled: bool = True
    speaker_enabled: bool = True
    stt_backend: str = "faster_whisper"  # faster_whisper | none
    stt_model_size: str = "base"
    tts_backend: str = "edge_tts"  # edge_tts | none
    tts_voice: str = "en-US-AriaNeural"
    input_device: str = ""
    output_device: str = ""

    # --- Storage & Observability paths ---
    memory_db_path: str = ""
    task_db_path: str = ""
    audit_log_path: str = ""

    # --- Customization & Hotkeys ---
    system_prompt_extra: str = ""
    hotkeys: dict[str, str] = field(
        default_factory=lambda: {
            "toggle_live": "<ctrl>+<shift>+<space>",
            "emergency_stop": "<esc>",
        }
    )

    def resolved_ollama_url(self) -> str:
        """Return Ollama base URL, honoring explicit override or OLLAMA_HOST env var."""
        if self.ollama_base_url and self.ollama_base_url.strip():
            return self.ollama_base_url.strip().rstrip("/")
        env_host = os.environ.get("OLLAMA_HOST", "").strip()
        if env_host:
            if "://" not in env_host:
                env_host = "http://" + env_host
            return env_host.rstrip("/")
        host = (self.ollama_host or "127.0.0.1").strip()
        port = int(self.ollama_port or 11434)
        return f"http://{host}:{port}"

    def resolved_api_key(self) -> str:
        """Return configured Gemini API key, falling back to environment variables."""
        if self.api_key and self.api_key.strip():
            return self.api_key.strip()
        for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        return ""

    def resolved_memory_db_path(self) -> Path:
        if self.memory_db_path.strip():
            return Path(self.memory_db_path).expanduser()
        return resolve_data_dir() / "memory.db"

    def resolved_task_db_path(self) -> Path:
        if self.task_db_path.strip():
            return Path(self.task_db_path).expanduser()
        return resolve_data_dir() / "tasks.db"

    def resolved_audit_log_path(self) -> Path:
        if self.audit_log_path.strip():
            return Path(self.audit_log_path).expanduser()
        return resolve_data_dir() / "audit.jsonl"

    def redacted_dict(self) -> dict[str, Any]:
        """Return a safe copy of settings with secrets redacted for logging/diagnostics."""
        data = asdict(self)
        if data.get("api_key"):
            data["api_key"] = "***REDACTED***"
        return data

    @classmethod
    def load(cls, path: Path | None = None) -> "JothiConfig":
        target = path or (resolve_data_dir() / "config.json")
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
        target = path or (resolve_data_dir() / "config.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return target


# Primary Tara alias (preserves JothiConfig for backward compatibility)
TaraConfig = JothiConfig
