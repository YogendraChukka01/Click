# Changelog

All notable changes to **Jothi** (Click) are documented in this file.

## [2.0.0] — Local-First Personal AI Desktop Agent (`feat/jothi-2.0`)

### Added
- **Intelligence Layer (`jothi/intelligence/`)**:
  - Provider abstraction (`ModelProvider`, `ChatRequest`, `ChatResponse`, `ChatChunk`, `ModelCapabilities`, normalized errors).
  - Local-first `OllamaProvider` talking directly to Ollama REST endpoints (`/api/version`, `/api/tags`, `/api/show`, `/api/chat`) with model discovery, capability detection, streaming, tool calling, vision gating, timeouts, and cancellation.
  - `ModelRouter` enforcing local-first execution and explicit opt-in consent before cloud fallback or cloud screenshot uploads.
  - `ContextManager` with bounded turn windows and automatic history summarization.
  - Optional `GeminiProvider` and `MockProvider`.
- **Agent Runtime (`jothi/runtime/`)**:
  - Explicit `TaskState` lifecycle (`IDLE` → `UNDERSTANDING` → `PLANNING` → `AWAITING_APPROVAL` → `EXECUTING` → `VERIFYING` → `COMPLETED`, plus `RETRYING`, `PAUSED`, `CANCELLED`, `FAILED`).
  - SQLite-backed `TaskStateStore` for restart recovery of interrupted tasks.
  - Structured JSON `TaskPlanner`, `VerificationEngine`, `CancellationManager`, `MetricsCollector`, and `AgentRuntime`.
- **Safety & Observability (`jothi/safety/`)**:
  - 4-level `PermissionManager` (`LEVEL_1_READ_ONLY` through `LEVEL_4_HIGH_IMPACT`, with Level 4 always requiring approval), guide-only mode, emergency stop, path boundaries, and restricted command validation.
  - `ApprovalManager`, secret detection/redaction & prompt-injection sanitization (`redaction.py`), and redacted JSONL `AuditLogger`.
- **Modular Tools Package (`jothi/tools/`)**:
  - Replaced flat `jothi/tools.py` with typed `ToolSpec`, `ToolRegistry`, `ToolExecutor`, `desktop/`, `files/`, `browser/`, `system/`, and backward-compatible `jothi/tools/legacy.py`.
- **Perception, Memory & Voice**:
  - `jothi/perception/` (Windows UI window enumeration, optional OCR, capability-aware `ScreenPerception`).
  - `jothi/memory/` (SQLite-backed preferences, facts, conversation history, app usage, secret blocking).
  - `jothi/voice/` (provider-independent VAD, Faster-Whisper STT, Edge-TTS, barge-in `VoicePipeline`).
- **Desktop UI Enhancements (`jothi/hud.py`, `run.py`, `jothi/agent.py`, `jothi/demo.py`)**:
  - Extended HUD state palettes (`thinking`, `acting`, `verifying`, `speaking`, `error`), integrated Task Monitor with Cancel Task button, interactive `ApprovalDialog`, and Ollama Settings with model discovery.
- **Documentation & Tests**:
  - Architecture, roadmap, security, Ollama setup, and test report docs under `docs/`.
  - 8 headless automated test suites (`41` passing tests) including Scenarios A–H.

### Fixed
- Fixed `asyncio.TimeoutError` vs `OSError` exception catch ordering in `OllamaProvider.chat()` and `stream_chat()` so timeouts surface accurately as `ProviderTimeoutError`.

## [1.0.0] — Initial Release
- PyQt6 obsidian-glass Dynamic Island HUD, Win32 click-through overlays, screen capture & coordinate mapping, mouse/keyboard controller, Gemini Live integration, offline demo mode, and `tests/test_core.py`.
