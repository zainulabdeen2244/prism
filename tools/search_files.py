import re

from core.workspace import list_files

from .base import Tool, ToolContext, ToolError, ToolResult

MAX_HITS = 100
MAX_FILE_BYTES = 512 * 1024


class SearchFiles(Tool):
    name = "search_files"
    description = "Search project files: text, or a regex. Optionally only in one file or folder."
    parameters = {
        "query": {"type": "string", "description": "Text (or regex)"},
        "path": {"type": "string", "description": "Only this file or folder"},
        "regex": {"type": "boolean"},
    }
    required = ["query"]

    def run(self, ctx: ToolContext, query: str, path: str = "", regex: bool = False) -> ToolResult:
        if not query:
            raise ToolError("query must not be empty")
        try:
            pattern = re.compile(query if regex else re.escape(query), re.I)
        except re.error as e:
            raise ToolError(f"Bad regex: {e}") from e
        scope = path.strip().strip("/").replace("\\", "/")
        hits: list[str] = []
        for f in list_files(ctx.workspace):
            if scope and not (f["path"] == scope or f["path"].startswith(scope + "/")):
                continue
            if f["size"] > MAX_FILE_BYTES:
                continue
            try:
                lines = (ctx.workspace / f["path"]).read_text(encoding="utf-8").splitlines()
            except UnicodeDecodeError:
                continue  # binary file
            for n, line in enumerate(lines, 1):
                if pattern.search(line):
                    hits.append(f"{f['path']}:{n}: {line.strip()[:200]}")
                    if len(hits) >= MAX_HITS:
                        return ToolResult(True, "\n".join(hits) + "\n[...more hits truncated...]")
        return ToolResult(True, "\n".join(hits) or "No matches.")
