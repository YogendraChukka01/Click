# Jothi 2.0 — Target Architecture

## 1. Architectural Principles

- **Local-First Intelligence:** Ollama is the default primary provider. Cloud providers (Gemini) are strictly optional and require explicit opt-in consent before transmitting conversation history or screen images.
- **Layered Separation:** UI, Intelligence, Agent Runtime, Tooling, Safety, Perception, Memory, and Voice are independently testable packages with clear interfaces.
- **Controlled Execution:** No model can directly invoke `pyautogui`, filesystem writes, or shell commands. Every tool call passes through `ToolExecutor` -> `PermissionManager` -> `ApprovalManager` -> `AuditLogger`.
- **Honest Capability Reporting:** Model capabilities (`completion`, `streaming`, `tools`, `vision`, `structured_output`, `thinking`) are queried dynamically via Ollama `/api/show` and respected at runtime.
- **Preservation of Jothi 1.0 Strengths:** Existing PyQt6 Dynamic Island HUD, Win32 click-through overlay, `ScreenCapturer`, `DesktopController`, `AudioIO`, `DemoRunner`, and `jothi.tools` legacy exports remain functional.

## 2. Package Layout

```text
jothi/
├── config.py                  # Extended local-first config, env resolution, redacted export
├── agent.py                   # Unified JothiAgent (Ollama AgentRuntime default + optional Gemini Live)
├── hud.py                     # Dynamic Island HUD, Task Monitor, Approval Dialog, Settings
├── overlay.py                 # Transparent click-through desktop overlay
├── demo.py                    # Offline visual walkthrough
├── screen.py                  # Fast mss capture, frame diffing, 0..1000 coordinate mapping
├── controller.py              # Mouse/keyboard automation with pause & takeover guard
├── audio.py                   # Full-duplex 16 kHz / 24 kHz PCM16 audio I/O
│
├── intelligence/              # Phase 1: Provider abstraction & Ollama
│   ├── base.py                # ModelProvider ABC, typed messages/chunks/errors
│   ├── capabilities.py        # ModelCapabilities & capability checks
│   ├── router.py              # Local-first routing & explicit cloud fallback consent
│   ├── context.py             # Bounded context assembly & conversation summarization
│   ├── manager.py             # IntelligenceManager facade
│   └── providers/
│       ├── ollama.py          # Async Ollama REST API client (/api/tags, /api/show, /api/chat)
│       ├── gemini.py          # Optional Gemini provider (lazy google-genai import)
│       └── mock.py            # Deterministic mock provider for tests
│
├── runtime/                   # Phase 2: Agent runtime & task planner
│   ├── state.py               # TaskState enum, transition validation, PlanStep, TaskPlan, TaskRecord
│   ├── persistence.py         # SQLite TaskStateStore for restart recovery
│   ├── cancellation.py        # CancellationToken & CancellationManager
│   ├── planner.py             # Natural-language goal -> structured TaskPlan
│   ├── verifier.py            # Post-action verification (screen diff, files, windows, results)
│   ├── metrics.py             # Latency, tool duration, completion & retry metrics
│   └── engine.py              # AgentRuntime lifecycle orchestrator
│
├── safety/                    # Phase 4: Centralized safety & permissions
│   ├── permissions.py         # 4-level policy engine, path boundaries, command validation, e-stop
│   ├── approval.py            # Async human-in-the-loop approval workflow
│   ├── audit.py               # Redacted append-only JSONL audit trail
│   └── redaction.py           # Secret detection & redaction helpers
│
├── tools/                     # Phase 3: Modular tool registry & skills
│   ├── __init__.py            # Re-exports legacy jothi.tools API + ToolRegistry/ToolExecutor
│   ├── legacy.py              # Backward-compatible Gemini Live declarations & dispatcher
│   ├── schemas.py             # ToolSpec, ToolParam, ToolResult, ToolError, JSON schema export
│   ├── registry.py            # ToolRegistry & default skill registration
│   ├── permissions.py         # Tool-level permission bindings
│   ├── executor.py            # Validated, permission-checked, audited, cancellable execution
│   ├── desktop/               # mouse.py, keyboard.py, windows.py, screen.py
│   ├── files/                 # reader.py, writer.py, search.py
│   ├── browser/               # browser.py, navigation.py
│   └── system/                # applications.py, terminal.py, developer.py
│
├── perception/                # Phase 5: Screen & UI perception
│   ├── windows_ui.py          # Active window & window list inspection (Win32 ctypes + optional UIA)
│   ├── ocr.py                 # Optional OCR backend abstraction
│   └── analyzer.py            # Unified ScreenPerception grounding with vision capability checks
│
├── voice/                     # Phase 6: Provider-independent voice engine
│   ├── vad.py                 # Energy/RMS Voice Activity Detection & barge-in
│   ├── stt.py                 # Pluggable STT (FasterWhisperSTT, MockSTT)
│   ├── tts.py                 # Pluggable TTS (EdgeTTSBackend, MockTTS)
│   └── pipeline.py            # Async non-blocking VoicePipeline
│
└── memory/                    # Phase 7: SQLite persistent personal memory
    ├── database.py            # SQLite schema & connection management
    ├── conversation.py        # Conversation session & turn history
    ├── preferences.py         # User-approved preferences CRUD
    ├── retrieval.py           # Keyword relevance search across memory stores
    └── manager.py             # Unified MemoryManager with secret redaction & short/long-term split
```

## 3. Dependency Strategy

- **Zero mandatory new runtime dependencies for core local operation:** Ollama REST client uses `aiohttp` (already installed) with stdlib `urllib.request` fallback; persistence and memory use stdlib `sqlite3`; window inspection uses stdlib `ctypes` on Windows.
- **Optional local voice:** `faster-whisper` and `edge-tts` (already present in Python 3.14) are imported lazily so headless tests and minimal installs work cleanly.
- **Optional cloud:** `google-genai` is imported lazily only when the user explicitly selects the Gemini provider.
