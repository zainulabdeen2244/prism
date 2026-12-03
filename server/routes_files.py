"""Workspace files for the Code tab, and files attached to chat messages."""

from fastapi import APIRouter, HTTPException
import base64
import binascii

from pydantic import BaseModel, Field

from core import attachments
from core.sandbox import SandboxError, resolve_safe_path
import shutil

from core.workspace import list_files, list_folders

from . import state

router = APIRouter(prefix="/api/projects/{project_id}")

MAX_EDIT_BYTES = 1024 * 1024


class FileIn(BaseModel):
    path: str
    content: str


def _safe(project_id: str, path: str):
    state.require_project(project_id)
    try:
        return resolve_safe_path(state.workspace_for(project_id), path)
    except SandboxError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/files")
def get_files(project_id: str):
    state.require_project(project_id)
    return list_files(state.workspace_for(project_id))


@router.get("/tree")
def get_tree(project_id: str):
    """Files and folders (empty ones too) for the Files panel."""
    state.require_project(project_id)
    ws = state.workspace_for(project_id)
    return {"files": list_files(ws), "folders": list_folders(ws)}


class PathIn(BaseModel):
    path: str


class MoveIn(BaseModel):
    path: str
    to: str


def _not_busy(project_id: str):
    if state.active_run(project_id):
        raise HTTPException(409, "PRISM is working on this project. Try again when it finishes.")


@router.post("/folder")
def new_folder(project_id: str, body: PathIn):
    _not_busy(project_id)
    p = _safe(project_id, body.path)
    if p.exists():
        raise HTTPException(409, "A file or folder with that name already exists")
    p.mkdir(parents=True)
    return {"ok": True}


@router.post("/move")
def move(project_id: str, body: MoveIn):
    """Rename or move a file or folder (a case-only rename works on Windows too)."""
    _not_busy(project_id)
    src, dst = _safe(project_id, body.path), _safe(project_id, body.to)
    root = state.workspace_for(project_id).resolve()
    if not src.exists():
        raise HTTPException(404, "Not found")
    if src == root or dst == root:
        raise HTTPException(400, "Not allowed on the project folder")
    same = dst.exists() and src.samefile(dst)
    if dst.exists() and not same:
        raise HTTPException(409, "A file or folder with that name already exists")
    if src.is_dir() and src in dst.parents:
        raise HTTPException(400, "Cannot move a folder inside itself")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if same:  # case-only rename: Windows resolves to the old casing, so take the requested name
        dst = dst.with_name(body.to.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1])
        tmp = src.with_name(src.name + ".prism-tmp")
        src.rename(tmp)
        tmp.rename(dst)
    else:
        shutil.move(str(src), str(dst))
    return {"ok": True}


@router.delete("/folder")
def delete_folder(project_id: str, path: str):
    _not_busy(project_id)
    p = _safe(project_id, path)
    if p == state.workspace_for(project_id).resolve() or not p.is_dir():
        raise HTTPException(404, "Folder not found")
    shutil.rmtree(p)
    return {"ok": True}


@router.get("/file")
def read_file(project_id: str, path: str):
    p = _safe(project_id, path)
    if not p.is_file():
        raise HTTPException(404, "File not found")
    if p.stat().st_size > MAX_EDIT_BYTES:
        return {"path": path, "content": None, "binary": True}
    try:
        return {"path": path, "content": p.read_text(encoding="utf-8"), "binary": False}
    except UnicodeDecodeError:
        return {"path": path, "content": None, "binary": True}


@router.put("/file")
def save_file(project_id: str, body: FileIn):
    if len(body.content.encode("utf-8")) > MAX_EDIT_BYTES:
        raise HTTPException(413, "File too large")
    p = _safe(project_id, body.path)
    if p.is_dir():
        raise HTTPException(400, "Path is a folder")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body.content, encoding="utf-8", newline="\n")
    return {"ok": True}


@router.delete("/file")
def delete_file(project_id: str, path: str):
    p = _safe(project_id, path)
    if not p.is_file():
        raise HTTPException(404, "File not found")
    p.unlink()
    return {"ok": True}


class UploadIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    data: str  # base64


class UploadsIn(BaseModel):
    files: list[UploadIn] = Field(min_length=1, max_length=attachments.MAX_FILES)


@router.post("/attachments")
def upload_attachments(project_id: str, body: UploadsIn):
    """Saves files attached in the chat into the project's assets/ folder."""
    state.require_project(project_id)
    workspace = state.workspace_for(project_id)
    saved = []
    for f in body.files:
        try:
            data = base64.b64decode(f.data, validate=True)
        except (binascii.Error, ValueError) as e:
            raise HTTPException(400, f"{f.name}: not valid base64") from e
        try:
            saved.append(attachments.save(workspace, f.name, data))
        except (attachments.AttachmentError, SandboxError) as e:
            raise HTTPException(400, str(e)) from e
    return saved
