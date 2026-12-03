"""Shared singletons used by the route modules."""

import threading
from pathlib import Path

from fastapi import HTTPException

import config
from core.agent import Agent, Run
from core.skills import SkillLibrary
from llm.cache import CachedLLM
from llm.router import ProviderRouter
from memory.db import Database, is_valid_id
from tools.registry import ToolRegistry

db = Database(config.DB_PATH)
skills = SkillLibrary(config.SKILLS_DIR)
tools = ToolRegistry()
llm = ProviderRouter(config.LLM_MODEL, config.LLM_TIMEOUT, config.REASONING_EFFORT)
if config.RESPONSE_CACHE:
    llm = CachedLLM(llm, config.CACHE_PATH, config.CACHE_TTL_HOURS)
agent = Agent(db, llm, tools, skills)

# One running reply per PROJECT: all its chats share the same files.
runs: dict[str, Run] = {}  # project_id -> latest run
runs_lock = threading.Lock()


def require_project(project_id: str) -> dict:
    project = db.get_project(project_id) if is_valid_id(project_id) else None
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def require_chat(chat_id: str) -> dict:
    chat = db.get_chat(chat_id) if is_valid_id(chat_id) else None
    if chat is None:
        raise HTTPException(404, "Chat not found")
    return chat


def active_run(project_id: str) -> Run | None:
    run = runs.get(project_id)
    return run if run and not run.finished.is_set() else None


def workspace_for(project_id: str) -> Path:
    """The project's workspace folder (created on demand). project_id must be validated first."""
    path = config.WORKSPACES_DIR / project_id
    path.mkdir(parents=True, exist_ok=True)
    return path
