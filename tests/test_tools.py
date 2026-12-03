import json

import pytest

import config
from tools.registry import ToolRegistry

registry = ToolRegistry()


def run(ctx, tool_name, **args):
    return registry.execute(tool_name, json.dumps(args), ctx)


def test_discovers_all_tools():
    expected = {"read_file", "write_file", "edit_file", "manage_files",
                "search_files", "bash", "web_search", "web_fetch", "load_skill"}
    assert expected <= set(registry.tools)
    for schema in registry.schemas():
        assert schema["type"] == "function" and schema["function"]["name"]


def test_write_read_edit_delete(ctx, workspace):
    r = run(ctx, "write_file", path="css/app.css", content="body { color: red; }")
    assert r.ok and r.changed == ["css/app.css"]
    assert run(ctx, "read_file", path="css/app.css").output == "body { color: red; }"

    r = run(ctx, "edit_file", path="css/app.css", old_text="red", new_text="blue")
    assert r.ok
    assert (workspace / "css/app.css").read_text() == "body { color: blue; }"

    assert "css/app.css:1:" in run(ctx, "search_files", query="BLUE").output

    assert run(ctx, "manage_files", action="delete", path="css/app.css").ok
    assert not (workspace / "css/app.css").exists()


def test_edit_requires_unique_match(ctx):
    run(ctx, "write_file", path="a.txt", content="x x")
    r = run(ctx, "edit_file", path="a.txt", old_text="x", new_text="y")
    assert not r.ok and "2 times" in r.output
    assert not run(ctx, "edit_file", path="a.txt", old_text="zzz", new_text="y").ok


def test_tools_respect_sandbox(ctx):
    r = run(ctx, "write_file", path="../evil.txt", content="x")
    assert not r.ok and "escapes" in r.output


def test_bad_arguments_do_not_crash(ctx):
    assert not registry.execute("read_file", "{not json", ctx).ok
    assert not registry.execute("read_file", json.dumps({"nope": 1}), ctx).ok
    assert not registry.execute("no_such_tool", "{}", ctx).ok


def test_load_skill(ctx):
    r = run(ctx, "load_skill", name="frontend-ui-engineering")
    assert r.ok and "Frontend" in r.output
    assert not run(ctx, "load_skill", name="does-not-exist").ok


def test_web_fetch_blocks_local(ctx):
    r = run(ctx, "web_fetch", url="http://127.0.0.1:8000/api/config")
    assert not r.ok and "blocked" in r.output


@pytest.mark.skipif(not config.BASH_PATH, reason="bash not installed")
def test_bash_runs_in_workspace(ctx, workspace):
    (workspace / "hello.txt").write_text("hi")
    r = run(ctx, "bash", command="ls")
    assert r.ok and "hello.txt" in r.output


@pytest.mark.skipif(not config.BASH_PATH, reason="bash not installed")
def test_bash_denied(ctx):
    ctx.approve = lambda tool, summary: False
    r = run(ctx, "bash", command="echo hi")
    assert not r.ok and "denied" in r.output


def test_generative_ui_skill_loads_in_full():
    from core.skills import SkillLibrary
    body = SkillLibrary(config.SKILLS_DIR).load("generative-ui")
    assert "```openui" in body and "Component Signatures" in body
    assert "[...skill truncated...]" not in body
