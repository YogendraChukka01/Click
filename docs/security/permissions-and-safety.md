# Tara — Permissions, Safety & Privacy Model

## Core Principle

A language model never directly controls `PyAutoGUI`, executes arbitrary shell commands, or reads private user files without passing through `ToolExecutor` → `PermissionManager` → `ApprovalManager` → `AuditLogger`.

---

## 4-Level Permission Hierarchy

| Level | Name | Examples | `strict` | `balanced` (default) | `permissive` |
|---|---|---|---|---|---|
| **Level 1** | `LEVEL_1_READ_ONLY` | `read_file`, `list_directory`, `search_code`, `capture_screen`, `highlight_region` | Allow | Allow | Allow |
| **Level 2** | `LEVEL_2_REVERSIBLE` | `click`, `double_click`, `type_text`, `press_keys`, `scroll`, `focus_window` | Require Approval | Allow | Allow |
| **Level 3** | `LEVEL_3_MUTATING` | `write_file`, `append_file`, `open_application`, `run_restricted_command` | Require Approval | Require Approval | Allow |
| **Level 4** | `LEVEL_4_HIGH_IMPACT` | `delete_file`, destructive or irreversible operations | **Require Approval** | **Require Approval** | **Require Approval** |

- **Level 4 invariant**: `LEVEL_4_HIGH_IMPACT` always requires explicit user approval regardless of policy (`strict`, `balanced`, or `permissive`).
- **Guide-only mode (`allow_control=False`)**: Blocks all desktop-control tools (`requires_desktop_control=True`) while keeping read-only tools and visual overlays (`highlight_region`, `draw_arrow`, `annotate`) enabled.

---

## Emergency Stop & Interruption

- **Global hotkey `ESC`**: Calls `TaraAgent.emergency_stop()`, which sets `PermissionManager.trigger_emergency_stop()`, cancels active tasks via `AgentRuntime.stop_all()`, stops TTS playback, and returns full control to the user.
- **Spoken / typed `"stop"`**: Immediately transitions the active task to `TaskState.CANCELLED`.
- **Voice barge-in**: Speaking while Tara is speaking triggers `VoicePipeline.interrupt_speaking()` and clears audio playback.

---

## Filesystem & Command Boundaries

- **Allowed directories**: File tools only operate inside configured `allowed_directories` (defaults to `~/Desktop`, `~/Documents`, `~/Downloads`).
- **Blocked sensitive paths**: `.env`, `.ssh`, credential files, and OS system directories (`C:\Windows`, `System32`, `Program Files`) are always denied even if nested under an allowed directory.
- **Restricted command execution**: `PermissionManager.validate_command()` blocks shell chaining (`&&`, `||`, `;`, `|`), redirection, encoded PowerShell payloads, network fetchers (`curl`/`wget`), and destructive commands (`del`, `rm`, `rmdir`, `format`, `shutdown`).

---

## Secret Redaction & Prompt-Injection Defense

- **Secret detection (`jothi/safety/redaction.py`)**: Detects API keys (`AIza...`, `sk-...`, `ghp_...`, `AKIA...`), bearer tokens, private key blocks, and key/value credentials.
- **Audit log redaction**: `AuditLogger` (`~/.tara/audit.jsonl`, falling back to `~/.jothi/audit.jsonl` for legacy profiles) passes all arguments and summaries through `redact_dict()` and `redact_secrets()` before writing.
- **Memory secret guard**: `MemoryManager.save_fact()` and `save_preference()` reject inputs containing detected secrets (`ValueError`).
- **Untrusted content wrapping**: External webpage or file text is wrapped with `sanitize_untrusted_text()` (`[UNTRUSTED DATA FROM ...]`) and flagged if prompt-injection patterns are detected.

---

## Local-First Privacy & Cloud Consent

- **Default provider**: `ollama` on local `127.0.0.1:11434`.
- **No silent cloud fallback**: `allow_cloud_fallback` defaults to `False`. If local Ollama is unavailable, Tara fails with a clear local error rather than silently switching to Gemini.
- **No silent screenshot upload**: `allow_cloud_screen_upload` defaults to `False`. Even if `allow_cloud_fallback=True`, screen images are never routed to a cloud provider without explicit opt-in.
