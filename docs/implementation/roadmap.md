# Jothi 2.0 — Implementation Roadmap

## Milestone Sequence & Acceptance Criteria

| Milestone | Scope | Key Deliverables | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| **M1 — Foundation** | Repo audit, baseline, target architecture, config & secrets | `docs/architecture/*`, `docs/implementation/roadmap.md`, `jothi/config.py`, `jothi/safety/redaction.py` | Clean feature branch; config round-trips with local-first Ollama defaults and secret redaction |
| **M2 — Model Abstraction** | Provider interface, Ollama REST provider, capability detection, router, context manager, optional Gemini & Mock | `jothi/intelligence/*` | Ollama discovery, `/api/show` capability detection, streaming, tool calling, vision refusal on non-vision models, explicit opt-in cloud fallback |
| **M3 — Agent Runtime** | Explicit TaskState machine, SQLite task persistence, planner, cancellation, metrics, orchestrator | `jothi/runtime/*` | Validated transitions, restart recovery, structured planning, prompt cancellation |
| **M4 — Safety** | 4-level permission engine, approval workflow, path/command guards, emergency stop, JSONL audit trail | `jothi/safety/*` | Level 1–4 enforcement, Level 4 approval gate, guide-only mode, e-stop halts execution, secrets redacted |
| **M5 — Tools & Skills** | Modular `jothi/tools/` package, schemas, registry, executor, desktop/file/browser/system/dev skills | `jothi/tools/*` | Legacy `jothi.tools` imports preserved; all new tools validated, permission-checked, and logged |
| **M6 — Verification & Perception** | Windows UI inspection, optional OCR, vision-grounded perception, post-action VerificationEngine | `jothi/perception/*`, `jothi/runtime/verifier.py` | Actions verified via state/screen/file checks; safe retry or user escalation on failure |
| **M7 — Persistent Memory** | SQLite DB, conversations, preferences CRUD, facts, retrieval, secret filtering | `jothi/memory/*` | Save/retrieve/edit/delete preferences & facts; secrets blocked from persistent memory |
| **M8 — Voice & Interface** | Provider-independent VAD/STT/TTS pipeline, HUD states, Task Monitor, Approval Dialog, Settings | `jothi/voice/*`, `jothi/agent.py`, `jothi/hud.py`, `run.py` | Voice decoupled from Gemini; HUD reflects agent states, task progress, Ollama model selection |
| **M9 — Quality & Release** | Unit, integration, safety, reliability & acceptance tests (Scenarios A–H), docs, CHANGELOG, README | `tests/*`, `docs/*`, `CHANGELOG.md`, `README.md` | All headless test suites pass with documented real output |
