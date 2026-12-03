"""PRISM configuration, read from environment variables or a .env file next to this one."""

import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so we don't need python-dotenv."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if value[:1] in "\"'" and value[:1] and value.count(value[0]) >= 2:
            value = value[1:value.index(value[0], 1)]  # "quoted" (may contain #)
        else:
            value = value.split(" #", 1)[0].split("\t#", 1)[0].strip()  # drop a trailing comment
            if value.startswith("#"):
                value = ""
        os.environ.setdefault(key.strip(), value)


def _flag(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _find_bash() -> str:
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    if os.name == "nt" and git_bash.exists():
        return str(git_bash)
    return shutil.which("bash") or ""


_load_dotenv(ROOT / ".env")

# --- AI providers -------------------------------------------------------------
# GLM, OpenAI, Gemini, DeepSeek and OpenRouter (see llm/providers.py). Each person puts their
# OWN keys in prism/.env (never committed). Only providers with a key appear in Settings.
from llm import providers as _providers  # noqa: E402  (needs the .env loaded above)

GLM_API_KEY = os.environ.get("GLM_API_KEY", "")
LLM_TIMEOUT = float(os.environ.get("PRISM_LLM_TIMEOUT", "180"))  # longest silence while streaming
# How much the model "thinks" before answering: low | high (empty = provider default).
REASONING_EFFORT = os.environ.get("PRISM_REASONING_EFFORT", "low").strip()
PROVIDERS_READY = [p.id for p in _providers.available()]
# The Settings menu: every model of every provider that has a key ("provider:model").
MODELS = [m for p in _providers.available() for m in _providers.models_for(p)]
# The default model: PRISM_MODEL if its provider has a key, else the first model on the menu.
_wanted = _providers.full_id(os.environ.get("PRISM_MODEL", "").strip() or "glm-4.5-flash")
LLM_MODEL = _wanted if (_providers.split(_wanted)[0] in PROVIDERS_READY or not MODELS) else MODELS[0]
if LLM_MODEL not in MODELS and _providers.split(LLM_MODEL)[0] in PROVIDERS_READY:
    MODELS.insert(0, LLM_MODEL)

# Dev only: stream a recorded turn instead of calling the model (UI testing without tokens).
REPLAY_FILE = os.environ.get("PRISM_REPLAY", "").strip()

# --- Cache ------------------------------------------------------------------
# Identical requests (same model, messages and tools) are answered from disk.
RESPONSE_CACHE = _flag("PRISM_RESPONSE_CACHE", True)
CACHE_TTL_HOURS = float(os.environ.get("PRISM_CACHE_TTL_HOURS", "24"))

# --- Agent ----------------------------------------------------------------
MAX_STEPS = int(os.environ.get("PRISM_MAX_STEPS", "25"))  # LLM round-trips per user message
HISTORY_LIMIT = int(os.environ.get("PRISM_HISTORY_LIMIT", "60"))  # messages sent as context

# --- Tools ----------------------------------------------------------------
BASH_PATH = os.environ.get("PRISM_BASH_PATH", _find_bash())
BASH_TIMEOUT = int(os.environ.get("PRISM_BASH_TIMEOUT", "30"))
ASK_BEFORE_BASH = _flag("PRISM_ASK_BEFORE_BASH", True)
TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY", "")
# Photos for built apps: with a free Pexels key (pexels.com/api) searches are fast and very relevant;
# without one PRISM uses Openverse and Wikimedia (free, but slower and less reliable).
PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY", "")

# --- Paths ----------------------------------------------------------------
DATA_DIR = Path(os.environ.get("PRISM_DATA_DIR", ROOT / "data")).resolve()
WORKSPACES_DIR = DATA_DIR / "workspaces"
DB_PATH = DATA_DIR / "prism.db"
CACHE_PATH = DATA_DIR / "cache.db"
SKILLS_DIR = ROOT / "skills"
WEB_DIR = ROOT / "web"

# --- Server ---------------------------------------------------------------
HOST = os.environ.get("PRISM_HOST", "127.0.0.1")
PORT = int(os.environ.get("PRISM_PORT", "8000"))
