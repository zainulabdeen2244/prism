"""Creates the FastAPI app: API routes, preview, and the web UI."""

import logging
import mimetypes

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

import config
from llm.providers import PROVIDERS

from . import preview_guard, routes_chat, routes_files, routes_media, routes_preview, routes_projects, state

# Windows can map .js to text/plain via the registry, which breaks ES modules.
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="PRISM", version="0.1.0")


app.middleware("http")(preview_guard.split_ui_and_preview)


@app.get("/api/config")
def get_config():
    return {
        "model": config.LLM_MODEL,
        "has_api_key": bool(config.PROVIDERS_READY),
        "providers": [{"id": p.id, "name": p.name, "key_env": p.key_env, "ready": p.id in config.PROVIDERS_READY}
                      for p in PROVIDERS.values()],
        "response_cache": config.RESPONSE_CACHE,
        "reasoning_effort": config.REASONING_EFFORT,
        "models": config.MODELS,
        "ask_before_bash": config.ASK_BEFORE_BASH,
        "bash_available": bool(config.BASH_PATH),
        "web_search": "tavily" if config.TAVILY_API_KEY else "duckduckgo",
        "photos": "pexels" if config.PEXELS_API_KEY else "openverse",
        "tools": list(state.tools.tools),
        "skills": list(state.skills.skills),
    }


@app.delete("/api/cache")
def clear_cache():
    """Settings > Clear cached answers."""
    clear = getattr(state.llm, "clear", None)
    return {"removed": clear() if clear else 0}


app.include_router(routes_projects.router)
app.include_router(routes_media.router)
app.include_router(routes_files.router)
app.include_router(routes_chat.router)
app.include_router(routes_preview.router)


class WebFiles(StaticFiles):
    """PRISM's own UI files. "no-cache" makes the browser check for a newer copy on every load
    (a quick 304 when unchanged), so an updated PRISM never runs old scripts."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response


app.mount("/", WebFiles(directory=config.WEB_DIR, html=True), name="web")
