import re

from core.images import placeholder_note
from core.workspace import refs_note

from .base import Tool, ToolContext, ToolError, ToolResult


class EditFile(Tool):
    name = "edit_file"
    description = "Replace one exact, unique snippet in a file (read it first). Best for small changes."
    parameters = {
        "path": {"type": "string", "description": "Project-relative path"},
        "old_text": {"type": "string", "description": "Exact text, must be unique"},
        "new_text": {"type": "string", "description": "Replacement"},
    }
    required = ["path", "old_text", "new_text"]

    def run(self, ctx: ToolContext, path: str, old_text: str, new_text: str) -> ToolResult:
        p = ctx.safe_path(path)
        if not p.is_file():
            raise ToolError(f"File not found: {path}")
        text = p.read_text(encoding="utf-8")
        count = text.count(old_text) if old_text else 0
        if count > 1:
            raise ToolError(f"old_text appears {count} times; include more surrounding lines so it is unique.")
        if count == 1:
            text = text.replace(old_text, new_text, 1)
        else:
            # Often only spaces, tabs or line breaks differ: accept one unique whitespace-insensitive match.
            words = old_text.split()
            matches = list(re.finditer(r"\s+".join(map(re.escape, words)), text)) if words else []
            if len(matches) != 1:
                raise ToolError("old_text not found. Re-read the file (read_file with start/end) and copy the exact text.")
            m = matches[0]
            text = text[:m.start()] + new_text + text[m.end():]
        p.write_text(text, encoding="utf-8", newline="\n")
        rel = ctx.rel(p)
        return ToolResult(True, f"Edited {rel}{placeholder_note(text)}{refs_note(ctx.workspace, p, text)}", [rel])
