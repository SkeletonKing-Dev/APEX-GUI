"""Local desktop conversations. Each save merges the live guide's bounded turn window."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path


class ChatHistory:
    def __init__(self, filename: Path):
        filename.parent.mkdir(parents=True, exist_ok=True)
        self._filename = filename
        with closing(self._connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                turns TEXT NOT NULL,
                updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")

    def _connect(self):
        return sqlite3.connect(self._filename, timeout=1)

    def save(self, conversation, turns):
        if not turns:
            return conversation
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if conversation is not None:
                row = db.execute("SELECT turns FROM conversations WHERE id = ?", (conversation,)).fetchone()
                if row is None:
                    return None   # A conversation deleted by another instance stays deleted.
                merged = {turn["id"]: turn for turn in json.loads(row[0])}
                merged.update((turn["id"], turn) for turn in turns)
                payload = json.dumps(list(merged.values()), ensure_ascii=False)
                if payload != row[0]:
                    db.execute("UPDATE conversations SET turns = ?, updated = CURRENT_TIMESTAMP WHERE id = ?",
                               (payload, conversation))
                return conversation
            plan_title = next((turn["title"] for turn in turns if turn.get("kind") == "plan"), "Conversation")
            title = next((turn["text"] for turn in turns if turn["role"] == "user"), plan_title)
            title = " ".join(title.split())[:100] or "Conversation"
            result = db.execute("INSERT INTO conversations(title, turns) VALUES (?, ?)",
                                (title, json.dumps(turns, ensure_ascii=False)))
            return result.lastrowid

    def conversations(self, query=""):
        query = query.strip()
        with closing(self._connect()) as db:
            return db.execute("""
                SELECT id, title, datetime(updated, 'localtime') FROM conversations
                WHERE instr(lower(title), lower(?)) > 0 OR instr(lower(turns), lower(?)) > 0
                ORDER BY updated DESC, id DESC
            """, (query, query)).fetchall()

    def turns(self, conversation):
        with closing(self._connect()) as db:
            row = db.execute("SELECT turns FROM conversations WHERE id = ?", (conversation,)).fetchone()
        return json.loads(row[0]) if row else []

    def delete(self, conversation):
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM conversations WHERE id = ?", (conversation,))
