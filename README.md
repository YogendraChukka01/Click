# Tara — Local-First Personal AI Desktop Agent

**Tara** (formerly Jothi, repository `Click`) is a **local-first, modular personal AI desktop assistant** powered primarily by **Ollama**, featuring a floating PyQt6 Dynamic Island HUD, transparent click-through screen overlays, voice I/O, desktop automation, guide-only mode, emergency stop, persistent local memory, and optional opt-in Gemini compatibility.

---

## Key Capabilities

- **Local-First Intelligence (`jothi/intelligence/`)**: Runs on local **Ollama** models via REST (`/api/version`, `/api/tags`, `/api/show`, `/api/chat`) with automatic model discovery, honest capability detection (tools, vision, thinking), streaming, timeouts, and cancellation. Cloud fallback (Gemini) is disabled by default and requires explicit opt-in.
- **Structured Agent Runtime (`jothi/runtime/`)**: Explicit task lifecycle (`IDLE` → `UNDERSTANDING` → `PLANNING` → `AWAITING_APPROVAL` → `EXECUTING` → `VERIFYING` → `COMPLETED`), SQLite task persistence for restart recovery, step verification, cancellation, and metrics.
- **4-Level Safety & Permissions (`jothi/safety/`)**: All tools pass through `ToolExecutor` → `PermissionManager` → `ApprovalManager` → `AuditLogger`. Level 4 high-impact actions always require explicit user approval; secrets are redacted from audit logs and blocked from persistent memory.
- **Modular Tools (`jothi/tools/`)**: Typed tool registry and executor covering desktop automation, bounded file operations, browser navigation, restricted commands, and code search, while preserving legacy `jothi.tools` exports.
- **Persistent Local Memory (`jothi/memory/`)**: SQLite-backed preferences, saved facts, conversation history, working memory, and app usage tracking stored locally in `~/.tara` (with automatic non-destructive fallback to existing `~/.jothi` data).
- **Provider-Independent Voice & Perception (`jothi/voice/`, `jothi/perception/`)**: Energy VAD with barge-in interruption, optional local Faster-Whisper STT & Edge-TTS, Windows UI window inspection, optional OCR, and capability-aware screen analysis.
- **Desktop Interface (`jothi/hud.py`, `jothi/overlay.py`, `run.py`)**: Floating obsidian-glass Dynamic Island pill with extended agent states, expandable Chat & Task Monitor drawer, interactive `ApprovalDialog`, and Ollama Settings.

---

## Architecture Overview

> **Backward Compatibility Note**: The internal Python package directory `jothi/` and existing class names (`JothiConfig`, `JothiAgent`, `JothiHUD`, `JothiOverlay`) are intentionally retained so existing imports and tests remain unbroken. Primary Tara aliases (`TaraConfig`, `TaraAgent`, `TaraHUD`, `TaraOverlay`) are also exported.

```text
jothi/              # Internal package (retained for backward compatibility)
├── intelligence/   # Provider abstraction, OllamaProvider, ModelRouter, ContextManager
├── runtime/        # TaskState lifecycle, SQLite TaskStateStore, Planner, Verifier, Engine
├── safety/         # 4-level PermissionManager, ApprovalManager, Redaction, AuditLogger
├── tools/          # ToolRegistry, ToolExecutor, desktop/, files/, browser/, system/, legacy
├── perception/     # Windows UI inspection, optional OCR, ScreenPerception
├── memory/         # SQLite MemoryManager (preferences, facts, history, retrieval)
├── voice/          # VAD, STT (Faster-Whisper), TTS (Edge-TTS), barge-in VoicePipeline
├── agent.py        # Unified TaraAgent / JothiAgent QObject bridge
├── hud.py          # Dynamic Island HUD, Task Monitor, ApprovalDialog, SettingsDialog
├── overlay.py      # Win32 click-through transparent visual overlays
├── controller.py   # Mouse/keyboard automation with takeover detection
├── screen.py       # Screen capture, frame diffing, 0..1000 coordinate mapping
└── config.py       # Local-first persistent config (~/.tara/config.json, fallback ~/.jothi)
```

---

## Quick Start (Windows)

### 1. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 2. Start Local Ollama
```powershell
ollama serve
ollama pull qwen2.5:7b
# Optional for screen vision:
ollama pull llava:7b
```
See `docs/development/ollama-setup.md` for full Ollama configuration details.

### 3. Launch Tara
```powershell
python run.py
```
Or double-click `start_tara.bat` (`start_jothi.bat` is also preserved for backward compatibility).

### Global Hotkeys & Controls
- **Click orb**: Start / Stop session
- **Right-click orb**: Chat & Task Monitor, Guide-only Mode, Mic toggle, Demo Mode, Settings, Quit Tara
- **`Ctrl+Shift+Space`**: Toggle Live session
- **`ESC`**: Emergency stop — immediately halts active tasks/tools and returns full control

---

## Running Tests

Run the headless Tara automated test suites (no GUI or cloud key required):

```powershell
python -m unittest -v `
  tests/test_config_and_secrets.py `
  tests/test_intelligence_and_ollama.py `
  tests/test_safety_and_permissions.py `
  tests/test_runtime_and_planner.py `
  tests/test_tools_and_skills.py `
  tests/test_memory.py `
  tests/test_voice_and_perception.py `
  tests/test_acceptance_scenarios.py `
  tests/test_tara_rebrand.py
```

Run the legacy GUI/imaging test suite (requires `Pillow` and desktop dependencies from `requirements.txt`):
```powershell
python -m unittest -v tests/test_core.py
```

---

## Documentation

- `docs/architecture/current-state.md` — Phase 0 repository audit & baseline
- `docs/architecture/target-architecture.md` — Tara v2.0 layered architecture
- `docs/implementation/roadmap.md` — Incremental milestone plan & acceptance criteria
- `docs/security/permissions-and-safety.md` — 4-level permission hierarchy, redaction, and privacy guarantees
- `docs/development/ollama-setup.md` — Local Ollama setup and capability detection
- `docs/testing/test-report.md` — Verified test results and environment notes
- `CHANGELOG.md` — Release history
