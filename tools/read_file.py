from .base import Tool, ToolContext, ToolError, ToolResult

MAX_READ_BYTES = 512 * 1024
WHOLE_LINES = 400  # longer files: the first 400 lines unless a range is asked for


class ReadFile(Tool):
    name = "read_file"
    description = "Read a project file, or only lines start-end of it (cheaper for big files)."
    parameters = {
        "path": {"type": "string", "description": "Project-relative path"},
        "start": {"type": "integer", "description": "First line (1-based)"},
        "end": {"type": "integer", "description": "Last line"},
    }
    required = ["path"]

    def run(self, ctx: ToolContext, path: str, start: int | None = None, end: int | None = None) -> ToolResult:
        p = ctx.safe_path(path)
        if not p.is_file():
            raise ToolError(f"File not found: {path}")
        if p.stat().st_size > MAX_READ_BYTES:
            raise ToolError(f"File too large to read ({p.stat().st_size} bytes)")
        text = p.read_text(encoding="utf-8")
        if start is None and end is None:
            lines = text.split("\n")
            if len(lines) <= WHOLE_LINES:
                return ToolResult(True, text)
            return ToolResult(True, "\n".join(lines[:WHOLE_LINES])
                              + f"\n[...{len(lines) - WHOLE_LINES} more lines: read_file with start/end, or search_files]")
        lines = text.split("\n")
        a = max(1, int(start or 1))
        b = min(len(lines), int(end or a + 199))
        if a > len(lines):
            raise ToolError(f"{path} has only {len(lines)} lines")
        return ToolResult(True, f"[{path} lines {a}-{b} of {len(lines)}]\n" + "\n".join(lines[a - 1:b]))
