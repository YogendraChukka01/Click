# Jothi 1.0 — Current State Audit (Baseline)

**Audit Date:** 2026-12-27  
**Repository:** `YogendraChukka01/Click` (`main` @ `8d3c2b1`)  
**Audited Branch:** `feat/jothi-2.0`

## 1. Existing Repository Structure

| Path | Size | Responsibility |
| :--- | ---: | :--- |
| `run.py` | 6.2 KB | High-DPI Windows entry point, PyQt6 app wiring, global hotkeys (`Ctrl+Shift+Space`, `ESC`) |
| `jothi/__init__.py` | 108 B | Package version (`1.0.0`) |
| `jothi/agent.py` | 25.9 KB | Background `asyncio` loop tightly coupled to `google-genai` Live API (`gemini-4-live`, `v1beta`) |
| `jothi/audio.py` | 5.7 KB | Full-duplex `sounddevice` 16 kHz mic / 24 kHz speaker PCM16 I/O with echo guard |
| `jothi/config.py` | 2.4 KB | JSON config at `~/.jothi/config.json` (API key, model, FPS, monitor, hotkeys) |
| `jothi/controller.py` | 12.7 KB | `pyautogui` + `pyperclip` desktop controller with pause, guide-only mode, takeover detection |
| `jothi/screen.py` | 13.8 KB | `mss` screen capture, 128×72 tile frame diffing, `0..1000` coordinate grid & zoom crops |
| `jothi/tools.py` | 16.6 KB | Hardcoded `google.genai.types.FunctionDeclaration` list & `dispatch_tool()` switch |
| `jothi/hud.py` | 32.7 KB | PyQt6 Dynamic Island HUD, animated orb/waveform, chat drawer, Settings dialog |
| `jothi/overlay.py` | 14.9 KB | Win32 click-through transparent PyQt6 overlay (cursor, ripples, highlights, arrows, toasts) |
| `jothi/demo.py` | 4.9 KB | Offline QTimer-driven visual walkthrough |
| `tests/test_core.py` | 6.7 KB | 10 unit tests covering config, coordinate math, declarations, controller guards, zoom |
| `requirements.txt` | 164 B | 10 runtime packages (`google-genai`, `PyQt6`, `mss`, `Pillow`, `numpy`, `sounddevice`, `pyautogui`, `pyperclip`, `pynput`, `pywin32`) |

## 2. Existing Strengths to Preserve

1. **PyQt6 Dynamic Island HUD & Click-Through Overlays** (`hud.py`, `overlay.py`): Smooth morphing orb, waveform, and Win32 `WS_EX_TRANSPARENT` click-through visual guidance.
2. **Coordinate System & Frame Diffing** (`screen.py`): Clean `0..1000` normalized coordinate mapping, tile-based frame diffing, and high-res zoom crops.
3. **Human-in-the-Loop Guards** (`controller.py`, `run.py`): Global `ESC` pause, mouse-takeover detection, and Guide-only mode (`allow_control=False`).
4. **Full-Duplex Audio Foundation** (`audio.py`): Clean 16 kHz / 24 kHz PCM16 I/O with interruptible playback buffer and echo suppression.
5. **Offline Demo Mode** (`demo.py`): Zero-API-key preview of overlay animations.

## 3. Baseline Test Execution & Environment Findings

- **Git status:** Clean working tree on `main` (`8d3c2b1 Initial commit`). No GitHub Actions workflows or packaging files (`pyproject.toml`) exist.
- **Installed Python:** Python 3.14.11 (`%LOCALAPPDATA%\Programs\Python\Python314\python.exe`). Prior `__pycache__` bytecode indicates Python 3.12 was previously used, and `requirements.txt` packages (`Pillow`, `PyQt6`, `mss`, `pyautogui`, `google-genai`, etc.) are not installed in the Python 3.14 environment. Installed packages include `aiohttp`, `numpy`, `faster-whisper`, `edge-tts`, `onnxruntime`, `PyYAML`.
- **Installed Ollama:** `ollama.exe` v0.40.19 is present at `%LOCALAPPDATA%\Programs\Ollama\ollama.exe` (server was not running during audit).
- **Baseline test run (`python -m unittest discover -s tests -v`):**
  - Result: **1 ERROR** (`ModuleNotFoundError: No module named 'PIL'` on import of `tests/test_core.py`).
  - This failure is an environment dependency gap present prior to any Jothi 2.0 code changes.

## 4. Technical Debt & Architectural Risks

1. **Hard Model Coupling:** `jothi/agent.py` and `jothi/tools.py` directly import `google.genai` at module top level. The application cannot run without a Gemini API key and cloud connectivity.
2. **No Task Lifecycle or Planning:** Execution relies on a single continuous Live session with no structured plan, state persistence, retry logic, or crash recovery.
3. **Flat Tool Dispatch:** `jothi/tools.py` uses a single `if/elif` chain with no schema validation, timeouts, cancellation, or centralized permission checks.
4. **Incomplete Safety & Secret Handling:**
   - `api_key` is stored in plaintext in `~/.jothi/config.json` with no redaction helper.
   - No centralized 4-level permission engine, no explicit approval workflow for destructive actions, no file access boundaries, and no audit trail.
   - `controller.open_app` uses `subprocess.Popen` without audit logging or policy enforcement.
5. **Voice Coupled to Gemini Live:** `audio.py` streams raw PCM directly to Gemini Live; there is no local STT/TTS pipeline for Ollama.
6. **No Persistent Memory:** Conversation history, preferences, and task state are lost when the app closes.
7. **UI/Runtime Coupling:** `JothiAgent` inherits `QObject` and mixes Qt signals, asyncio loops, screen capture, and Gemini protocol details in a single 582-line class.
