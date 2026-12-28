# Tara — Local Ollama Setup Guide

**Tara** uses **Ollama** as its primary local-first intelligence engine. No cloud API key is required for normal operation.

---

## 1. Install & Start Ollama

1. Install Ollama for Windows (verified locally with Ollama CLI `0.40.19`).
2. Start the Ollama server (or ensure the Ollama tray app is running):

```powershell
ollama serve
```

By default, Tara connects to `127.0.0.1:11434` (or respects the `OLLAMA_HOST` environment variable and Settings overrides).

---

## 2. Pull Recommended Local Models

Choose models based on your hardware and whether you need tool calling or screen vision:

- **General chat & tool calling**:
  ```powershell
  ollama pull qwen2.5:7b
  ```
- **Multimodal screen understanding (vision)**:
  ```powershell
  ollama pull llava:7b
  ```
  (or another Ollama vision-capable model that reports `"vision"` in `/api/show` `capabilities`).

Check installed models:

```powershell
ollama list
```

---

## 3. Automatic Capability Detection

Tara queries Ollama's official REST endpoints directly via `aiohttp`:

- `GET /api/version` — health check and server version
- `GET /api/tags` — discover installed local models
- `POST /api/show` — inspect `capabilities` (`completion`, `tools`, `vision`, `thinking`) and context length
- `POST /api/chat` — streaming chat, tool calls, structured JSON planning, and base64 vision images

Tara never claims a model can see your screen or invoke tools if `/api/show` does not report that capability:
- Asking a text-only model to inspect a screenshot returns an explicit message explaining that the active model lacks vision support and recommending a vision-capable Ollama model.

---

## 4. Configuring Tara Settings

Right-click the floating Dynamic Island orb → **Settings…**:

1. Set **Primary Provider** to `ollama`.
2. Verify **Ollama Host / Port** (`127.0.0.1` / `11434`).
3. Click **Discover** to populate installed models from `/api/tags` and pick your preferred model (or leave blank to auto-select).
4. Optional: keep **Allow optional cloud fallback** unchecked for 100% local privacy, or opt in explicitly if you want Gemini as a fallback.

---

## 5. Troubleshooting

- **"Ollama is not reachable"**: Start `ollama serve` or launch the Ollama desktop app, then retry.
- **"No models installed"**: Run `ollama pull qwen2.5:7b` and click **Discover** in Settings.
- **Slow responses / timeouts**: Increase `ollama_timeout_sec` in `~/.tara/config.json` (or `~/.jothi/config.json` for legacy profiles) or choose a smaller quantized model.
