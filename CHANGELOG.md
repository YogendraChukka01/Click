# Changelog

All notable changes to **Tara** (formerly Jothi / Click) are documented in this file.

## [2.0.1] — Complete Rebranding to Tara (`feat/jothi-2.0`)

### Changed
- **Project-Wide Identity Migration (Jothi → Tara)**:
  - Updated AI system prompt (`jothi/tools/legacy.py`), Task Planner prompt (`jothi/runtime/planner.py`), and session metadata (`jothi/runtime/engine.py`) so Ollama and optional cloud models consistently introduce themselves and behave as **Tara** (Personal AI Assistant).
  - Rebranded desktop interface (`jothi/hud.py`, `jothi/overlay.py`, `jothi/demo.py`, `jothi/agent.py`, `run.py`) with `"Tara"` window titles, `"TARA • SETTINGS"`, `"TARA"` chat badges, `"Tara Action Approval"`, `"Quit Tara"`, and Tara demo walkthrough.
  - Added `start_tara.bat` launcher while preserving `start_jothi.bat` for existing shortcuts.
  - Updated default local data directory in `jothi/config.py` to `~/.tara` with automatic non-destructive fallback to `~/.jothi` when prior user data exists.
  - Exported primary aliases (`TaraConfig`, `TaraAgent`, `TaraHUD`, `TaraOverlay`) and `APP_NAME = "Tara"` while retaining internal `jothi/` package imports and legacy class names for 100% backward compatibility.
  - Updated `README.md`, `CHANGELOG.md`, `requirements.txt`, `.gitignore`, and all `docs/` guides to Tara.
  - Added `tests/test_tara_rebrand.py` to verify Tara identity, non-destructive data fallback, and backward-compatibility aliases.

## [2.0.0] — Local-First Personal AI Desktop Agent

### Added
- **Intelligence Layer (`jothi/intelligence/`)**: Provider abstraction, local-first `OllamaProvider`, `ModelRouter` with explicit cloud consent, `ContextManager`, optional `GeminiProvider`, and `MockProvider`.
- **Agent Runtime (`jothi/runtime/`)**: Explicit `TaskState` lifecycle, SQLite `TaskStateStore` restart recovery, structured JSON `TaskPlanner`, `VerificationEngine`, `CancellationManager`, `MetricsCollector`, and `AgentRuntime`.
- **Safety & Observability (`jothi/safety/`)**: 4-level `PermissionManager` (Level 4 always requires approval), `ApprovalManager`, secret redaction & prompt-injection sanitization, and redacted JSONL `AuditLogger`.
- **Modular Tools (`jothi/tools/`)**: Typed `ToolRegistry`, `ToolExecutor`, `desktop/`, `files/`, `browser/`, `system/`, and backward-compatible `legacy.py`.
- **Perception, Memory & Voice**: Windows UI inspection & optional OCR (`jothi/perception/`), SQLite `MemoryManager` (`jothi/memory/`), and provider-independent VAD/STT/TTS `VoicePipeline` (`jothi/voice/`).
- **Desktop UI Enhancements**: Extended HUD state palettes, integrated Task Monitor with Cancel button, interactive `ApprovalDialog`, and Ollama Settings with model discovery.
- **Automated Tests & Documentation**: 8 headless test suites (41 passing tests including Scenarios A–H) and full docs under `docs/`.

### Fixed
- Fixed `asyncio.TimeoutError` vs `OSError` catch ordering in `OllamaProvider.chat()` and `stream_chat()` so timeouts accurately raise `ProviderTimeoutError`.

## [1.0.0] — Initial Release
- PyQt6 obsidian-glass Dynamic Island HUD, Win32 click-through overlays, screen capture & coordinate mapping, mouse/keyboard controller, Gemini Live integration, offline demo mode, and `tests/test_core.py`.
