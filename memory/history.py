"""Turns stored messages into (a) LLM context and (b) the turns the chat panel shows."""

import json

from core.attachments import split_element, split_message
from core.events import summarize_args, truncate

from .db import Database


def context_start(count: int, limit: int) -> int:
    """Index of the first message sent as context.

    The window moves in steps of half the limit instead of one message at a time, so the
    start of the prompt stays identical for many requests and GLM's prompt cache keeps hitting.
    """
    if count <= limit:
        return 0
    step = max(1, limit // 2)
    return -(-(count - limit) // step) * step  # ceil to a multiple of step


def llm_context(db: Database, chat_id: str, limit: int) -> list[dict]:
    """Recent messages in OpenAI format, starting at a user message so we never send an
    orphaned tool result without its assistant tool call."""
    rows = db.get_messages(chat_id)
    # Never start after the user's latest message: in a long reply (30+ steps) the window
    # would otherwise begin inside the current turn, the loop below would drop everything
    # and GLM would get no messages at all (400 "messages parameter is illegal").
    last_user = max((i for i, r in enumerate(rows) if r["role"] == "user"), default=0)
    rows = rows[min(context_start(len(rows), limit), last_user):]
    while rows and rows[0]["role"] != "user":
        rows.pop(0)
    messages = []
    for r in rows:
        if r["role"] == "assistant":
            msg = {"role": "assistant", "content": r["content"]}
            if r["tool_calls"]:
                msg["tool_calls"] = r["tool_calls"]
            messages.append(msg)
        elif r["role"] == "tool":
            messages.append({"role": "tool", "tool_call_id": r["tool_call_id"], "content": r["content"]})
        else:
            messages.append({"role": "user", "content": r["content"]})
    return compact(_close_open_tool_calls(messages))


def _close_open_tool_calls(messages: list[dict]) -> list[dict]:
    """A reply cut off mid-step (PRISM restarted, crash) leaves tool calls without results,
    which the API rejects. Give each one a result that says what happened."""
    answered = {m.get("tool_call_id") for m in messages if m["role"] == "tool"}
    out = []
    for i, m in enumerate(messages):
        out.append(m)
        for c in m.get("tool_calls") or []:
            if c.get("id") not in answered:
                out.append({"role": "tool", "tool_call_id": c.get("id"),
                            "content": "Not run: PRISM was restarted before this step finished."})
    return out


def is_unfinished(turn: dict) -> bool:
    """The saved reply stops before PRISM's final answer (no text after the last tool)."""
    steps = turn.get("steps") or []
    return not steps or steps[-1].get("type") == "tool"


# ---- compaction: send the model what it needs, not everything it has seen -----------
#
# The API keeps no memory, so every request carries the conversation. Two rules keep that
# small, and both are deterministic (the same history always compacts to the same text),
# so GLM's prompt cache still matches the start of every request:
#   1. File contents the model WROTE are never sent back: the file exists, and the files note
#      plus read_file give the current version. (write_file / edit_file arguments)
#   2. Tool OUTPUTS are kept in full only for the last KEEP_RESULT_ROUNDS rounds of the
#      current turn; older ones become a one-line note. Skills stay for the whole turn
#      that loaded them.

KEEP_RESULT_ROUNDS = 2
LONG_ARG = 200         # characters; shorter write/edit arguments are kept as they are
SHORT_RESULT = 300     # tool outputs up to this size are never compacted
BIG_ARGS = {"write_file": ("content",), "edit_file": ("old_text", "new_text")}


def _lines(text: str) -> int:
    return text.count("\n") + 1 if text else 0


def _compact_call(call: dict) -> dict:
    fn = call.get("function") or {}
    fields = BIG_ARGS.get(fn.get("name"))
    if not fields:
        return call
    args = _parse_args(fn.get("arguments"))
    changed = False
    for f in fields:
        v = args.get(f)
        if isinstance(v, str) and len(v) > LONG_ARG:
            args[f] = f"[{_lines(v)} lines, omitted; read_file {args.get('path', 'the file')} to see the current version]"
            changed = True
    if not changed:
        return call
    return {**call, "function": {**fn, "arguments": json.dumps(args, ensure_ascii=False)}}


def _compact_result(content: str, name: str, args: dict) -> str:
    if len(content) <= SHORT_RESULT:
        return content
    if name == "load_skill":
        return f"[instructions of the {args.get('name', '')} skill were shown earlier; load_skill again if you need them]"
    if name == "read_file":
        return f"[contents of {args.get('path', 'the file')} were shown earlier ({_lines(content)} lines); read_file again if needed]"
    return content[:SHORT_RESULT] + f"\n[... {len(content) - SHORT_RESULT} more characters omitted]"


def compact(messages: list[dict]) -> list[dict]:
    calls: dict[str, tuple[str, dict]] = {}
    for m in messages:
        for c in m.get("tool_calls") or []:
            fn = c.get("function") or {}
            calls[c.get("id")] = (fn.get("name", ""), _parse_args(fn.get("arguments")))

    turn_start = max((i for i, m in enumerate(messages) if m["role"] == "user"), default=0)
    rounds = [i for i, m in enumerate(messages) if m["role"] == "assistant" and i > turn_start]
    keep_from = rounds[-KEEP_RESULT_ROUNDS] if len(rounds) >= KEEP_RESULT_ROUNDS else turn_start

    out = []
    for i, m in enumerate(messages):
        if m["role"] == "assistant" and m.get("tool_calls"):
            m = {**m, "tool_calls": [_compact_call(c) for c in m["tool_calls"]]}
        elif m["role"] == "tool":
            name, args = calls.get(m.get("tool_call_id"), ("", {}))
            old_turn = i < turn_start
            skill_this_turn = name == "load_skill" and not old_turn
            if (old_turn or i < keep_from) and not skill_this_turn:
                m = {**m, "content": _compact_result(m["content"], name, args)}
        out.append(m)
    return out


def _parse_args(raw) -> dict:
    try:
        args = json.loads(raw or "{}") if isinstance(raw, str) else raw
    except ValueError:
        return {}
    return args if isinstance(args, dict) else {}


def _line_count(text) -> int:
    return text.count("\n") + 1 if isinstance(text, str) and text else 0


def tool_step(call: dict) -> dict:
    """A tool call as the chat panel shows it (the same shape the live stream builds)."""
    fn = call.get("function", {})
    name = fn.get("name", "?")
    args = _parse_args(fn.get("arguments"))
    step = {"type": "tool", "id": call.get("id"), "name": name, "summary": summarize_args(name, args),
            "path": args.get("path") if isinstance(args.get("path"), str) else None, "ok": None, "output": ""}
    if name == "write_file":
        step["lines"] = _line_count(args.get("content"))
    elif name == "edit_file":
        step["lines"] = _line_count(args.get("new_text"))
    return step


def ui_turns(db: Database, chat_id: str) -> list[dict]:
    """One entry per user message: its prompt, timing, and the steps of the reply."""
    turns: list[dict] = []
    tools: dict[str, dict] = {}
    for r in db.get_messages(chat_id):
        if r["role"] == "user" or not turns:
            prompt, attached = split_message(r["content"]) if r["role"] == "user" else (None, [])
            prompt, element = split_element(prompt) if prompt else (prompt, None)
            turns.append({"prompt": prompt, "attachments": attached, "element": element, "message_id": r["id"],
                          "started_at": r["created_at"], "ended_at": r["created_at"], "steps": []})
            if r["role"] == "user":
                continue
        turn = turns[-1]
        turn["ended_at"] = r["created_at"]
        if r["role"] == "assistant":
            if r["content"]:
                turn["steps"].append({"type": "text", "text": r["content"]})
            for call in r["tool_calls"] or []:
                step = tool_step(call)
                tools[step["id"]] = step
                turn["steps"].append(step)
        elif r["role"] == "tool" and r["tool_call_id"] in tools:
            step = tools[r["tool_call_id"]]
            step["ok"] = not r["is_error"]
            step["output"] = truncate(r["content"])
    return turns
