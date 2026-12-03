"""Folders, moves and changes made by shell commands (they must reach the Files panel)."""

import json

import pytest

import config
from core.prompts import build_files_note
from core.workspace import changes_line, diff, list_files, list_folders, state
from tools.registry import ToolRegistry

registry = ToolRegistry()


def run(ctx, tool_name, **args):
    return registry.execute(tool_name, json.dumps(args), ctx)


def test_manage_files_mkdir_move_copy_delete(ctx, workspace):
    assert run(ctx, "manage_files", action="mkdir", path="css").changed == ["css"]
    assert "css" in list_folders(workspace)

    (workspace / "styles.css").write_text("a")
    r = run(ctx, "manage_files", action="move", path="styles.css", to="css/styles.css")
    assert r.ok and set(r.changed) == {"styles.css", "css/styles.css"}
    assert (workspace / "css/styles.css").read_text() == "a"

    r = run(ctx, "manage_files", action="copy", path="css", to="css-old")
    assert r.ok and "css-old/styles.css" in r.changed

    r = run(ctx, "manage_files", action="delete", path="css-old")
    assert r.ok and "css-old/styles.css" in r.changed
    assert not (workspace / "css-old").exists()


def test_manage_files_refuses_bad_targets(ctx, workspace):
    (workspace / "a.txt").write_text("a")
    (workspace / "b.txt").write_text("b")
    run(ctx, "manage_files", action="mkdir", path="box")
    assert "already exists" in run(ctx, "manage_files", action="move", path="a.txt", to="b.txt").output
    assert "inside itself" in run(ctx, "manage_files", action="move", path="box", to="box/inner").output
    assert not run(ctx, "manage_files", action="delete", path=".").ok
    assert not run(ctx, "manage_files", action="delete", path="../x").ok
    assert not run(ctx, "manage_files", action="move", path="a.txt").ok  # no target


def test_case_only_rename(ctx, workspace):
    (workspace / "App.js").write_text("x")
    r = run(ctx, "manage_files", action="move", path="App.js", to="app.js")
    assert r.ok
    assert [f["path"] for f in list_files(workspace)] == ["app.js"]


def test_state_diff_and_summary(workspace):
    (workspace / "keep.txt").write_text("1")
    (workspace / "old.txt").write_text("1")
    before = state(workspace)
    (workspace / "keep.txt").write_text("22")
    (workspace / "old.txt").unlink()
    (workspace / "new").mkdir()
    (workspace / "new/x.js").write_text("x")
    created, modified, deleted = diff(before, state(workspace))
    assert created == ["new", "new/x.js"] and modified == ["keep.txt"] and deleted == ["old.txt"]
    assert changes_line(created, modified, deleted) == "Changed: +new, +new/x.js, ~keep.txt, -old.txt"
    assert changes_line([f"f{i}" for i in range(8)], [], []).endswith("(+3 more)")


@pytest.mark.skipif(not config.BASH_PATH, reason="bash not installed")
def test_bash_reports_what_it_changed(ctx, workspace):
    ctx.approve = lambda tool, summary: True
    r = run(ctx, "bash", command="mkdir -p site/js && echo hi > site/js/a.js")
    assert r.ok
    assert set(r.changed) == {"site", "site/js", "site/js/a.js"}
    assert "Changed: +site" in r.output
    r = run(ctx, "bash", command="echo nothing")
    assert r.changed == [] and "Changed" not in r.output


def test_files_note_is_compact():
    files = [{"path": p, "size": 999} for p in
             ["index.html", "app.js", "css/a.css", "css/b.css"] + [f"assets/i{n}.jpg" for n in range(30)]]
    note = build_files_note(files, ["assets", "css", "empty"])["content"]
    assert note == "Project files:\nindex.html, app.js\nassets/ (30 files)\ncss/: a.css, b.css\nempty/ (empty)"
    assert "bytes" not in note
    assert build_files_note([])["content"].endswith("(empty: this is a new app)")


def test_read_file_line_range_and_long_files(ctx, workspace):
    (workspace / "big.js").write_text("\n".join(f"line {i}" for i in range(1, 501)))
    out = run(ctx, "read_file", path="big.js", start=100, end=102).output
    assert out == "[big.js lines 100-102 of 500]\nline 100\nline 101\nline 102"
    whole = run(ctx, "read_file", path="big.js").output
    assert "line 400" in whole and "line 401" not in whole and "100 more lines" in whole
    assert "only 500 lines" in run(ctx, "read_file", path="big.js", start=900).output


def test_search_files_regex_and_scope(ctx, workspace):
    (workspace / "css").mkdir()
    (workspace / "css/a.css").write_text(".card { color: red }\n@media (max-width: 600px) {}")
    (workspace / "app.js").write_text("const card = 1;")
    out = run(ctx, "search_files", query=r"^\.|^@media", regex=True).output
    assert "css/a.css:1:" in out and "css/a.css:2:" in out and "app.js" not in out
    assert "app.js" not in run(ctx, "search_files", query="card", path="css").output
    assert "Bad regex" in run(ctx, "search_files", query="(", regex=True).output


def test_edit_tolerates_whitespace_differences(ctx, workspace):
    (workspace / "s.css").write_text(".a {\n    color: red;\n}\n")
    r = run(ctx, "edit_file", path="s.css", old_text=".a {\n  color: red;\n}", new_text=".a { color: blue; }")
    assert r.ok and (workspace / "s.css").read_text() == ".a { color: blue; }\n"
    assert not run(ctx, "edit_file", path="s.css", old_text="color: green", new_text="x").ok


def test_html_links_to_missing_files_are_noted(ctx, workspace):
    out = run(ctx, "write_file", path="index.html",
              content='<link href="styles.css"><script src="app.js"></script><a href="https://x.com">x</a><img src="data:image/png;base64,">').output
    assert "links styles.css, app.js, which does not exist yet" in out
    (workspace / "styles.css").write_text("")
    (workspace / "app.js").write_text("")
    out = run(ctx, "edit_file", path="index.html", old_text="x</a>", new_text="y</a>").output
    assert "does not exist" not in out
