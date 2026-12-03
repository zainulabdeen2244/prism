"""Discovers every Tool subclass in the tools/ folder and executes tool calls safely."""

import importlib
import inspect
import json
import logging
import pkgutil

import tools
from core.sandbox import SandboxError

from .base import Tool, ToolContext, ToolError, ToolResult

log = logging.getLogger("prism.tools")
_SKIP = {"base", "registry"}


def discover() -> dict[str, Tool]:
    found: dict[str, Tool] = {}
    for info in pkgutil.iter_modules(tools.__path__):
        if info.name in _SKIP or info.name.startswith("_"):
            continue
        module = importlib.import_module(f"tools.{info.name}")
        for obj in vars(module).values():
            if inspect.isclass(obj) and issubclass(obj, Tool) and obj is not Tool and obj.__module__ == module.__name__:
                tool = obj()
                found[tool.name] = tool
    return dict(sorted(found.items()))


class ToolRegistry:
    def __init__(self):
        self.tools = discover()

    def schemas(self) -> list[dict]:
        return [t.schema() for t in self.tools.values()]

    @staticmethod
    def parse_args(raw_args) -> dict:
        args = raw_args if isinstance(raw_args, dict) else json.loads(raw_args or "{}")
        if not isinstance(args, dict):
            raise ValueError("arguments must be a JSON object")
        return args

    def execute(self, name: str, raw_args, ctx: ToolContext) -> ToolResult:
        tool = self.tools.get(name)
        if tool is None:
            return ToolResult(False, f"Unknown tool '{name}'. Available: {', '.join(self.tools)}")
        try:
            args = self.parse_args(raw_args)
        except (json.JSONDecodeError, ValueError) as e:
            return ToolResult(False, f"Invalid JSON arguments for {name}: {e}")
        try:
            return tool.run(ctx, **args)
        except TypeError as e:
            return ToolResult(False, f"Bad arguments for {name}: {e}")
        except (ToolError, SandboxError, KeyError, OSError, UnicodeDecodeError) as e:
            return ToolResult(False, f"{type(e).__name__}: {e}")
        except Exception as e:  # never let one tool crash the agent loop
            log.exception("Tool %s crashed", name)
            return ToolResult(False, f"Tool crashed: {type(e).__name__}: {e}")
