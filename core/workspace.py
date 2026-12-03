"""Helpers for a project's workspace folder (where the generated app lives)."""

import os
import re
from pathlib import Path

from .sandbox import to_relative

IGNORED_DIRS = {".git", "node_modules", "__pycache__"}


def list_files(root: Path) -> list[dict]:
    """All files in the workspace as [{"path": "css/app.css", "size": 123}, ...].

    A folder or file that cannot be read (deleted meanwhile, path too long on Windows,
    no permission) is skipped instead of failing the whole list."""
    files = []
    if not root.is_dir():
        return files
    for folder, dirs, names in os.walk(root, onerror=lambda e: None):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        for name in sorted(names):
            p = Path(folder) / name
            try:
                if p.is_file():
                    files.append({"path": to_relative(root, p), "size": p.stat().st_size})
            except (OSError, ValueError):
                continue
    return sorted(files, key=lambda f: f["path"])


def list_folders(root: Path) -> list[str]:
    """Every folder in the workspace (empty ones too), as relative paths."""
    out = []
    if not root.is_dir():
        return out
    for folder, dirs, _ in os.walk(root, onerror=lambda e: None):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        for d in dirs:
            try:
                out.append(to_relative(root, Path(folder) / d))
            except (OSError, ValueError):
                continue
    return sorted(out)


MAX_CHANGED = 200


def state(root: Path) -> dict[str, tuple[int, int]]:
    """{file: (size, mtime_ns)} and {folder: (-1, 0)}: compared before and after a shell
    command to see what it changed."""
    out: dict[str, tuple[int, int]] = {d: (-1, 0) for d in list_folders(root)}
    for folder, dirs, names in os.walk(root, onerror=lambda e: None):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for name in names:
            p = Path(folder) / name
            try:
                st = p.stat()
                out[to_relative(root, p)] = (st.st_size, st.st_mtime_ns)
            except (OSError, ValueError):
                continue
    return out


def diff(before: dict, after: dict) -> tuple[list[str], list[str], list[str]]:
    """(created, modified, deleted) paths between two state() results."""
    created = sorted(k for k in after if k not in before)
    deleted = sorted(k for k in before if k not in after)
    modified = sorted(k for k in after if k in before and after[k] != before[k] and after[k][0] != -1)
    return created, modified, deleted


def changes_line(created: list[str], modified: list[str], deleted: list[str], limit: int = 5) -> str:
    """Short summary for the model, e.g. 'Changed: +site.zip, ~app.js, -old.css (+2 more)'."""
    items = [f"+{p}" for p in created] + [f"~{p}" for p in modified] + [f"-{p}" for p in deleted]
    if not items:
        return ""
    more = f" (+{len(items) - limit} more)" if len(items) > limit else ""
    return "Changed: " + ", ".join(items[:limit]) + more


_REF = re.compile(r"""(?:src|href)\s*=\s*["']([^"'#?]+)""", re.I)


def missing_refs(root: Path, html_path: Path, html: str) -> list[str]:
    """Local files an HTML page links to (scripts, styles, images) that do not exist."""
    out = []
    for ref in dict.fromkeys(_REF.findall(html)):
        ref = ref.strip()
        if not ref or re.match(r"^(?:[a-z][\w+.-]*:|//|/)", ref, re.I):
            continue  # http:, data:, mailto:, protocol-relative or root paths
        target = (html_path.parent / ref).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            continue
        if not target.exists():
            out.append(ref)
    return out


def refs_note(root: Path, path: Path, text: str) -> str:
    if path.suffix.lower() not in (".html", ".htm"):
        return ""
    missing = missing_refs(root, path, text)
    return f"\nNote: {path.name} links {', '.join(missing[:5])}, which does not exist yet." if missing else ""
