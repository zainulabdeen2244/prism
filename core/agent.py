"""The single-agent loop: LLM -> tool calls -> results -> LLM ... until it answers in text.

Each user message runs in a background thread (`Run`) that pushes events to a
queue; the HTTP layer streams that queue to the browser. Approvals (for bash)
pause the thread until the user clicks Approve/Deny or presses Stop.
"""

import json
import re
import logging
import queue
import secrets
import threading
from pathlib import Path

import config
from llm.base import LLMCancelled, LLMError, LLMProvider
from memory import history
from memory.db import Database, title_from
from tools.base import ToolContext, ToolResult
from tools.registry import ToolRegistry

from .events import event, summarize_args, truncate
from .prompts import build_files_note, build_system_prompt
from . import versions
from .skills import SkillLibrary
from .workspace import list_files, list_folders

log = logging.getLogger("prism.agent")

HISTORY_TOOL_OUTPUT_LIMIT = 16_000  # chars of a tool result kept in the LLM history
SKILL_OUTPUT_LIMIT = 60_000  # skills are longer and read once
APPROVAL_TOOLS = {"bash"}
CHANGING_TOOLS = {"write_file", "edit_file", "manage_files", "bash"}


class Run:
    """State of one in-flight agent turn for one chat."""

    def __init__(self, chat_id: str, ask_before_bash: bool, project_id: str | None = None,
                 reasoning_effort: str | None = None, interactive_ui: bool = True, model: str | None = None):
        self.chat_id = chat_id
        self.reasoning_effort = reasoning_effort  # None = the server default (.env)
        self.model = model                        # None = the server default (.env)
        self.interactive_ui = interactive_ui      # answer with OpenUI cards
        self.changed_files = False                # this reply changed the project (save a version)
        self.boost_first_build = False            # High thinking only until the first files exist
        self.project_id = project_id
        self.ask_before_bash = ask_before_bash
        self.events: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.finished = threading.Event()
        self._approvals: dict[str, list] = {}  # id -> [threading.Event, approved]
        self._lock = threading.Lock()
        self.current_call_id: str | None = None  # the tool call being executed (for approvals)
        # Messages the user sends while this turn runs. They are read at the next safe step;
        # an urgent one also cancels the model reply or tools in progress.
        self._inbox: list[dict] = []
        self._accepting = True
        self.urgent = threading.Event()

    def emit(self, type_: str, **data) -> None:
        self.events.put(event(type_, **data))

    def approve(self, tool: str, summary: str) -> bool:
        if tool not in APPROVAL_TOOLS or not self.ask_before_bash:
            return True
        approval_id = secrets.token_hex(6)
        waiter = threading.Event()
        with self._lock:
            self._approvals[approval_id] = [waiter, False]
        self.emit("approval_request", approval_id=approval_id, call_id=self.current_call_id, tool=tool, summary=summary)
        while not waiter.wait(0.5):
            if self.interrupted():
                break
        with self._lock:
            return self._approvals.pop(approval_id, [None, False])[1]

    # ---- messages sent mid-turn ------------------------------------------

    def interrupt(self, text: str, urgent: bool, shown: str | None = None,
                  attachments: list[str] | None = None) -> str | None:
        """Adds a message for the agent to read at its next step. None once the turn is closing.
        `text` is what the model reads; `shown` and `attachments` are what the chat displays."""
        item = {"id": secrets.token_hex(6), "text": text, "urgent": urgent,
                "shown": text if shown is None else shown, "attachments": attachments or []}
        with self._lock:
            if not self._accepting:
                return None
            self._inbox.append(item)
        if urgent:
            self.urgent.set()
        self.emit("interrupt_queued", id=item["id"], text=item["shown"], attachments=item["attachments"], urgent=urgent)
        return item["id"]

    def cancel_interrupt(self, interrupt_id: str) -> bool:
        with self._lock:
            before = len(self._inbox)
            self._inbox = [i for i in self._inbox if i["id"] != interrupt_id]
            removed = len(self._inbox) < before
            if not any(i["urgent"] for i in self._inbox):
                self.urgent.clear()
        if removed:
            self.emit("interrupt_cancelled", id=interrupt_id)
        return removed

    def take_interrupts(self) -> list[dict]:
        with self._lock:
            items, self._inbox = self._inbox, []
            self.urgent.clear()
        return items

    def close_if_idle(self) -> bool:
        """Stops accepting messages unless one is waiting (then the turn must go on)."""
        with self._lock:
            if self._inbox:
                return False
            self._accepting = False
            return True

    def close(self) -> list[dict]:
        with self._lock:
            self._accepting = False
            items, self._inbox = self._inbox, []
        return items

    def interrupted(self) -> bool:
        return self.stop.is_set() or self.urgent.is_set()

    def resolve_approval(self, approval_id: str, approved: bool) -> bool:
        with self._lock:
            entry = self._approvals.get(approval_id)
            if entry is None:
                return False
            entry[1] = approved
            entry[0].set()
            return True


def _normalize_tool_calls(raw) -> list[dict]:
    calls = []
    for i, c in enumerate(raw or []):
        fn = c.get("function") or {}
        args = fn.get("arguments")
        calls.append({
            "id": c.get("id") or f"call_{secrets.token_hex(4)}_{i}",
            "type": "function",
            "function": {
                "name": fn.get("name", ""),
                "arguments": args if isinstance(args, str) else json.dumps(args or {}),
            },
        })
    return calls


class _DeltaRelay:
    """Forwards a streaming reply to the UI as it arrives. For a provider that does not
    stream, `finish` sends the whole reply at once, so the UI sees the same events."""

    def __init__(self, run: Run):
        self.run = run
        self.sent_text = False
        self.started_tools: set[str] = set()

    def on_delta(self, kind: str, data: dict) -> None:
        if kind == "text":
            self.sent_text = True
            self.run.emit("text_delta", text=data["text"])
        elif kind == "reasoning":
            self.run.emit("reasoning_delta", text=data["text"])
        elif kind == "tool_start":
            self.started_tools.add(data["id"])
            self.run.emit("tool_start", id=data["id"], name=data["name"])
        elif kind == "tool_args":
            self.run.emit("tool_args_delta", id=data["id"], delta=data["delta"])

    def finish(self, content: str, calls: list[dict]) -> None:
        if content and not self.sent_text:
            self.run.emit("text_delta", text=content)
        for call in calls:
            if call["id"] not in self.started_tools:
                self.run.emit("tool_start", id=call["id"], name=call["function"]["name"])
                self.run.emit("tool_args_delta", id=call["id"], delta=call["function"]["arguments"])


BUILD_WORDS = re.compile(
    r"\b(build|make|create|add|change|edit|update|fix|remove|delete|design|website|web ?site|app|page|"
    r"file|code|html|css|javascript|js|button|style|colou?r|layout|run|install|search|look up|find|read|"
    r"download|fetch|url|https?|github|deploy|bug|error|broken|doesn'?t work|not working)\b", re.I)


# "Build it" (the plan's button) or an explicit "just build" skips the plan.
SKIP_PLAN = re.compile(r"\b(just build|no plan|without (a )?plan|skip the plan|build it|start building)\b", re.I)


def plan_turn(db, chat_id: str, text: str, workspace: Path, saved: bool) -> bool:
    """A new project starts with a plan: the first build request in an empty project gets a plan
    reply, with no tools, so no files can be written before the user agrees. `saved`: the current
    message is already in the chat (skip it when looking for an earlier build request)."""
    if list_files(workspace) or not BUILD_WORDS.search(text) or SKIP_PLAN.search(text):
        return False
    users = [m for m in db.get_messages(chat_id) if m["role"] == "user"]
    if saved:
        users = users[:-1]
    return not any(BUILD_WORDS.search(m["content"] or "") for m in users)


def _may_need_tools(text: str, workspace: Path) -> bool:
    return bool(BUILD_WORDS.search(text)) or bool(list_files(workspace))


def _usage(raw: dict | None) -> dict:
    """Token counts in one shape: prompt, cached (prompt tokens GLM served from its cache),
    completion, and from_cache (the whole reply came from PRISM's own response cache)."""
    raw = raw or {}
    return {
        "prompt": raw.get("prompt_tokens", 0),
        "cached": (raw.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
        "completion": raw.get("completion_tokens", 0),
        "from_cache": bool(raw.get("from_cache")),
    }


class Agent:
    def __init__(self, db: Database, llm: LLMProvider, tools: ToolRegistry, skills: SkillLibrary):
        self.db = db
        self.llm = llm
        self.tools = tools
        self.skills = skills

    def run_turn(self, run: Run, workspace: Path, user_text: str) -> None:
        """Runs one user turn to completion. Always ends with a `done` event."""
        sid = run.chat_id
        try:
            chat = self.db.get_chat(sid) or {}
            session = self.db.get_project(chat.get("project_id", "")) or {"name": "Untitled"}
            user_message_id = self.db.add_message(sid, "user", user_text)
            ctx = ToolContext(workspace=workspace, skills=self.skills, approve=run.approve)
            # Fixed for the whole turn, so GLM's prompt cache keeps hitting (see core/prompts.py).
            system = {"role": "system", "content": build_system_prompt(session["name"], self.skills, interactive=run.interactive_ui)}
            # Tools cost ~600 tokens per request. A chat in an empty project ("hello", "plan my trip")
            # cannot need them, so they are left out; any build word or existing file brings them back.
            schemas = self.tools.schemas() if _may_need_tools(user_text, workspace) else []
            planning = plan_turn(self.db, sid, user_text, workspace, saved=True)
            if planning:
                schemas = []  # enforced in code, not only asked for in the prompt

            for step in range(config.MAX_STEPS):
                if run.stop.is_set():
                    run.emit("done", reason="stopped")
                    return
                for item in run.take_interrupts():
                    self.db.add_message(sid, "user", item["text"])
                    run.emit("interrupt_delivered", id=item["id"])

                note = build_files_note(list_files(workspace), list_folders(workspace))
                if planning:
                    note = {**note, "content": note["content"] + "\nNew project: reply with the plan now (see Plan first)."}
                messages = [system, *history.llm_context(self.db, sid, config.HISTORY_LIMIT), note]
                run.emit("llm_start", step=step)
                deltas = _DeltaRelay(run)
                try:
                    reply = self.llm.chat(messages, schemas, on_delta=deltas.on_delta, should_stop=run.interrupted,
                                          reasoning_effort="high" if run.boost_first_build and not run.changed_files
                                          else run.reasoning_effort, model=run.model)
                except LLMCancelled as e:
                    if e.partial_content.strip():
                        self.db.add_message(sid, "assistant", e.partial_content.strip())
                    run.emit("llm_done", usage=_usage(None))
                    if run.stop.is_set():
                        run.emit("done", reason="stopped")
                        return
                    continue  # an urgent message arrived: read it now

                content = (reply.get("content") or "").strip()
                calls = _normalize_tool_calls(reply.get("tool_calls"))
                deltas.finish(content, calls)
                usage = _usage(reply.get("usage"))
                run.emit("llm_done", usage=usage)
                if run.project_id and not usage["from_cache"]:
                    self.db.record_usage(run.project_id, sid, run.model or getattr(self.llm, "model", ""),
                                         usage["prompt"], usage["cached"], usage["completion"])
                self.db.add_message(sid, "assistant", content, tool_calls=calls or None)
                if not calls:
                    if run.close_if_idle():
                        run.emit("done", reason="complete")
                        return
                    continue  # the user sent something while PRISM was answering

                for call in calls:
                    name, raw_args = call["function"]["name"], call["function"]["arguments"]
                    if run.stop.is_set():
                        # Still record a result so the history stays valid for the next turn.
                        result = ToolResult(False, "Cancelled: the user pressed Stop.")
                    elif run.urgent.is_set():
                        result = ToolResult(False, "Skipped: the user sent a new message first. Read it before continuing.")
                    else:
                        try:
                            args = ToolRegistry.parse_args(raw_args)
                        except ValueError:
                            args = {}
                        run.current_call_id = call["id"]
                        run.emit("tool_call", id=call["id"], name=name, summary=summarize_args(name, args))
                        if name in CHANGING_TOOLS and run.project_id and not run.changed_files:
                            versions.ensure_start(self.db, run.project_id, workspace)  # undo even the first build
                        result = self.tools.execute(name, raw_args, ctx)
                        run.current_call_id = None

                    self.db.add_message(
                        sid, "tool", truncate(result.output, SKILL_OUTPUT_LIMIT if name == "load_skill" else HISTORY_TOOL_OUTPUT_LIMIT),
                        tool_call_id=call["id"], is_error=not result.ok,
                    )
                    run.emit("tool_result", id=call["id"], name=name, ok=result.ok, output=truncate(result.output))
                    if result.changed:
                        run.changed_files = True
                        run.emit("files_changed", paths=result.changed)

            run.emit("error", message=f"Stopped after {config.MAX_STEPS} steps (step limit). Send a message to continue.")
            run.emit("done", reason="step_limit")
        except LLMError as e:
            run.emit("error", message=str(e))
            run.emit("done", reason="error")
        except Exception as e:
            log.exception("Agent turn crashed")
            run.emit("error", message=f"Internal error: {type(e).__name__}: {e}")
            run.emit("done", reason="error")
        finally:
            # A reply that changed files becomes a version the user can go back to.
            if run.changed_files and run.project_id:
                try:
                    v = versions.snapshot(self.db, run.project_id, workspace, title_from(user_text), sid,
                                          locals().get("user_message_id"))
                    run.emit("version_saved", number=v["number"], title=v["title"])
                except Exception:
                    log.exception("Could not save a version")
            # Messages that arrived too late for this turn go back to the UI to send next.
            for item in run.close():
                run.emit("interrupt_returned", id=item["id"], text=item["shown"], attachments=item["attachments"])
            run.finished.set()
            run.events.put(None)  # end-of-stream sentinel
