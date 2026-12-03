"""Response cache: an identical request (same model, messages and tools) is answered from
SQLite instantly instead of waiting for the API again.

GLM also caches the start of every prompt on its side (reported as `cached_tokens`);
that is helped by keeping the prompt prefix stable, see core/prompts.py.
"""

import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .base import DeltaCallback, LLMProvider

SCHEMA = """
CREATE TABLE IF NOT EXISTS responses (
    key        TEXT PRIMARY KEY,
    reply      TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""
CACHEABLE_FINISH = {"stop", "tool_calls"}


class CachedLLM(LLMProvider):
    def __init__(self, inner: LLMProvider, path: Path, ttl_hours: float = 24):
        self.inner = inner
        self.model = inner.model
        self.path = path
        self.ttl = ttl_hours * 3600
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as c:
            c.executescript(SCHEMA)

    def key(self, messages: list[dict], tools: list[dict]) -> str:
        blob = json.dumps({"model": self.model, "messages": messages, "tools": tools},
                          sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def get(self, key: str) -> dict | None:
        with closing(sqlite3.connect(self.path)) as c:
            row = c.execute("SELECT reply, created_at FROM responses WHERE key = ?", (key,)).fetchone()
        if not row or time.time() - row[1] > self.ttl:
            return None
        return json.loads(row[0])

    def put(self, key: str, reply: dict) -> None:
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute("INSERT OR REPLACE INTO responses VALUES (?, ?, ?)", (key, json.dumps(reply), time.time()))
            c.execute("DELETE FROM responses WHERE created_at < ?", (time.time() - self.ttl,))

    def clear(self) -> int:
        """Forgets every saved answer. Returns how many were removed."""
        with closing(sqlite3.connect(self.path)) as c, c:
            return c.execute("DELETE FROM responses").rowcount

    def chat(self, messages, tools, on_delta: DeltaCallback | None = None, should_stop=None,
             reasoning_effort: str | None = None, model: str | None = None) -> dict:
        key = self.key(messages, tools + [{"reasoning_effort": reasoning_effort or "", "model": model or self.model}])
        hit = self.get(key)
        if hit is not None:
            return _replay(hit, on_delta)
        reply = self.inner.chat(messages, tools, on_delta=on_delta, should_stop=should_stop,
                                reasoning_effort=reasoning_effort, model=model)
        if reply.get("finish_reason") in CACHEABLE_FINISH and (reply.get("content") or reply.get("tool_calls")):
            self.put(key, {k: reply.get(k) for k in ("role", "content", "tool_calls", "usage", "finish_reason")})
        return reply


def _replay(reply: dict, on_delta: DeltaCallback | None) -> dict:
    """Reports a cached reply through on_delta exactly like a streamed one."""
    if on_delta:
        if reply.get("content"):
            on_delta("text", {"text": reply["content"]})
        for call in reply.get("tool_calls") or []:
            on_delta("tool_start", {"id": call["id"], "name": call["function"]["name"]})
            on_delta("tool_args", {"id": call["id"], "delta": call["function"]["arguments"]})
    usage = dict(reply.get("usage") or {})
    usage["from_cache"] = True
    return {**reply, "usage": usage}
