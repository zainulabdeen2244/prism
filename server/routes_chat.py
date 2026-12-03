"""Chat: start an agent turn and stream its events as NDJSON; stop; interrupt; approve.

A project runs one reply at a time (its chats share the same files)."""

import asyncio
import json
import queue
import threading

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from typing import Literal

from pydantic import BaseModel, Field, model_validator

import config
from llm.providers import full_id
from core import attachments
from core.agent import BUILD_WORDS, Run, plan_turn
from core.workspace import list_files
from core.events import merge_deltas
from core.sandbox import SandboxError

from . import state

def _model(choice: str | None) -> str | None:
    """The model picked in Settings, if it is on the menu. Bare GLM names saved by older
    versions ("glm-4.5-flash") are read as "glm:glm-4.5-flash"."""
    if not choice:
        return None
    full = full_id(choice)
    return full if full in config.MODELS else None


router = APIRouter(prefix="/api/chats/{chat_id}")


class MessageIn(BaseModel):
    message: str = Field(default="", max_length=20_000)
    attachments: list[str] = Field(default_factory=list, max_length=attachments.MAX_FILES)

    @model_validator(mode="after")
    def not_empty(self):
        if not self.message.strip() and not self.attachments:
            raise ValueError("Type a message or attach a file")
        return self


class ChatIn(MessageIn):
    ask_before_bash: bool = config.ASK_BEFORE_BASH
    reasoning_effort: Literal["low", "high", "max"] | None = None  # None = .env default
    interactive_ui: bool = True
    model: str | None = None  # one of config.MODELS (Settings > Model); None = .env default
    boost_first_build: bool = True  # think harder for the first build of an empty project


class InterruptIn(MessageIn):
    urgent: bool = False


class InterruptCancelIn(BaseModel):
    id: str


class ApprovalIn(BaseModel):
    approval_id: str
    approved: bool


def _message(project_id: str, body: MessageIn) -> str:
    try:
        return attachments.build_message(body.message.strip(), state.workspace_for(project_id), body.attachments)
    except SandboxError as e:
        raise HTTPException(400, str(e)) from e


def _replay(run: Run, workspace, text: str) -> None:
    """Dev only (PRISM_REPLAY=recording.json): streams a recorded turn at its real timing
    instead of calling the model, to test the UI without spending tokens."""
    import time
    recording = json.loads(open(config.REPLAY_FILE, encoding="utf-8").read())
    start = time.time()
    try:
        for item in recording[0]["events"]:
            delay = item["t"] - (time.time() - start)
            if delay > 0:
                time.sleep(delay)
            if run.stop.is_set():
                run.emit("done", reason="stopped")
                return
            if item["ev"]["type"] != "files_changed":
                run.events.put(item["ev"])
    finally:
        run.finished.set()
        run.events.put(None)


def _own_run(chat: dict) -> Run | None:
    run = state.active_run(chat["project_id"])
    return run if run and run.chat_id == chat["id"] else None


@router.post("/chat")
async def chat(chat_id: str, body: ChatIn, request: Request):
    chat = state.require_chat(chat_id)
    project_id = chat["project_id"]
    workspace = state.workspace_for(project_id)
    text = _message(project_id, body)
    effort = body.reasoning_effort
    # A polished first version: High thinking until the first files are written, then Low. Not for the
    # plan reply a new project starts with (no files yet), only once the plan is agreed or skipped.
    boost = bool(body.boost_first_build and effort in (None, "low") and not list_files(workspace)
                 and BUILD_WORDS.search(body.message)
                 and not plan_turn(state.db, chat_id, body.message, workspace, saved=False))
    with state.runs_lock:
        current = state.active_run(project_id)
        if current:
            where = "this chat" if current.chat_id == chat_id else "another chat of this project"
            raise HTTPException(409, f"PRISM is already working in {where}")
        run = Run(chat_id, body.ask_before_bash, project_id=project_id,
                  reasoning_effort=effort, interactive_ui=body.interactive_ui,
                  model=_model(body.model))
        run.boost_first_build = boost
        state.runs[project_id] = run

    target = _replay if config.REPLAY_FILE else state.agent.run_turn
    threading.Thread(target=target, args=(run, workspace, text), daemon=True).start()

    async def stream():
        try:
            while True:
                try:
                    ev = await asyncio.to_thread(run.events.get, True, 0.5)
                except queue.Empty:
                    if await request.is_disconnected():
                        break
                    continue
                # Send what is already waiting in one write (never wait for more), with
                # consecutive text pieces merged: fewer, steadier chunks for the browser.
                batch, ended = [ev], ev is None
                while not ended:
                    try:
                        nxt = run.events.get_nowait()
                    except queue.Empty:
                        break
                    ended = nxt is None
                    if not ended:
                        batch.append(nxt)
                batch = [e for e in batch if e is not None]
                if batch:
                    yield "".join(json.dumps(e) + "\n" for e in merge_deltas(batch))
                if ended:
                    break
        finally:
            if not run.finished.is_set():
                run.stop.set()  # browser went away: stop the agent at the next safe point

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/stop")
def stop(chat_id: str):
    run = _own_run(state.require_chat(chat_id))
    if run:
        run.stop.set()
    return {"stopping": bool(run)}


@router.post("/interrupt")
def interrupt(chat_id: str, body: InterruptIn):
    """A message sent while PRISM works: read at its next step (right away when urgent)."""
    chat = state.require_chat(chat_id)
    run = _own_run(chat)
    text = _message(chat["project_id"], body)
    interrupt_id = run.interrupt(text, body.urgent, shown=body.message.strip(), attachments=body.attachments) if run else None
    if interrupt_id is None:
        raise HTTPException(409, "PRISM is not working in this chat right now; send the message normally")
    return {"id": interrupt_id}


@router.post("/interrupt/cancel")
def cancel_interrupt(chat_id: str, body: InterruptCancelIn):
    run = _own_run(state.require_chat(chat_id))
    return {"cancelled": bool(run and run.cancel_interrupt(body.id))}


@router.post("/approve")
def approve(chat_id: str, body: ApprovalIn):
    run = _own_run(state.require_chat(chat_id))
    if not run or not run.resolve_approval(body.approval_id, body.approved):
        raise HTTPException(404, "No pending approval with that id")
    return {"ok": True}


@router.get("/status")
def status(chat_id: str):
    chat = state.require_chat(chat_id)
    run = state.active_run(chat["project_id"])
    return {"running": bool(run and run.chat_id == chat_id),
            "busy_chat": run.chat_id if run and run.chat_id != chat_id else None}
