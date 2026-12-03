"""Projects and their chats: list (the sidebar), create, rename, delete, history, download."""

import io
import shutil
import zipfile

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from core import versions
from core.workspace import list_files
from memory.history import is_unfinished, ui_turns

from . import state

router = APIRouter(prefix="/api")


class ProjectIn(BaseModel):
    name: str = Field(default="Untitled app", max_length=80)


class ChatIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)


def _not_running(project_id: str, what: str) -> None:
    if state.active_run(project_id):
        raise HTTPException(409, f"PRISM is working in this project. Stop it before deleting the {what}.")


# ---- projects -----------------------------------------------------------

@router.get("/projects")
def list_projects():
    projects = state.db.list_projects()
    for p in projects:
        run = state.active_run(p["id"])
        p["running_chat"] = run.chat_id if run else None
    return projects


@router.post("/projects")
def create_project(body: ProjectIn):
    project = state.db.create_project(body.name.strip() or "Untitled app")
    state.workspace_for(project["id"])
    chat = state.db.create_chat(project["id"])
    return {"project": project, "chat": chat}


@router.patch("/projects/{project_id}")
def rename_project(project_id: str, body: ProjectIn):
    state.require_project(project_id)
    state.db.rename_project(project_id, body.name.strip() or "Untitled app")
    return state.db.get_project(project_id)


@router.delete("/projects/{project_id}")
def delete_project(project_id: str):
    state.require_project(project_id)
    with state.runs_lock:
        _not_running(project_id, "project")
        state.runs.pop(project_id, None)
    state.db.delete_project(project_id)
    shutil.rmtree(state.workspace_for(project_id), ignore_errors=True)
    versions.delete_all(project_id)
    return {"ok": True}


@router.get("/projects/{project_id}/download")
def download(project_id: str):
    project = state.require_project(project_id)
    root = state.workspace_for(project_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in list_files(root):
            zf.write(root / f["path"], f["path"])
    safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in project["name"]).strip("-") or "app"
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{safe_name}.zip"'})


# ---- chats --------------------------------------------------------------

@router.post("/projects/{project_id}/chats")
def create_chat(project_id: str):
    state.require_project(project_id)
    return state.db.create_chat(project_id)


@router.patch("/chats/{chat_id}")
def rename_chat(chat_id: str, body: ChatIn):
    state.require_chat(chat_id)
    state.db.rename_chat(chat_id, body.title.strip())
    return state.db.get_chat(chat_id)


@router.delete("/chats/{chat_id}")
def delete_chat(chat_id: str):
    chat = state.require_chat(chat_id)
    with state.runs_lock:
        run = state.active_run(chat["project_id"])
        if run and run.chat_id == chat_id:
            raise HTTPException(409, "PRISM is working in this chat. Stop it before deleting the chat.")
    state.db.delete_chat(chat_id)
    return {"ok": True}


@router.get("/chats/{chat_id}/messages")
def get_messages(chat_id: str):
    chat = state.require_chat(chat_id)
    turns = ui_turns(state.db, chat_id)
    by_message = {v["message_id"]: v for v in state.db.list_versions(chat["project_id"]) if v["message_id"]}
    for t in turns:
        v = by_message.get(t.get("message_id"))
        t["version"] = {"number": v["number"], "title": v["title"]} if v else None
    # The last reply was cut off (e.g. PRISM restarted) and nothing is working on it now.
    run = state.active_run(chat["project_id"])
    if turns and is_unfinished(turns[-1]) and not (run and run.chat_id == chat_id):
        turns[-1]["interrupted"] = True
    return turns


# ---- versions (undo) ------------------------------------------------------

@router.get("/projects/{project_id}/versions")
def list_versions(project_id: str):
    state.require_project(project_id)
    return state.db.list_versions(project_id)


@router.post("/projects/{project_id}/versions/{number}/restore")
def restore_version(project_id: str, number: int):
    state.require_project(project_id)
    with state.runs_lock:
        if state.active_run(project_id):
            raise HTTPException(409, "PRISM is working in this project. Wait for it or press Stop first.")
        try:
            v = versions.restore(state.db, project_id, state.workspace_for(project_id), number)
        except FileNotFoundError as e:
            raise HTTPException(404, str(e)) from e
        except versions.RestoreError as e:
            raise HTTPException(409, str(e)) from e
    return v


# ---- usage ----------------------------------------------------------------

@router.get("/usage")
def usage():
    return state.db.usage_summary()
