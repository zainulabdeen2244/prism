"""Keeps the generated app away from PRISM's own controls.

The preview runs on the other loopback name (UI on 127.0.0.1, preview on localhost, see
web/js/workspace.js), so its scripts cannot touch PRISM's page. But both names reach this same
server, so the preview name must not answer PRISM's API either: otherwise an app PRISM built
(perhaps from text on a fetched web page) could delete projects or send the agent messages.
"""

from fastapi import Request
from fastapi.responses import PlainTextResponse, RedirectResponse

import config

UI_HOST, PREVIEW_HOST = "127.0.0.1", "localhost"
PREVIEW_PATHS = ("/preview/", "/__prism/")


def _is_preview_path(path: str) -> bool:
    # /favicon.ico: browsers ask for it on their own; a 403 would show as an error in every app.
    return path in ("/preview", "/favicon.ico") or path.startswith(PREVIEW_PATHS)


async def split_ui_and_preview(request: Request, call_next):
    if config.HOST not in (UI_HOST, PREVIEW_HOST):  # served on another address: no split possible
        return await call_next(request)
    host, path = request.url.hostname, request.url.path
    port = f":{request.url.port}" if request.url.port else ""
    query = f"?{request.url.query}" if request.url.query else ""
    if host == PREVIEW_HOST and not _is_preview_path(path):
        # Only a person typing localhost:8000 in the address bar gets PRISM (on its own name);
        # anything a previewed app sends (fetch, form posts) is refused.
        if request.method == "GET" and request.headers.get("sec-fetch-dest", "document") == "document":
            return RedirectResponse(f"http://{UI_HOST}{port}{path}{query}", status_code=307)
        return PlainTextResponse("Not available to previewed apps.", status_code=403)
    if host == UI_HOST and path != "/favicon.ico" and _is_preview_path(path) and request.method == "GET":
        # A preview opened on the UI name would share PRISM's origin: move it to the preview name.
        return RedirectResponse(f"http://{PREVIEW_HOST}{port}{path}{query}", status_code=307)
    return await call_next(request)
