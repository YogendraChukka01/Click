"""Central ToolRegistry managing Jothi 2.0 skills and schema exports."""

from __future__ import annotations

from jothi.intelligence.base import ToolDefinition
from jothi.tools.schemas import BaseTool, ToolSpec


class ToolRegistry:
    """Stores registered tools by unique name and exports model-facing schemas."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool, *, overwrite: bool = False) -> None:
        name = tool.spec.name.strip()
        if not name:
            raise ValueError("Tool name cannot be empty.")
        if name in self._tools and not overwrite:
            raise ValueError(f"Tool '{name}' is already registered.")
        self._tools[name] = tool

    def unregister(self, name: str) -> bool:
        return self._tools.pop(name, None) is not None

    def get(self, name: str) -> BaseTool | None:
        return self._tools.get(name)

    def has(self, name: str) -> bool:
        return name in self._tools

    def list_specs(self, category: str | None = None) -> list[ToolSpec]:
        specs = [t.spec for t in self._tools.values()]
        if category:
            cat = category.strip().lower()
            specs = [s for s in specs if s.category.lower() == cat]
        return sorted(specs, key=lambda s: (s.category, s.name))

    def list_names(self, category: str | None = None) -> list[str]:
        return [s.name for s in self.list_specs(category=category)]

    def to_tool_definitions(self, categories: list[str] | None = None) -> list[ToolDefinition]:
        specs = self.list_specs()
        if categories:
            allowed = {c.strip().lower() for c in categories}
            specs = [s for s in specs if s.category.lower() in allowed]
        return [s.to_tool_definition() for s in specs]
