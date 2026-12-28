"""Model capability reporting and honest feature detection."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ModelCapabilities:
    """Explicit capability advertisement for a single model.

    Jothi never claims a model can inspect screenshots or invoke tools
    unless the provider verified those capabilities.
    """

    completion: bool = True
    streaming: bool = True
    tools: bool = False
    vision: bool = False
    structured_output: bool = False
    thinking: bool = False
    context_length: int = 8192
    family: str = ""
    parameter_size: str = ""
    raw_capabilities: tuple[str, ...] = field(default_factory=tuple)

    @classmethod
    def from_ollama_show(cls, payload: dict[str, Any]) -> "ModelCapabilities":
        """Build ModelCapabilities from Ollama POST /api/show JSON response."""
        caps_list = payload.get("capabilities") or []
        caps_lower = {str(c).strip().lower() for c in caps_list if c}
        details = payload.get("details") or {}
        model_info = payload.get("model_info") or {}

        family = str(details.get("family", "") or "")
        param_size = str(details.get("parameter_size", "") or "")

        # Extract context length from model_info if advertised
        ctx_len = 8192
        for k, v in model_info.items():
            if str(k).endswith(".context_length") and isinstance(v, (int, float)) and v > 0:
                ctx_len = int(v)
                break

        # Detect vision and tools honestly from /api/show capabilities field.
        # Only fall back to family/projector inspection if capabilities array is absent.
        if caps_lower:
            has_tools = "tools" in caps_lower
            has_vision = "vision" in caps_lower
            has_thinking = "thinking" in caps_lower
            has_completion = "completion" in caps_lower or not caps_lower
        else:
            # Older Ollama servers without capabilities array: inspect template & projector keys
            template = str(payload.get("template", "") or "").lower()
            has_tools = ".tools" in template or "tool_calls" in template
            has_vision = any(
                "vision" in str(k).lower() or "projector" in str(k).lower()
                for k in model_info.keys()
            )
            has_thinking = "thinking" in payload
            has_completion = True

        return cls(
            completion=has_completion,
            streaming=True,
            tools=has_tools,
            vision=has_vision,
            structured_output=has_completion,  # Ollama supports format=json / JSON schema on completion models
            thinking=has_thinking,
            context_length=ctx_len,
            family=family,
            parameter_size=param_size,
            raw_capabilities=tuple(sorted(caps_lower)),
        )

    def supports_all(
        self,
        *,
        require_tools: bool = False,
        require_vision: bool = False,
        require_structured_output: bool = False,
    ) -> bool:
        if require_tools and not self.tools:
            return False
        if require_vision and not self.vision:
            return False
        if require_structured_output and not self.structured_output:
            return False
        return True

    def missing_for(
        self,
        *,
        require_tools: bool = False,
        require_vision: bool = False,
        require_structured_output: bool = False,
    ) -> list[str]:
        missing: list[str] = []
        if require_tools and not self.tools:
            missing.append("tools")
        if require_vision and not self.vision:
            missing.append("vision")
        if require_structured_output and not self.structured_output:
            missing.append("structured_output")
        return missing
