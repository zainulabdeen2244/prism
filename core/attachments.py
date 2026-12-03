"""Files the user attaches to a message.

Every file is saved into the project's `assets/` folder, so the app can use it (a logo, a
photo, a data file). Small text files are also put into the message itself so the model
reads them right away. Images are only saved: the model is told the file exists, never
that it has seen the picture.
"""

import re
from pathlib import Path

from .sandbox import resolve_safe_path, to_relative

MAX_FILES = 10
MAX_BYTES = 5 * 1024 * 1024
MAX_INLINE_CHARS = 20_000
ASSETS_DIR = "assets"
BLOCKED = {".exe", ".bat", ".cmd", ".com", ".msi", ".dll", ".ps1", ".scr", ".vbs", ".jar", ".sh", ".lnk"}
IMAGE = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".bmp", ".avif"}
TEXT = {".txt", ".md", ".csv", ".json", ".html", ".htm", ".css", ".js", ".mjs", ".xml", ".yml", ".yaml", ".py", ".ts", ".tsx", ".jsx"}
MARK = "\n\n<attachments>\n"
MARK_END = "\n</attachments>"


class AttachmentError(ValueError):
    pass


def clean_name(name: str) -> str:
    base = Path(name.replace("\\", "/")).name
    stem, suffix = Path(base).stem, Path(base).suffix.lower()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-.") or "file"
    return f"{stem[:60]}{suffix}"


def save(workspace: Path, name: str, data: bytes) -> dict:
    """Saves one upload into assets/ (never overwriting) and describes it."""
    if len(data) > MAX_BYTES:
        raise AttachmentError(f"{name} is larger than 5 MB")
    name = clean_name(name)
    suffix = Path(name).suffix.lower()
    if suffix in BLOCKED:
        raise AttachmentError(f"{name}: program files cannot be attached")
    target = resolve_safe_path(workspace, f"{ASSETS_DIR}/{name}")
    n = 2
    while target.exists():
        target = resolve_safe_path(workspace, f"{ASSETS_DIR}/{Path(name).stem}-{n}{suffix}")
        n += 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    kind = "image" if suffix in IMAGE else "text" if suffix in TEXT else "file"
    if kind == "file":
        try:
            data.decode("utf-8")
            kind = "text"
        except UnicodeDecodeError:
            pass
    return {"path": to_relative(workspace, target), "name": target.name, "kind": kind, "size": len(data)}


def _size(n: int) -> str:
    return f"{n} B" if n < 1024 else f"{n / 1024:.0f} KB" if n < 1024 * 1024 else f"{n / 1048576:.1f} MB"


def build_message(text: str, workspace: Path, paths: list[str]) -> str:
    """The user's text plus a block describing the attached files (stored and sent as one message)."""
    if not paths:
        return text
    lines = []
    for rel in paths[:MAX_FILES]:
        p = resolve_safe_path(workspace, rel)
        if not p.is_file():
            continue
        suffix = p.suffix.lower()
        size = p.stat().st_size
        if suffix in IMAGE:
            lines.append(f"- {rel} (image, {_size(size)}). Saved in the project; you cannot see it, but the app can use it.")
            continue
        try:
            content = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            lines.append(f"- {rel} ({_size(size)}). Saved in the project.")
            continue
        if len(content) <= MAX_INLINE_CHARS:
            lines.append(f"- {rel} ({_size(size)}):\n```\n{content}\n```")
        else:
            lines.append(f"- {rel} ({_size(size)}, too long to include). Use read_file to read it.")
    return f"{text}{MARK}" + "\n".join(lines) + MARK_END if lines else text


ELEMENT = re.compile(r"\n\n<selected-element>\n.*?\nselector: (.*?)\ntag: (.*?)\ntext: (.*?)\nhtml: (.*?)\n</selected-element>", re.S)


def split_element(text: str) -> tuple[str, dict | None]:
    """The element the user picked in the preview (see web/js/chat/store.js elementBlock)."""
    m = ELEMENT.search(text)
    if not m:
        return text, None
    return text[:m.start()] + text[m.end():], {"selector": m[1], "tag": m[2], "text": m[3], "html": m[4]}


def split_message(content: str) -> tuple[str, list[str]]:
    """Inverse of build_message for the chat view: (text, attached paths)."""
    i = content.find(MARK)
    if i < 0:
        return content, []
    block = content[i + len(MARK):]
    paths = re.findall(r"^- (\S+) \(", block, re.M)
    return content[:i], paths
