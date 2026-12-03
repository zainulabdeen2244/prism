import shutil

from .base import Tool, ToolContext, ToolError, ToolResult


class ManageFiles(Tool):
    name = "manage_files"
    description = "Make a folder, move/rename, copy or delete a file or folder (no rewriting needed)."
    parameters = {
        "action": {"type": "string", "enum": ["mkdir", "move", "copy", "delete"]},
        "path": {"type": "string"},
        "to": {"type": "string", "description": "Target path (move, copy)"},
    }
    required = ["action", "path"]

    def run(self, ctx: ToolContext, action: str, path: str, to: str = "") -> ToolResult:
        p = ctx.safe_path(path)
        if p == ctx.workspace.resolve():
            raise ToolError("Not allowed on the project folder itself")
        rel = ctx.rel(p)

        if action == "mkdir":
            if p.is_file():
                raise ToolError(f"{rel} is a file")
            p.mkdir(parents=True, exist_ok=True)
            return ToolResult(True, f"Folder {rel}/ ready", [rel])

        if not p.exists():
            raise ToolError(f"Not found: {path}")

        if action == "delete":
            changed = _files_under(ctx, p)
            shutil.rmtree(p) if p.is_dir() else p.unlink()
            return ToolResult(True, f"Deleted {rel}{'/' if changed[1:] else ''}", changed)

        if action not in ("move", "copy"):
            raise ToolError(f"Unknown action {action!r}")
        if not to:
            raise ToolError("'to' is required")
        t = ctx.safe_path(to)
        if t == ctx.workspace.resolve():
            raise ToolError("Give a target path, not the project folder")
        # Case-only rename on Windows (App.js -> app.js) is the same path: allowed for move.
        same = t.exists() and p.samefile(t)
        if t.exists() and not (action == "move" and same):
            raise ToolError(f"{ctx.rel(t)} already exists")
        if p.is_dir() and t != p and p in t.parents:
            raise ToolError("Cannot put a folder inside itself")
        t.parent.mkdir(parents=True, exist_ok=True)
        before = _files_under(ctx, p)
        if action == "move":
            if same:  # through a temporary name so the new casing sticks (Windows resolves to the old one)
                t = t.with_name(to.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1])
                tmp = p.with_name(p.name + ".prism-tmp")
                p.rename(tmp)
                tmp.rename(t)
            else:
                shutil.move(str(p), str(t))
        elif p.is_dir():
            shutil.copytree(p, t)
        else:
            shutil.copy2(p, t)
        after = _files_under(ctx, t)
        verb = "Moved" if action == "move" else "Copied"
        return ToolResult(True, f"{verb} {rel} to {ctx.rel(t)}", (before if action == "move" else []) + after)


def _files_under(ctx: ToolContext, p) -> list[str]:
    """The path itself plus every file inside it (what the Files panel must refresh)."""
    out = [ctx.rel(p)]
    if p.is_dir():
        out += [ctx.rel(f) for f in sorted(p.rglob("*")) if f.is_file()]
    return out
