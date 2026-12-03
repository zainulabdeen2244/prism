"""Browser tests: a real PRISM server (temp data folder, replayed answer instead of GLM)
driven by Playwright + Chrome. Run with:  PRISM_E2E=1 python -m pytest tests/e2e
Skipped unless PRISM_E2E=1 and Playwright with Chrome are installed. No tokens are spent."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]

if os.environ.get("PRISM_E2E") != "1":
    pytest.skip("browser tests: set PRISM_E2E=1", allow_module_level=True)
sync_api = pytest.importorskip("playwright.sync_api")

# The replayed answer: a short card with a title, text and two buttons (no network needed).
CARD = """```openui
root = Col([head, body, more])
head = Title("Hello! What should we build?", "md")
body = Text("Describe an app, or pick an idea below.", "sm", "muted")
more = Row([Button("A todo app", null, "outline", null, "sm"), Button("A landing page", null, "outline", null, "sm")], 2)
```"""


def _recording(path: Path) -> None:
    events, t = [{"t": 0, "ev": {"type": "llm_start", "step": 1}}], 0.0
    for i in range(0, len(CARD), 24):
        t += 0.03
        events.append({"t": t, "ev": {"type": "text_delta", "text": CARD[i:i + 24]}})
    events.append({"t": t + 0.05, "ev": {"type": "llm_done", "usage": {"prompt": 900, "cached": 600, "completion": 120, "from_cache": False}}})
    events.append({"t": t + 0.1, "ev": {"type": "done", "reason": "complete"}})
    path.write_text(json.dumps([{"events": events}]), encoding="utf-8")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("prism-data")
    replay = data / "replay.json"
    _recording(replay)
    port = _free_port()
    env = {**os.environ, "PRISM_DATA_DIR": str(data), "PRISM_PORT": str(port), "PRISM_REPLAY": str(replay)}
    proc = subprocess.Popen([sys.executable, "main.py", "--no-browser"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(60):
            try:
                httpx.get(url + "/api/projects", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.25)
        else:
            pytest.fail("PRISM did not start")
        yield url
    finally:
        proc.terminate()
        proc.wait(10)


@pytest.fixture(scope="session")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="chrome", headless=True)
        except Exception as e:  # Chrome not installed
            pytest.skip(f"Chrome not available: {e}")
        yield b
        b.close()


@pytest.fixture
def page(browser, server):
    pg = browser.new_page(viewport={"width": 1280, "height": 800})
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.goto(server)
    pg.wait_for_selector(".row-input textarea", timeout=20000)
    yield pg
    pg.close()
