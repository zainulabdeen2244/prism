"""Workspace path sandbox: every file path the agent or the UI touches goes through here."""

from pathlib import Path, PurePosixPath


class SandboxError(Exception):
    pass


def resolve_safe_path(root: Path, relative: str) -> Path:
    """Resolve `relative` inside `root`, rejecting absolute paths and `..` escapes.

    The final path is resolved (following symlinks), so a link that points
    outside the workspace is rejected too.
    """
    if not relative or not str(relative).strip():
        raise SandboxError("Path must not be empty")
    rel = str(relative).strip().replace("\\", "/")
    pure = PurePosixPath(rel)
    if pure.is_absolute() or (len(rel) > 1 and rel[1] == ":"):
        raise SandboxError(f"Absolute paths are not allowed: {relative}")
    if ".." in pure.parts:
        raise SandboxError(f"Path escapes the workspace: {relative}")

    root = root.resolve()
    target = (root / pure).resolve()
    if target != root and root not in target.parents:
        raise SandboxError(f"Path escapes the workspace: {relative}")
    return target


def to_relative(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()
