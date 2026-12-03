"""Version history: a copy of the project's files after every reply that changed them.

data/versions/<project_id>/<number>/ holds the files; the `versions` table holds the list.
Version 0 is the project as it was before PRISM's first change, so even the first build can
be undone. Restoring first saves the current files as a new version, so it can be undone too.
Each version is a full copy, so only the newest KEEP versions (plus version 0) are kept.
"""

import os
import shutil
from pathlib import Path

import config
from memory.db import Database

from .workspace import IGNORED_DIRS, list_files

KEEP = int(os.environ.get("PRISM_KEEP_VERSIONS", "30"))  # newest versions kept per project (v0 always)


class RestoreError(Exception):
    """Some files could not be put back (usually a file open in another program on Windows)."""


def _long(path: Path) -> Path:
    r"""Windows paths over 260 characters need the \?\ prefix (deep project folders + version dirs)."""
    if os.name != "nt":
        return path
    p = str(path.resolve())
    return Path(p if p.startswith("\\\\?\\") else "\\\\?\\" + p)


def _dir(project_id: str, number: int) -> Path:
    return config.DATA_DIR / "versions" / project_id / str(number)


def _copy_files(src: Path, dst: Path) -> int:
    src, dst = _long(src), _long(dst)
    files = list_files(src)
    dst.mkdir(parents=True, exist_ok=True)
    for f in files:
        target = dst / f["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / f["path"], target)
    return len(files)


def snapshot(db: Database, project_id: str, workspace: Path, title: str,
             chat_id: str | None = None, message_id: int | None = None) -> dict:
    number = db.next_version_number(project_id)
    count = _copy_files(workspace, _dir(project_id, number))
    version = db.add_version(project_id, number, title, chat_id, message_id, count)
    prune(db, project_id)
    return version


def prune(db: Database, project_id: str, keep: int = KEEP) -> list[int]:
    """Deletes all but the newest `keep` versions. Version 0 (before PRISM's first change) stays."""
    numbers = [v["number"] for v in db.list_versions(project_id)]  # newest first
    old = [n for n in numbers[keep:] if n != 0]
    for n in old:
        shutil.rmtree(_long(_dir(project_id, n)), ignore_errors=True)
    db.delete_versions(project_id, old)
    return old


def ensure_start(db: Database, project_id: str, workspace: Path) -> None:
    """Saves version 0 (the project before PRISM's first change) if there is none yet."""
    if db.next_version_number(project_id) == 0:
        snapshot(db, project_id, workspace, "Start")


def restore(db: Database, project_id: str, workspace: Path, number: int) -> dict:
    src = _dir(project_id, number)
    if not src.is_dir():
        raise FileNotFoundError(f"Version {number} not found")
    before = snapshot(db, project_id, workspace, f"Before restoring v{number}")
    failed: list[str] = []
    # Versions never hold node_modules/.git (see IGNORED_DIRS), so restoring leaves them alone.
    for child in _long(workspace).iterdir():
        if child.name in IGNORED_DIRS:
            continue
        try:
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        except OSError:
            failed.append(child.name)
    try:
        _copy_files(src, workspace)
    except OSError as e:
        failed.append(getattr(e, "filename", None) and Path(e.filename).name or str(e))
    if failed:
        raise RestoreError(
            f"Could not fully restore v{number}: {', '.join(sorted(set(failed))[:5])} "
            f"could not be replaced (is a file open in another program?). Close it and restore again, "
            f"or restore v{before['number']} to get back the files from just before.")
    return snapshot(db, project_id, workspace, f"Restored v{number}")


def delete_all(project_id: str) -> None:
    shutil.rmtree(_long(config.DATA_DIR / "versions" / project_id), ignore_errors=True)
