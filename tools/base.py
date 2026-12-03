"""The tool contract. Every tool in this folder subclasses `Tool`."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core.sandbox import resolve_safe_path, to_relative
from core.skills import SkillLibrary


class ToolError(Exception):
    """Raise inside a tool to return a clean error message to the model."""


@dataclass
class ToolResult:
    ok: bool
    output: str
    changed: list[str] = field(default_factory=list)  # workspace-relative paths modified


@dataclass
class ToolContext:
    """What a tool is allowed to see: one workspace, the skills, and a way to ask the user."""

    workspace: Path
    skills: SkillLibrary
    # approve(tool_name, summary) -> True if the user allows the action
    approve: Callable[[str, str], bool] = lambda tool, summary: True
    # Per-reply counters tools can use (e.g. how many photo searches this reply made).
    counters: dict = field(default_factory=dict)

    def safe_path(self, path: str) -> Path:
        return resolve_safe_path(self.workspace, path)

    def rel(self, path: Path) -> str:
        return to_relative(self.workspace, path)


class Tool:
    name: str = ""
    description: str = ""
    parameters: dict = {}  # JSON-schema properties
    required: list[str] = []

    def run(self, ctx: ToolContext, **kwargs) -> ToolResult:
        raise NotImplementedError

    def schema(self) -> dict:
        """OpenAI-style function schema (GLM uses the same format)."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {"type": "object", "properties": self.parameters, "required": self.required},
            },
        }
