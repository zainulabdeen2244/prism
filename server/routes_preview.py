"""Serves a project's workspace so the Preview iframe can load the generated app."""

import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

import config

from core.sandbox import SandboxError, resolve_safe_path

from . import state

router = APIRouter()

NO_CACHE = {"Cache-Control": "no-store"}
# Self-check + click-to-edit helper, added to HTML pages in the PREVIEW only (files on disk stay untouched).
PROBE = '<script src="/__prism/probe.js"></script>'


def _with_probe(html: str) -> str:
    m = re.search(r"<head[^>]*>", html, re.I)
    if m:
        return html[:m.end()] + PROBE + html[m.end():]
    return PROBE + html


@router.get("/__prism/probe.js")
def probe():
    return FileResponse(config.WEB_DIR / "preview-probe.js", media_type="application/javascript", headers=NO_CACHE)

EMPTY_PAGE = """<!doctype html><html><head><meta charset="utf-8">
<style>body{margin:0;height:100vh;display:grid;place-items:center;font:15px system-ui,sans-serif;
color:#6b7280;background:#fafafa}@media(prefers-color-scheme:dark){body{background:#111;color:#9ca3af}}
div{text-align:center}b{display:block;font-size:40px;margin-bottom:8px}</style></head>
<body><div><b>&#9670;</b>Nothing to preview yet.<br>Describe your app in the chat to get started.</div></body></html>"""


@router.get("/preview/{project_id}")
def preview_root(project_id: str):
    return RedirectResponse(f"/preview/{project_id}/")


@router.get("/preview/{project_id}/{path:path}")
def preview(project_id: str, path: str = ""):
    state.require_project(project_id)
    root = state.workspace_for(project_id)
    path = path or "index.html"
    try:
        target = resolve_safe_path(root, path)
    except SandboxError as e:
        raise HTTPException(400, str(e)) from e
    if target.is_dir():
        target = target / "index.html"
    if not target.is_file():
        if path == "index.html":
            return HTMLResponse(EMPTY_PAGE, headers=NO_CACHE)
        raise HTTPException(404, "Not found")
    if target.suffix.lower() in (".html", ".htm"):
        try:
            return HTMLResponse(_with_probe(target.read_text(encoding="utf-8")), headers=NO_CACHE)
        except UnicodeDecodeError:
            pass
    return FileResponse(target, headers=NO_CACHE)
