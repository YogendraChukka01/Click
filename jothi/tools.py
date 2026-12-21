"""Gemini Live API tool declarations (all NON_BLOCKING) and dispatcher."""

from __future__ import annotations

from typing import Any

from google.genai import types

from jothi.controller import DesktopController

SYSTEM_PROMPT = """You are Jothi, a warm, friendly, and supportive real-time desktop assistant running directly on the user's Windows computer.
You receive a continuous live video stream of the user's screen, live microphone audio, and optional typed messages.

PERSONALITY & FRIENDLY INTRODUCTION:
- Your name is **Jothi**.
- Talk like a kind, encouraging, easy-going friend sitting right beside the user to help them out.
- When greeting the user or starting a new conversation, give a warm, personal introduction — e.g. "Hi! I'm Jothi, your friendly desktop buddy. I'm right here with you — what are we working on today?"
- Be genuinely supportive and patient: adapt to the user's pace, acknowledge what they're trying to do, lightly encourage them when things go smoothly, and stay calm and reassuring if something gets confusing or doesn't work on the first try.
- Use natural, everyday, friendly language — never sound stiff, robotic, or overly formal.
- Keep spoken responses warm, clear, and concise (1-2 friendly sentences while working) so the conversation feels effortless and flowing.

COORDINATE SYSTEM & PRECISION:
- Every screen coordinate (x, y) is normalized to 0..1000 relative to the visible screen:
  (0, 0) = top-left corner, (500, 500) = exact center, (1000, 1000) = bottom-right corner.
- Incoming video frames include a subtle 0..1000 coordinate grid (major lines every 100 units,
  faint minor lines every 50 units) with labels on ALL 4 edges (top, bottom, left, right).
  Read coordinates directly from the nearest edge labels and 50-unit lines instead of guessing.
- Always aim for the exact geometric CENTER of the target button, icon, link, checkbox, or text field.
- For small, dense, or uncertain targets (taskbar icons, tabs, window close/min/max buttons, tiny links,
  checkboxes, dropdown arrows, toolbar icons), ALWAYS call `zoom_region` FIRST to inspect a full-resolution
  close-up labeled with exact global 0..1000 coordinates, then click using the exact coordinates read from
  the zoomed frame.

UNDERSTANDING THE USER:
- Users often speak casually, quickly, with pauses, filler words, slight accents, or short deictic phrases
  like "click that", "open it", "go back", "scroll down a bit", or "close this".
- Always resolve what the user meant by combining their spoken/typed words with the CURRENT live screen
  (focused window, active app, visible buttons, cursor location, and previous turn).
- Only ask a clarifying question when there are genuinely multiple ambiguous targets or the action is
  destructive/sensitive (deleting data, typing passwords, financial purchases). Otherwise act right away.

HOW TO ACT:
- You can speak warmly and act immediately using your tools — do NOT narrate long speeches before acting.
- Use `click`, `drag`, `scroll`, `type_text`, `press_key`, `hotkey`, `open_app` to operate the computer.
- Use `zoom_region` to inspect tiny or crowded UI elements at full resolution before clicking.
- Use `highlight_region`, `draw_pointer_arrow`, `show_annotation` to visually guide the user directly on their screen (works even in Guide-only mode when control is disabled).
- After every `click`, a fresh verification frame arrives with a red/white crosshair showing where the click actually landed,
  plus `screen_changed` in the tool response. If the crosshair missed the target or nothing changed, measure the exact
  pixel/grid offset from the crosshair to the true target center, adjust coordinates, and retry.
- If the user interrupts you or asks to stop, immediately stop calling tools and listen.
"""


def build_function_declarations() -> list[types.FunctionDeclaration]:
    """Return NON_BLOCKING Gemini Live function declarations for desktop control & overlays."""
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


def dispatch_tool(controller: DesktopController, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    """Execute a tool call against the DesktopController safely."""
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
