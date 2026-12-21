# Jothi — Real-Time AI Computer-Use Desktop Agent

A friendly, personalized Windows desktop assistant (**Jothi**), powered by the **Gemini Live API** (`gemini-4-live` over `v1beta`).

Jothi watches a continuous live video feed of your screen, listens to your microphone (or typed messages), speaks back warmly with ultra-low latency, controls your mouse and keyboard, and renders transparent click-through overlays (AI cursor, click ripples, highlight boxes, arrows, and floating callout notes) directly on your desktop.

## Features

- **Continuous Live Video + Frame Diffing**: Streams your desktop to Gemini Live (`gemini-4-live`) via `mss` + JPEG compression, skipping unchanged frames to save bandwidth.
- **Full-Duplex Voice + Seamless Text**: Speak naturally (16 kHz PCM16 mic → 24 kHz PCM16 speaker) with barge-in interruption handling, or type instructions anytime in the floating HUD.
- **Proactive Video**: Optionally lets the AI respond when meaningful changes happen on screen.
- **Real-Time Visual Overlays**: Transparent, click-through Win32/PyQt6 overlay rendering:
  - Smooth animated AI cursor with label
  - Click ripple rings
  - Glowing highlight boxes with captions
  - Animated pointer arrows
  - Floating annotation callouts & action toasts
  - Subtle screen-edge glow while Live is active
- **Human-in-the-Loop Control**:
  - Global hotkey `Ctrl+Shift+Space` to start/stop Live
  - Global hotkey `ESC` to immediately pause and take back control
  - Automatic mouse-takeover detection
  - **Guide-only mode** (`Act` ↔ `Guide` button) to get on-screen highlights & arrows without letting the AI click
- **Offline Demo Mode**: Click **Demo** in the HUD to preview the animated AI cursor, highlights, arrows, and annotations immediately — no API key required.

## Quick Start

1. **Install dependencies:**
   ```powershell
   python -m pip install -r requirements.txt
   ```

2. **Set your Gemini API key** (or enter it in the in-app **Settings ⚙** modal):
   ```powershell
   $env:GEMINI_API_KEY="your-api-key-here"
   ```

3. **Run Jothi:**
   ```powershell
   python run.py
   ```

4. Click **Demo** to test the live overlay immediately, or **Go Live** (or press `Ctrl+Shift+Space`) to start controlling your desktop with voice + text + vision.

## Hotkeys

| Hotkey | Action |
| :--- | :--- |
| `Ctrl+Shift+Space` | Start / Stop Live session |
| `ESC` | Emergency pause / take back manual control |

## Architecture

- [run.py](run.py) — High-DPI Windows entry point, global hotkey bridge, signal wiring
- [jothi/agent.py](jothi/agent.py) — Background `asyncio` Gemini Live API (`gemini-4-live`, `v1beta`) session manager
- [jothi/screen.py](jothi/screen.py) — Fast `mss` screen capture, frame diffing, JPEG encoding, `0..1000` coordinate mapping
- [jothi/audio.py](jothi/audio.py) — Full-duplex `sounddevice` mic (16 kHz) & interruptible speaker (24 kHz)
- [jothi/controller.py](jothi/controller.py) — Safe mouse/keyboard automation (`pyautogui` + Unicode clipboard typing) with pause & takeover guard
- [jothi/tools.py](jothi/tools.py) — `NON_BLOCKING` Gemini Live function declarations & dispatcher
- [jothi/overlay.py](jothi/overlay.py) — Win32 click-through transparent PyQt6 overlay canvas
- [jothi/hud.py](jothi/hud.py) — Floating dark-glass control dock & Settings dialog
- [jothi/demo.py](jothi/demo.py) — Offline interactive overlay walkthrough

## Running Tests

```powershell
python -m unittest discover -s tests -v
```
