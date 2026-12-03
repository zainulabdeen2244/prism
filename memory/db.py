"""SQLite storage.

A project = one app being built (its own workspace folder). A project has chats; a chat
has messages. All chats of a project share its files.
"""

import json
import re
import secrets
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

ID_RE = re.compile(r"^[a-f0-9]{12}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chats (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id      TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    role         TEXT NOT NULL,          -- user | assistant | tool
    content      TEXT NOT NULL DEFAULT '',
    tool_calls   TEXT,                   -- JSON list (assistant messages)
    tool_call_id TEXT,                   -- tool messages
    is_error     INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chats_project ON chats(project_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id);
CREATE TABLE IF NOT EXISTS versions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    number      INTEGER NOT NULL,
    title       TEXT NOT NULL,
    chat_id     TEXT,
    message_id  INTEGER,             -- the user message whose reply made this version
    files       INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_versions_project ON versions(project_id, number);
CREATE TABLE IF NOT EXISTS usage (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  TEXT NOT NULL,
    chat_id     TEXT NOT NULL,
    model       TEXT NOT NULL DEFAULT '',
    prompt      INTEGER NOT NULL DEFAULT 0,
    cached      INTEGER NOT NULL DEFAULT 0,
    completion  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usage_project ON usage(project_id);
"""
NEW_CHAT_TITLE = "New chat"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_valid_id(value: str) -> bool:
    return bool(ID_RE.match(value or ""))


def title_from(text: str, limit: int = 48) -> str:
    """A chat title from its first message: the first line, shortened at a word."""
    line = " ".join((text or "").split("\n", 1)[0].split())
    if len(line) <= limit:
        return line or NEW_CHAT_TITLE
    cut = line[: limit - 1].rsplit(" ", 1)[0]
    return (cut if len(cut) > limit * 0.6 else line[: limit - 1]) + "…"


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'").fetchone():
                self._migrate_from_sessions(c)
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _migrate_from_sessions(self, c: sqlite3.Connection) -> None:
        """Old layout (one chat per 'session') -> projects with one chat each.

        A backup of the database is written first. Project ids are the old session ids,
        so every workspace folder (data/workspaces/<id>) stays where it is.
        """
        c.commit()
        backup = self.path.with_name(f"{self.path.stem}.backup-{datetime.now():%Y%m%d-%H%M%S}.db")
        with closing(sqlite3.connect(backup)) as dst:
            c.backup(dst)
        tables = [s.strip() for s in SCHEMA.split(";") if s.strip().startswith("CREATE TABLE")]
        new_messages = next(t for t in tables if "messages" in t).replace(
            "CREATE TABLE IF NOT EXISTS messages", "CREATE TABLE messages_new")
        c.isolation_level = None  # explicit transaction: all of it or nothing
        c.execute("PRAGMA foreign_keys=OFF")
        c.execute("BEGIN")
        try:
            # Leftovers of an earlier attempt that stopped half way (old layout = these are empty).
            for t in ("messages_new", "chats", "projects"):
                c.execute(f"DROP TABLE IF EXISTS {t}")
            for t in tables:
                if "messages" not in t:
                    c.execute(t)
            c.execute(new_messages)
            for s in c.execute("SELECT * FROM sessions").fetchall():
                first = c.execute("SELECT content FROM messages WHERE session_id = ? AND role = 'user' ORDER BY id LIMIT 1",
                                  (s["id"],)).fetchone()
                chat_id = secrets.token_hex(6)
                c.execute("INSERT INTO projects VALUES (?, ?, ?, ?)", (s["id"], s["name"], s["created_at"], s["updated_at"]))
                c.execute("INSERT INTO chats VALUES (?, ?, ?, ?, ?)",
                          (chat_id, s["id"], title_from(first[0]) if first else NEW_CHAT_TITLE, s["created_at"], s["updated_at"]))
                c.execute(
                    "INSERT INTO messages_new (id, chat_id, role, content, tool_calls, tool_call_id, is_error, created_at)"
                    " SELECT id, ?, role, content, tool_calls, tool_call_id, is_error, created_at FROM messages WHERE session_id = ?",
                    (chat_id, s["id"]),
                )
            c.execute("DROP TABLE messages")
            c.execute("ALTER TABLE messages_new RENAME TO messages")
            c.execute("DROP TABLE sessions")
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise
        finally:
            c.execute("PRAGMA foreign_keys=ON")
            c.isolation_level = ""

    # ---- projects -------------------------------------------------------

    def create_project(self, name: str) -> dict:
        pid, now = secrets.token_hex(6), _now()
        with self._conn() as c:
            c.execute("INSERT INTO projects VALUES (?, ?, ?, ?)", (pid, name, now, now))
        return {"id": pid, "name": name, "created_at": now, "updated_at": now}

    def list_projects(self) -> list[dict]:
        """Projects (most recent first), each with its chats (most recent first)."""
        with self._conn() as c:
            projects = [dict(r) for r in c.execute("SELECT * FROM projects ORDER BY updated_at DESC, rowid DESC")]
            chats = [dict(r) for r in c.execute("SELECT * FROM chats ORDER BY updated_at DESC, rowid DESC")]
        by_project: dict[str, list] = {}
        for chat in chats:
            by_project.setdefault(chat["project_id"], []).append(chat)
        for p in projects:
            p["chats"] = by_project.get(p["id"], [])
        return projects

    def get_project(self, project_id: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        return dict(row) if row else None

    def rename_project(self, project_id: str, name: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE projects SET name = ?, updated_at = ? WHERE id = ?", (name, _now(), project_id))

    def delete_project(self, project_id: str) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM projects WHERE id = ?", (project_id,))

    # ---- chats ----------------------------------------------------------

    def create_chat(self, project_id: str, title: str = NEW_CHAT_TITLE) -> dict:
        cid, now = secrets.token_hex(6), _now()
        with self._conn() as c:
            c.execute("INSERT INTO chats VALUES (?, ?, ?, ?, ?)", (cid, project_id, title, now, now))
            c.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
        return {"id": cid, "project_id": project_id, "title": title, "created_at": now, "updated_at": now}

    def get_chat(self, chat_id: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
        return dict(row) if row else None

    def rename_chat(self, chat_id: str, title: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE chats SET title = ? WHERE id = ?", (title, chat_id))

    def delete_chat(self, chat_id: str) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM chats WHERE id = ?", (chat_id,))

    # ---- messages -------------------------------------------------------

    def add_message(
        self,
        chat_id: str,
        role: str,
        content: str = "",
        tool_calls: list | None = None,
        tool_call_id: str | None = None,
        is_error: bool = False,
    ) -> int:
        now = _now()
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO messages (chat_id, role, content, tool_calls, tool_call_id, is_error, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (chat_id, role, content or "", json.dumps(tool_calls) if tool_calls else None,
                 tool_call_id, int(is_error), now),
            )
            # The first message of a new chat names it.
            if role == "user":
                c.execute("UPDATE chats SET title = ? WHERE id = ? AND title = ?",
                          (title_from(content), chat_id, NEW_CHAT_TITLE))
            c.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            c.execute("UPDATE projects SET updated_at = ? WHERE id = (SELECT project_id FROM chats WHERE id = ?)",
                      (now, chat_id))
            return cur.lastrowid

    # ---- versions -------------------------------------------------------

    def next_version_number(self, project_id: str) -> int:
        with self._conn() as c:
            row = c.execute("SELECT MAX(number) FROM versions WHERE project_id = ?", (project_id,)).fetchone()
        return 0 if row[0] is None else row[0] + 1

    def add_version(self, project_id: str, number: int, title: str, chat_id: str | None,
                    message_id: int | None, files: int) -> dict:
        now = _now()
        with self._conn() as c:
            c.execute("INSERT INTO versions (project_id, number, title, chat_id, message_id, files, created_at)"
                      " VALUES (?, ?, ?, ?, ?, ?, ?)", (project_id, number, title, chat_id, message_id, files, now))
        return {"number": number, "title": title, "chat_id": chat_id, "message_id": message_id,
                "files": files, "created_at": now}

    def list_versions(self, project_id: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT number, title, chat_id, message_id, files, created_at FROM versions"
                             " WHERE project_id = ? ORDER BY number DESC", (project_id,)).fetchall()
        return [dict(r) for r in rows]

    def delete_versions(self, project_id: str, numbers: list[int]) -> None:
        if not numbers:
            return
        with self._conn() as c:
            c.executemany("DELETE FROM versions WHERE project_id = ? AND number = ?",
                          [(project_id, n) for n in numbers])

    # ---- usage ----------------------------------------------------------

    def record_usage(self, project_id: str, chat_id: str, model: str, prompt: int, cached: int, completion: int) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO usage (project_id, chat_id, model, prompt, cached, completion, created_at)"
                      " VALUES (?, ?, ?, ?, ?, ?, ?)", (project_id, chat_id, model, prompt, cached, completion, _now()))

    def usage_summary(self) -> dict:
        """Totals overall and per project (largest first)."""
        q = ("SELECT COALESCE(SUM(prompt),0) AS prompt, COALESCE(SUM(cached),0) AS cached,"
             " COALESCE(SUM(completion),0) AS completion, COUNT(*) AS calls FROM usage")
        with self._conn() as c:
            total = dict(c.execute(q).fetchone())
            rows = c.execute(
                "SELECT u.project_id, COALESCE(p.name, '(deleted)') AS name, SUM(u.prompt) AS prompt,"
                " SUM(u.cached) AS cached, SUM(u.completion) AS completion, COUNT(*) AS calls"
                " FROM usage u LEFT JOIN projects p ON p.id = u.project_id"
                " GROUP BY u.project_id ORDER BY SUM(u.prompt) + SUM(u.completion) DESC").fetchall()
        return {"total": total, "projects": [dict(r) for r in rows]}

    def count_messages(self, chat_id: str) -> int:
        with self._conn() as c:
            return c.execute("SELECT COUNT(*) FROM messages WHERE chat_id = ?", (chat_id,)).fetchone()[0]

    def get_messages(self, chat_id: str, limit: int | None = None, offset: int = 0) -> list[dict]:
        with self._conn() as c:
            if offset:
                rows = c.execute("SELECT * FROM messages WHERE chat_id = ? ORDER BY id LIMIT -1 OFFSET ?",
                                 (chat_id, offset)).fetchall()
            elif limit:
                rows = c.execute(
                    "SELECT * FROM (SELECT * FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?) ORDER BY id",
                    (chat_id, limit),
                ).fetchall()
            else:
                rows = c.execute("SELECT * FROM messages WHERE chat_id = ? ORDER BY id", (chat_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["tool_calls"] = json.loads(d["tool_calls"]) if d["tool_calls"] else None
            d["is_error"] = bool(d["is_error"])
            out.append(d)
        return out
