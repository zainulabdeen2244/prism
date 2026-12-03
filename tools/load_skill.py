from .base import Tool, ToolContext, ToolResult


class LoadSkill(Tool):
    name = "load_skill"
    description = "Load a skill's full instructions."
    parameters = {"name": {"type": "string", "description": "Skill name"}}
    required = ["name"]

    def run(self, ctx: ToolContext, name: str) -> ToolResult:
        return ToolResult(True, ctx.skills.load(name))
