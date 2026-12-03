"""GLM error handling, version pruning / partial restore, and the preview host guard."""

import json
import shutil
import threading
import time

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import config
from llm import glm
from llm import openai_compat as oc
from llm.providers import PROVIDERS
from llm.base import LLMCancelled, LLMError
from memory.db import Database


# ---- GLM errors ----------------------------------------------------------------------------

class FakeStream:
    def __init__(self, status, body="", headers=None):
        self.status_code, self.text, self.headers = status, body, headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.text

    def close(self):
        pass


def fake_stream(responses, calls):
    def stream(*args, **kwargs):
        calls.append(1)
        return responses.pop(0)
    return stream


def test_empty_balance_fails_at_once_with_plain_words(monkeypatch):
    calls = []
    body = json.dumps({"error": {"code": "1113", "message": "Insufficient balance or no resource package."}})
    monkeypatch.setattr(oc.httpx, "stream", fake_stream([FakeStream(429, body)] * 3, calls))
    with pytest.raises(LLMError) as e:
        glm.GLMProvider("key", "http://x", "m").chat([], [])
    assert len(calls) == 1  # no retries: waiting cannot add money
    assert "no balance" in str(e.value) and "{" not in str(e.value)


def test_busy_is_retried_then_explained(monkeypatch):
    calls = []
    monkeypatch.setattr(oc.time, "sleep", lambda s: None)
    body = json.dumps({"error": {"code": "1302", "message": "High concurrency"}})
    monkeypatch.setattr(oc.httpx, "stream", fake_stream([FakeStream(429, body, {"retry-after": "1"})] * 3, calls))
    with pytest.raises(LLMError) as e:
        glm.GLMProvider("key", "http://x", "m").chat([], [])
    assert len(calls) == glm.MAX_RETRIES + 1
    assert "busy" in str(e.value)


def test_stop_cuts_the_retry_wait_short(monkeypatch):
    calls = []
    body = json.dumps({"error": {"code": "1302", "message": "busy"}})
    monkeypatch.setattr(oc.httpx, "stream", fake_stream([FakeStream(503, body, {"retry-after": "20"})] * 3, calls))
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    t = time.monotonic()
    with pytest.raises(LLMCancelled):
        glm.GLMProvider("key", "http://x", "m").chat([], [], should_stop=stop.is_set)
    assert time.monotonic() - t < 3


def test_friendly_error_keeps_unknown_details():
    g = PROVIDERS["glm"]
    assert "boom" in oc.friendly_error(g, "m", 500, json.dumps({"error": {"code": "9", "message": "boom"}}))
    assert "API key" in oc.friendly_error(PROVIDERS["openai"], "m", 401, "")


# ---- versions --------------------------------------------------------------------------------

@pytest.fixture
def project(tmp_path, monkeypatch, workspace):
    from core import versions
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    db = Database(tmp_path / "t.db")
    pid = db.create_project("App")["id"]
    return versions, db, pid, workspace


def test_only_the_newest_versions_are_kept(project):
    versions, db, pid, ws = project
    for i in range(6):
        (ws / "index.html").write_text(f"v{i}")
        versions.snapshot(db, pid, ws, f"v{i}")
    versions.prune(db, pid, keep=3)
    assert [v["number"] for v in db.list_versions(pid)] == [5, 4, 3, 0]  # v0 always stays
    assert not (config.DATA_DIR / "versions" / pid / "2").exists()
    assert (config.DATA_DIR / "versions" / pid / "0").is_dir()


def test_restore_keeps_node_modules_and_reports_failures(project, monkeypatch):
    versions, db, pid, ws = project
    (ws / "index.html").write_text("old")
    versions.snapshot(db, pid, ws, "old")
    (ws / "index.html").write_text("new")
    (ws / "node_modules").mkdir()
    (ws / "node_modules" / "lib.js").write_text("x")

    versions.restore(db, pid, ws, 0)
    assert (ws / "index.html").read_text() == "old"
    assert (ws / "node_modules" / "lib.js").exists()

    real_copy = shutil.copy2

    def locked(src, dst, *a, **k):  # copying INTO the workspace fails, like a file open in Excel
        if "versions" not in str(dst):
            raise PermissionError(13, "in use", "index.html")
        return real_copy(src, dst, *a, **k)
    monkeypatch.setattr(versions.shutil, "copy2", locked)
    with pytest.raises(versions.RestoreError) as e:
        versions.restore(db, pid, ws, 0)
    assert "index.html" in str(e.value)


# ---- preview host guard ----------------------------------------------------------------------

@pytest.fixture
def guarded(monkeypatch):
    from server import preview_guard
    monkeypatch.setattr(config, "HOST", "127.0.0.1")
    app = FastAPI()
    app.middleware("http")(preview_guard.split_ui_and_preview)
    app.add_api_route("/projects", lambda: ["p"], methods=["GET"])
    app.add_api_route("/projects/{pid}", lambda pid: {"deleted": pid}, methods=["DELETE"])
    app.add_api_route("/preview/{pid}/", lambda pid: "app", methods=["GET"])
    return lambda host: TestClient(app, base_url=f"http://{host}:8000", follow_redirects=False)


def test_previewed_app_cannot_reach_prism_api(guarded):
    preview = guarded("localhost")
    assert preview.get("/preview/p1/").status_code == 200
    assert preview.delete("/projects/p1").status_code == 403
    assert preview.get("/projects", headers={"sec-fetch-dest": "empty"}).status_code == 403
    r = preview.get("/projects", headers={"sec-fetch-dest": "document"})  # typed in the address bar
    assert r.status_code == 307 and r.headers["location"].startswith("http://127.0.0.1:8000/")


def test_ui_name_serves_api_and_moves_previews(guarded):
    ui = guarded("127.0.0.1")
    assert ui.get("/projects").json() == ["p"]
    r = ui.get("/preview/p1/")
    assert r.status_code == 307 and r.headers["location"] == "http://localhost:8000/preview/p1/"
