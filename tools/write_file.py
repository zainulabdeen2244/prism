from core.images import placeholder_note
from core.workspace import refs_note

from .base import Tool, ToolContext, ToolError, ToolResult

MAX_WRITE_BYTES = 1024 * 1024


class WriteFile(Tool):
    name = "write_file"
    description = "Create or overwrite a file. Give path before content."
    parameters = {
        "path": {"type": "string", "description": "Project-relative path"},
        "content": {"type": "string", "description": "Full content"},
    }
    required = ["path", "content"]

    def run(self, ctx: ToolContext, path: str, content: str) -> ToolResult:
        if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
            raise ToolError("Content exceeds the 1 MB limit")
        p = ctx.safe_path(path)
        if p.is_dir():
            raise ToolError(f"{path} is a folder")
        p.parent.mkdir(parents=True, exist_ok=True)
        existed = p.exists()
        p.write_text(content, encoding="utf-8", newline="\n")
        rel = ctx.rel(p)
        note = placeholder_note(content) + refs_note(ctx.workspace, p, content)
        return ToolResult(True, f"{'Updated' if existed else 'Created'} {rel} ({len(content)} chars){note}", [rel])
