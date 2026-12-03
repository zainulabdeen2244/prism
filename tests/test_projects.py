"""Projects/chats storage, the migration from the old one-chat 'sessions' layout, and attachments."""

import sqlite3

import pytest

from core import attachments
from memory.db import Database, title_from
from memory.history import ui_turns

OLD_SCHEMA = """
CREATE TABLE sessions (id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, role TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '', tool_calls TEXT, tool_call_id TEXT, is_error INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL);
"""


def test_migration(tmp_path):
    """Old sessions become projects with one chat each (same ids, history kept)."""
    path = tmp_path / "p.db"
    with sqlite3.connect(path) as c:
        c.executescript(OLD_SCHEMA)
        c.execute("INSERT INTO sessions VALUES ('aaaaaaaaaaaa', 'Coffee shop', '2026-01-01', '2026-01-02')")
        c.execute("INSERT INTO messages (session_id, role, content, created_at) VALUES ('aaaaaaaaaaaa', 'user', 'Build a coffee site', 't')")
        c.execute("INSERT INTO messages (session_id, role, content, created_at) VALUES ('aaaaaaaaaaaa', 'assistant', 'Done.', 't')")
        # A half-finished earlier attempt left an empty table behind.
        c.execute("CREATE TABLE projects (id TEXT)")

    db = Database(path)
    [project] = db.list_projects()
    assert project["id"] == "aaaaaaaaaaaa" and project["name"] == "Coffee shop"  # same id = same workspace folder
    [chat] = project["chats"]
    assert chat["title"] == "Build a coffee site"
    assert [t["prompt"] for t in ui_turns(db, chat["id"])] == ["Build a coffee site"]
    assert list(tmp_path.glob("p.backup-*.db")), "a backup is written before migrating"
    Database(path)  # opening again changes nothing
    assert len(db.list_projects()[0]["chats"]) == 1


def test_first_message_names_the_chat_and_delete_cascades(tmp_path):
    db = Database(tmp_path / "t.db")
    pid = db.create_project("App")["id"]
    cid = db.create_chat(pid)["id"]
    db.add_message(cid, "user", "Make the header sticky and add a logo please, thanks a lot")
    db.add_message(cid, "user", "second message does not rename")
    assert db.get_chat(cid)["title"] == title_from("Make the header sticky and add a logo please, thanks a lot")
    db.delete_project(pid)
    assert db.get_chat(cid) is None and db.count_messages(cid) == 0


def test_attachments_saved_in_assets_and_described(tmp_path):
    a = attachments.save(tmp_path, "My Logo.PNG", b"\x89PNG....")
    b = attachments.save(tmp_path, "My Logo.PNG", b"\x89PNG....")
    t = attachments.save(tmp_path, "notes.txt", b"opening hours 8-6")
    assert (a["path"], b["path"], a["kind"], t["kind"]) == ("assets/My-Logo.png", "assets/My-Logo-2.png", "image", "text")
    msg = attachments.build_message("Use these", tmp_path, [a["path"], t["path"]])
    assert "opening hours 8-6" in msg and "you cannot see it" in msg
    assert attachments.split_message(msg) == ("Use these", [a["path"], t["path"]])
    with pytest.raises(attachments.AttachmentError):
        attachments.save(tmp_path, "virus.exe", b"MZ")
    with pytest.raises(Exception):
        attachments.build_message("x", tmp_path, ["../outside.txt"])
