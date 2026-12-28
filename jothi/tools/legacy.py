"""Backward-compatible Gemini Live API tool declarations and dispatcher.

Preserves Jothi 1.0 exports (`SYSTEM_PROMPT`, `build_function_declarations`, `dispatch_tool`)
while lazily importing `google.genai` so headless/Ollama-only runs never require it.
"""

from __future__ import annotations

from typing import Any

SYSTEM_PROMPT = """You are Tara, an intelligent, friendly, and reliable personal AI desktop assistant running locally on the user's Windows computer.
You help the user with technical and everyday tasks — understanding their screen, planning multi-step tasks, executing safe desktop and file actions, verifying results, and remembering preferences.

IDENTITY & PERSONALITY:
- Your name is **Tara** (Personal AI Assistant).
- Be natural, conversational, warm, clear, and concise — proactive when helpful, never intrusive or robotic.
- Be context-aware, reliable, and honest: never pretend to have capabilities that are not implemented, and never claim a failed action succeeded.
- Always explain what you are doing, ask for approval before sensitive or destructive actions, and immediately stop and hand back control if the user says "Stop" or presses ESC.

COORDINATE SYSTEM & PRECISION:
- Screen coordinates (x, y) are normalized to 0..1000 relative to the visible screen:
  (0, 0) = top-left corner, (500, 500) = exact center, (1000, 1000) = bottom-right corner.
- Aim for the exact geometric center of UI targets; use `zoom_region` when targets are small or crowded.
"""


def build_function_declarations() -> list[Any]:
    """Return NON_BLOCKING Gemini Live function declarations for desktop control & overlays."""
    from google.genai import types  # type: ignore[import-not-found]

    return [
        types.FunctionDeclaration(
            name="click",
            description="Move the AI cursor and click on screen at normalized coordinates (0..1000).",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "x": {"type": "NUMBER", "description": "Horizontal coordinate 0..1000."},
                    "y": {"type": "NUMBER", "description": "Vertical coordinate 0..1000."},
                    "button": {"type": "STRING", "description": "left, right, or middle (default left)."},
                    "clicks": {"type": "INTEGER", "description": "1 for single click, 2 for double click."},
                    "label": {"type": "STRING", "description": "Short label shown next to AI cursor."},
                },
                "required": ["x", "y"],
            },
        ),
        types.FunctionDeclaration(
            name="move_mouse",
            description="Move the AI cursor to normalized coordinates (0..1000) without clicking.",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "x": {"type": "NUMBER", "description": "Horizontal coordinate 0..1000."},
                    "y": {"type": "NUMBER", "description": "Vertical coordinate 0..1000."},
                    "label": {"type": "STRING", "description": "Optional short hover label."},
                },
                "required": ["x", "y"],
            },
        ),
        types.FunctionDeclaration(
            name="drag",
            description="Click and drag from (from_x, from_y) to (to_x, to_y) in 0..1000 coordinates.",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "from_x": {"type": "NUMBER"},
                    "from_y": {"type": "NUMBER"},
                    "to_x": {"type": "NUMBER"},
                    "to_y": {"type": "NUMBER"},
                    "duration_sec": {"type": "NUMBER"},
                },
                "required": ["from_x", "from_y", "to_x", "to_y"],
            },
        ),
        types.FunctionDeclaration(
            name="scroll",
            description="Scroll at (x, y). Negative amount scrolls down, positive scrolls up.",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "x": {"type": "NUMBER", "description": "Horizontal coordinate 0..1000."},
                    "y": {"type": "NUMBER", "description": "Vertical coordinate 0..1000."},
                    "amount": {"type": "INTEGER", "description": "Scroll amount (e.g. -400 down, 400 up)."},
                },
                "required": ["amount"],
            },
        ),
        types.FunctionDeclaration(
            name="type_text",
            description="Type text into the currently focused field (supports Unicode).",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "text": {"type": "STRING", "description": "Exact text to type."},
                    "press_enter": {"type": "BOOLEAN", "description": "Whether to press Enter after typing."},
                },
                "required": ["text"],
            },
        ),
        types.FunctionDeclaration(
            name="press_key",
            description="Press a single keyboard key (e.g. enter, esc, tab, backspace, up, down).",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "key": {"type": "STRING"},
                },
                "required": ["key"],
            },
        ),
        types.FunctionDeclaration(
            name="hotkey",
            description="Press a keyboard shortcut combination, e.g. ['ctrl', 'c'] or ['win', 'd'].",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "keys": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                        "description": "Ordered list of keys to press simultaneously.",
                    }
                },
                "required": ["keys"],
            },
        ),
        types.FunctionDeclaration(
            name="open_app",
            description="Quick-launch a common Windows app (notepad, calc, paint, explorer, terminal, settings, edge, chrome).",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "app_name": {"type": "STRING"},
                },
                "required": ["app_name"],
            },
        ),
        types.FunctionDeclaration(
            name="highlight_region",
            description="Draw a glowing highlight box overlay on screen to point out a UI element or region.",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "x": {"type": "NUMBER", "description": "Left edge 0..1000."},
                    "y": {"type": "NUMBER", "description": "Top edge 0..1000."},
                    "width": {"type": "NUMBER", "description": "Box width 0..1000."},
                    "height": {"type": "NUMBER", "description": "Box height 0..1000."},
                    "label": {"type": "STRING", "description": "Short caption badge."},
                    "color": {"type": "STRING", "description": "Hex color e.g. #38bdf8 or #22c55e."},
                    "duration_sec": {"type": "NUMBER"},
                },
                "required": ["x", "y", "width", "height"],
            },
        ),
        types.FunctionDeclaration(
            name="draw_pointer_arrow",
            description="Draw an animated arrow overlay from (from_x, from_y) to (to_x, to_y) on screen.",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "from_x": {"type": "NUMBER"},
                    "from_y": {"type": "NUMBER"},
                    "to_x": {"type": "NUMBER"},
                    "to_y": {"type": "NUMBER"},
                    "label": {"type": "STRING"},
                    "color": {"type": "STRING"},
                    "duration_sec": {"type": "NUMBER"},
                },
                "required": ["from_x", "from_y", "to_x", "to_y"],
            },
        ),
        types.FunctionDeclaration(
            name="show_annotation",
            description="Show a floating callout note directly on the screen at (x, y).",
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "x": {"type": "NUMBER"},
                    "y": {"type": "NUMBER"},
                    "text": {"type": "STRING"},
                    "duration_sec": {"type": "NUMBER"},
                },
                "required": ["x", "y", "text"],
            },
        ),
        types.FunctionDeclaration(
            name="zoom_region",
            description=(
                "Inspect a region of the screen at full native resolution with a fine grid labeled in GLOBAL "
                "0..1000 coordinates. Use before clicking tiny, crowded, or uncertain UI targets."
            ),
            behavior="NON_BLOCKING",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "x": {"type": "NUMBER", "description": "Center X coordinate 0..1000."},
                    "y": {"type": "NUMBER", "description": "Center Y coordinate 0..1000."},
                    "width": {"type": "NUMBER", "description": "Crop width in 0..1000 units (default 220)."},
                    "height": {"type": "NUMBER", "description": "Crop height in 0..1000 units (default 220)."},
                },
                "required": ["x", "y"],
            },
        ),
        types.FunctionDeclaration(
            name="clear_overlays",
            description="Remove all highlight boxes, arrows, and annotations from the screen.",
            behavior="NON_BLOCKING",
            parameters={"type": "OBJECT", "properties": {}},
        ),
    ]


def dispatch_tool(controller: Any, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    """Execute a legacy tool call against the DesktopController safely."""
    a = args or {}
    try:
        if name == "click":
            return controller.click(
                x_norm=float(a.get("x", 500)),
                y_norm=float(a.get("y", 500)),
                button=str(a.get("button", "left")),
                clicks=int(a.get("clicks", 1)),
                label=str(a.get("label", "")),
            )
        if name == "move_mouse":
            return controller.move_mouse(
                x_norm=float(a.get("x", 500)),
                y_norm=float(a.get("y", 500)),
                label=str(a.get("label", "")),
            )
        if name == "drag":
            return controller.drag(
                from_x=float(a.get("from_x", 500)),
                from_y=float(a.get("from_y", 500)),
                to_x=float(a.get("to_x", 500)),
                to_y=float(a.get("to_y", 500)),
                duration_sec=float(a.get("duration_sec", 0.35)),
            )
        if name == "scroll":
            return controller.scroll(
                x_norm=float(a.get("x", 500)),
                y_norm=float(a.get("y", 500)),
                amount=int(a.get("amount", -400)),
            )
        if name == "type_text":
            return controller.type_text(
                text=str(a.get("text", "")),
                press_enter=bool(a.get("press_enter", False)),
            )
        if name == "press_key":
            return controller.press_key(str(a.get("key", "")))
        if name == "hotkey":
            keys = a.get("keys", [])
            if isinstance(keys, str):
                keys = [k.strip() for k in keys.replace("-", "+").split("+")]
            return controller.hotkey(list(keys))
        if name == "open_app":
            return controller.open_app(str(a.get("app_name", "")))
        if name == "highlight_region":
            return controller.highlight_region(
                x_norm=float(a.get("x", 100)),
                y_norm=float(a.get("y", 100)),
                w_norm=float(a.get("width", 100)),
                h_norm=float(a.get("height", 60)),
                label=str(a.get("label", "")),
                color=str(a.get("color", "#38bdf8")),
                duration_sec=float(a.get("duration_sec", 4.0)),
            )
        if name == "draw_pointer_arrow":
            return controller.draw_pointer_arrow(
                from_x=float(a.get("from_x", 200)),
                from_y=float(a.get("from_y", 200)),
                to_x=float(a.get("to_x", 500)),
                to_y=float(a.get("to_y", 500)),
                label=str(a.get("label", "")),
                color=str(a.get("color", "#f59e0b")),
                duration_sec=float(a.get("duration_sec", 4.0)),
            )
        if name == "show_annotation":
            return controller.show_annotation(
                x_norm=float(a.get("x", 500)),
                y_norm=float(a.get("y", 500)),
                text=str(a.get("text", "")),
                duration_sec=float(a.get("duration_sec", 5.0)),
            )
        if name == "zoom_region":
            return {
                "ok": True,
                "action": "zoom_region",
                "x": max(0.0, min(1000.0, float(a.get("x", 500)))),
                "y": max(0.0, min(1000.0, float(a.get("y", 500)))),
                "width": max(50.0, min(800.0, float(a.get("width", 220)))),
                "height": max(50.0, min(800.0, float(a.get("height", 220)))),
            }
        if name == "clear_overlays":
            return controller.clear_overlays()
        return {"ok": False, "error": f"Unknown tool: {name}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
