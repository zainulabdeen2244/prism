"""Agent loop tests with a scripted fake LLM (no network, no API key)."""

import json

from core.agent import Agent, Run
from core.skills import SkillLibrary
from llm.base import LLMError, LLMProvider
from memory import history
from memory.db import Database
from tools.registry import ToolRegistry

from conftest import ROOT


class FakeLLM(LLMProvider):
    model = "fake"

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.tools_seen = []

    def chat(self, messages, tools, on_delta=None, should_stop=None, reasoning_effort=None, model=None):
        self.calls.append(messages)
        self.tools_seen.append(tools)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def tool_call(name, **args):
    return {"id": f"c_{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def drain(run):
    events = []
    while (ev := run.events.get()) is not None:
        events.append(ev)
    return events


def make(tmp_path, replies):
    db = Database(tmp_path / "t.db")
    project = db.create_project("Test app")
    chat = db.create_chat(project["id"])
    agent = Agent(db, FakeLLM(replies), ToolRegistry(), SkillLibrary(ROOT / "skills"))
    return db, chat["id"], agent


def test_builds_file_then_answers(tmp_path, workspace):
    db, sid, agent = make(tmp_path, [
        {"role": "assistant", "content": "", "tool_calls": [tool_call("write_file", path="index.html", content="<h1>Hi</h1>")]},
        {"role": "assistant", "content": "Built a hello page."},
    ])
    run = Run(sid, ask_before_bash=True)
    agent.run_turn(run, workspace, "just build a hello page")  # skips the plan of a new project
    events = drain(run)

    types = [e["type"] for e in events]
    assert types == [
        "llm_start", "tool_start", "tool_args_delta", "llm_done", "tool_call", "tool_result", "files_changed",
        "llm_start", "text_delta", "llm_done", "done",
    ]
    assert events[8] == {"type": "text_delta", "text": "Built a hello page."}
    assert events[-1]["reason"] == "complete"
    assert (workspace / "index.html").read_text() == "<h1>Hi</h1>"

    # History replays as valid OpenAI messages: user -> assistant(tool_calls) -> tool -> assistant
    ctx = history.llm_context(db, sid, 60)
    assert [m["role"] for m in ctx] == ["user", "assistant", "tool", "assistant"]
    assert ctx[2]["tool_call_id"] == "c_write_file"

    turns = history.ui_turns(db, sid)
    assert len(turns) == 1 and turns[0]["prompt"] == "just build a hello page"
    tool, text = turns[0]["steps"]
    assert tool["summary"] == "index.html" and tool["ok"] is True and tool["lines"] == 1
    assert text == {"type": "text", "text": "Built a hello page."}

    # The file list is a trailing note, so the system prompt is identical at every step.
    first, second = agent.llm.calls
    assert first[0] == second[0]
    assert first[-1]["content"].endswith("(empty: this is a new app)")
    assert "index.html" in second[-1]["content"]


def test_step_limit(tmp_path, workspace, monkeypatch):
    import config
    monkeypatch.setattr(config, "MAX_STEPS", 3)
    loop = {"role": "assistant", "content": "", "tool_calls": [tool_call("list_files")]}
    db, sid, agent = make(tmp_path, [loop] * 3)
    run = Run(sid, ask_before_bash=True)
    agent.run_turn(run, workspace, "loop forever")
    events = drain(run)
    assert events[-1] == {"type": "done", "reason": "step_limit"}


def test_llm_error_is_reported(tmp_path, workspace):
    db, sid, agent = make(tmp_path, [LLMError("bad key")])
    run = Run(sid, ask_before_bash=True)
    agent.run_turn(run, workspace, "hi")
    events = drain(run)
    assert events[1] == {"type": "error", "message": "bad key"}
    assert events[-1]["reason"] == "error"


def test_stop_before_start(tmp_path, workspace):
    db, sid, agent = make(tmp_path, [{"role": "assistant", "content": "never"}])
    run = Run(sid, ask_before_bash=True)
    run.stop.set()
    agent.run_turn(run, workspace, "hi")
    assert drain(run)[-1]["reason"] == "stopped"


def test_approval_flow(tmp_path):
    run = Run("abc", ask_before_bash=True)
    import threading
    result = {}
    t = threading.Thread(target=lambda: result.setdefault("ok", run.approve("bash", "ls")))
    t.start()
    req = run.events.get(timeout=2)
    assert req["type"] == "approval_request"
    assert run.resolve_approval(req["approval_id"], True)
    t.join(2)
    assert result["ok"] is True
    # Non-bash tools and disabled approval never block.
    assert run.approve("write_file", "x") is True
    assert Run("abc", ask_before_bash=False).approve("bash", "ls") is True


def test_stop_while_streaming_keeps_partial_text(tmp_path, workspace):
    from llm.base import LLMCancelled
    db, sid, agent = make(tmp_path, [LLMCancelled("Half an ans")])
    run = Run(sid, ask_before_bash=True)
    real_chat = agent.llm.chat

    def chat_then_stop(*args, **kwargs):
        run.stop.set()  # the user presses Stop while the reply streams
        return real_chat(*args, **kwargs)

    agent.llm.chat = chat_then_stop
    agent.run_turn(run, workspace, "hi")
    assert drain(run)[-1] == {"type": "done", "reason": "stopped"}
    assert history.ui_turns(db, sid)[0]["steps"] == [{"type": "text", "text": "Half an ans"}]


def test_context_window_moves_in_steps():
    from memory.history import context_start
    assert context_start(10, 60) == 0
    # Past the limit the start only moves every 30 messages, so the prompt prefix stays cached.
    starts = {context_start(n, 60) for n in range(61, 91)}
    assert starts == {30}
    assert context_start(91, 60) == 60
    assert all(n - context_start(n, 60) <= 60 for n in range(1, 500))


def test_new_project_starts_with_a_plan(tmp_path, workspace):
    """First build request in an empty project: no tools (so no files), a plan note; after the
    user agrees ("Build it") the tools are back."""
    db, sid, agent = make(tmp_path, [
        {"role": "assistant", "content": "Plan: a hero, a gallery, a contact form. Build it?"},
        {"role": "assistant", "content": "", "tool_calls": [tool_call("write_file", path="index.html", content="<h1>Hi</h1>")]},
        {"role": "assistant", "content": "Built."},
    ])
    agent.run_turn(Run(sid, ask_before_bash=False), workspace, "Build a portfolio site for a photographer")
    assert agent.llm.tools_seen[0] == []
    assert "reply with the plan now" in agent.llm.calls[0][-1]["content"]
    assert not (workspace / "index.html").exists()
    agent.run_turn(Run(sid, ask_before_bash=False), workspace, "Build it")
    assert agent.llm.tools_seen[1] and "plan now" not in agent.llm.calls[1][-1]["content"]
    assert (workspace / "index.html").exists()
    # Changes to an existing project never wait for a plan.
    from core.agent import plan_turn
    assert not plan_turn(db, sid, "make the title blue", workspace, saved=False)


def test_long_reply_keeps_the_users_message(tmp_path):
    """A 30+ step reply in a long chat: the window must not start inside the current turn
    (that sent GLM zero messages: 400 "messages parameter is illegal")."""
    db = Database(tmp_path / "t.db")
    sid = db.create_chat(db.create_project("Test app")["id"])["id"]
    for i in range(29):
        db.add_message(sid, "user" if i % 2 == 0 else "assistant", f"m{i}")
    db.add_message(sid, "user", "add real images")  # index 29
    for i in range(31):  # one long reply: 31 tool steps -> 92 messages in total
        db.add_message(sid, "assistant", "", tool_calls=[{"id": f"c{i}", "type": "function",
                       "function": {"name": "read_file", "arguments": "{}"}}])
        db.add_message(sid, "tool", "ok", tool_call_id=f"c{i}")
    ctx = history.llm_context(db, sid, 60)
    assert ctx and ctx[0] == {"role": "user", "content": "add real images"}
    calls = {c["id"] for m in ctx for c in m.get("tool_calls") or []}
    assert calls == {m["tool_call_id"] for m in ctx if m["role"] == "tool"}


class InterruptingLLM(FakeLLM):
    """Sends a user message (through the Run) during the given model call."""

    def __init__(self, replies, run_ref, at_call, text, urgent=False):
        super().__init__(replies)
        self.run_ref, self.at_call, self.text, self.urgent = run_ref, at_call, text, urgent

    def chat(self, messages, tools, on_delta=None, should_stop=None, reasoning_effort=None, model=None):
        if len(self.calls) == self.at_call:
            self.run_ref[0].interrupt(self.text, self.urgent)
        return super().chat(messages, tools, on_delta, should_stop)


def make_interrupting(tmp_path, replies, at_call, text, urgent=False):
    db = Database(tmp_path / "t.db")
    sid = db.create_chat(db.create_project("Test app")["id"])["id"]
    run = Run(sid, ask_before_bash=False)
    llm = InterruptingLLM(replies, [run], at_call, text, urgent)
    return db, sid, run, Agent(db, llm, ToolRegistry(), SkillLibrary(ROOT / "skills"))


def test_message_sent_mid_turn_is_read_at_next_step(tmp_path, workspace):
    db, sid, run, agent = make_interrupting(tmp_path, [
        {"role": "assistant", "content": "", "tool_calls": [tool_call("list_files")]},
        {"role": "assistant", "content": "Done, and it is blue."},
    ], at_call=0, text="make it blue")
    agent.run_turn(run, workspace, "build it")
    types = [e["type"] for e in drain(run)]
    assert types.index("interrupt_queued") < types.index("interrupt_delivered") < types.index("done")
    # The model saw the new message right after the tool result.
    assert [m["role"] for m in agent.llm.calls[1][1:-1]] == ["user", "assistant", "tool", "user"]
    assert agent.llm.calls[1][-2]["content"] == "make it blue"


def test_message_sent_while_answering_keeps_the_turn_going(tmp_path, workspace):
    db, sid, run, agent = make_interrupting(tmp_path, [
        {"role": "assistant", "content": "All done."},
        {"role": "assistant", "content": "Added the footer too."},
    ], at_call=0, text="add a footer")
    agent.run_turn(run, workspace, "build it")
    events = drain(run)
    assert events[-1] == {"type": "done", "reason": "complete"}
    assert len(agent.llm.calls) == 2


def test_urgent_message_skips_pending_tools(tmp_path, workspace):
    db, sid, run, agent = make_interrupting(tmp_path, [
        {"role": "assistant", "content": "", "tool_calls": [tool_call("write_file", path="a.html", content="x")]},
        {"role": "assistant", "content": "Stopped as asked."},
    ], at_call=0, text="wait, stop that", urgent=True)
    agent.run_turn(run, workspace, "build it")
    results = [e for e in drain(run) if e["type"] == "tool_result"]
    assert results[0]["ok"] is False and "Skipped" in results[0]["output"]
    assert not (workspace / "a.html").exists()


def test_late_message_is_returned(tmp_path):
    run = Run("abc", ask_before_bash=False)
    run.close()
    assert run.interrupt("too late", False) is None


def test_compaction_keeps_requests_small_and_stable():
    from memory.history import compact
    big = "x\n" * 400
    def call(cid, tool, **args):
        return {"id": cid, "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}
    msgs = [
        {"role": "user", "content": "build it"},
        {"role": "assistant", "content": "", "tool_calls": [call("a", "load_skill", name="frontend-ui-engineering")]},
        {"role": "tool", "tool_call_id": "a", "content": "SKILL " * 200},
        {"role": "assistant", "content": "", "tool_calls": [call("b", "write_file", path="index.html", content=big)]},
        {"role": "tool", "tool_call_id": "b", "content": "Created index.html"},
        {"role": "user", "content": "make it blue"},
        {"role": "assistant", "content": "", "tool_calls": [call("c", "read_file", path="index.html")]},
        {"role": "tool", "tool_call_id": "c", "content": big},
        {"role": "assistant", "content": "", "tool_calls": [call("d", "read_file", path="app.js")]},
        {"role": "tool", "tool_call_id": "d", "content": big},
        {"role": "assistant", "content": "", "tool_calls": [call("e", "read_file", path="styles.css")]},
        {"role": "tool", "tool_call_id": "e", "content": big},
    ]
    out = compact(msgs)
    # Written file contents are never sent back.
    assert "401 lines, omitted" in out[3]["tool_calls"][0]["function"]["arguments"]
    # A skill from an earlier turn becomes a note; the outputs of the last 2 rounds stay in full.
    assert out[2]["content"].startswith("[instructions of the frontend-ui-engineering skill")
    assert out[7]["content"].startswith("[contents of index.html were shown earlier")
    assert out[9]["content"] == big and out[11]["content"] == big
    # Deterministic: the same history always compacts to the same text (prompt cache keeps matching).
    assert compact(msgs) == out
    assert len(json.dumps(out)) < len(json.dumps(msgs)) * 0.6


def test_versions_saved_after_changes_and_restorable(tmp_path, workspace, monkeypatch):
    import config
    from core import versions
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    db = Database(tmp_path / "t.db")
    pid = db.create_project("App")["id"]
    cid = db.create_chat(pid)["id"]
    agent = Agent(db, FakeLLM([
        {"role": "assistant", "content": "", "tool_calls": [tool_call("write_file", path="index.html", content="<h1>v1</h1>")]},
        {"role": "assistant", "content": "Built."},
    ]), ToolRegistry(), SkillLibrary(ROOT / "skills"))
    run = Run(cid, ask_before_bash=False, project_id=pid)
    agent.run_turn(run, workspace, "Build a page")
    events = drain(run)
    assert {"type": "version_saved", "number": 1, "title": "Build a page"} in events
    assert [v["number"] for v in db.list_versions(pid)] == [1, 0]   # v0 = before the first change

    versions.restore(db, pid, workspace, 0)                          # undo the whole build
    assert not (workspace / "index.html").exists()
    assert [v["title"] for v in db.list_versions(pid)][:2] == ["Restored v0", "Before restoring v0"]
    versions.restore(db, pid, workspace, 2)                          # and undo the undo
    assert (workspace / "index.html").read_text() == "<h1>v1</h1>"
    assert db.usage_summary()["total"]["calls"] == 2
