from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime

from mini_agent.core.types import Message, ToolCall

DEFAULT_TITLE = "新对话"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class Session:
    id: str
    title: str
    workspace: str
    created_at: str
    updated_at: str


class SessionStore:
    def __init__(self, db_path: str) -> None:
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                workspace TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT,
                tool_calls TEXT,
                tool_call_id TEXT,
                interrupted INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def create(self, workspace: str = "") -> Session:
        now = _now()
        session = Session(
            id=uuid.uuid4().hex,
            title=DEFAULT_TITLE,
            workspace=workspace,
            created_at=now,
            updated_at=now,
        )
        self._conn.execute(
            "INSERT INTO sessions (id, title, workspace, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (
                session.id,
                session.title,
                session.workspace,
                session.created_at,
                session.updated_at,
            ),
        )
        self._conn.commit()
        return session

    def list(self) -> list[Session]:
        rows = self._conn.execute(
            "SELECT * FROM sessions ORDER BY updated_at DESC, rowid DESC"
        ).fetchall()
        return [
            Session(
                id=row["id"],
                title=row["title"],
                workspace=row["workspace"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def load(self, session_id: str) -> tuple[Session, list[Message]]:
        row = self._conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            raise KeyError(session_id)
        session = Session(
            id=row["id"],
            title=row["title"],
            workspace=row["workspace"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
        messages: list[Message] = []
        for message_row in self._conn.execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY id", (session_id,)
        ).fetchall():
            calls: list[ToolCall] = []
            if message_row["tool_calls"]:
                calls = [
                    ToolCall(id=item["id"], name=item["name"], arguments=item["arguments"])
                    for item in json.loads(message_row["tool_calls"])
                ]
            messages.append(
                Message(
                    role=message_row["role"],
                    content=message_row["content"],
                    tool_calls=calls,
                    tool_call_id=message_row["tool_call_id"],
                    interrupted=bool(message_row["interrupted"]),
                )
            )
        return session, messages

    def append(self, session_id: str, message: Message) -> None:
        now = _now()
        tool_calls = (
            json.dumps(
                [
                    {"id": call.id, "name": call.name, "arguments": call.arguments}
                    for call in message.tool_calls
                ],
                ensure_ascii=False,
            )
            if message.tool_calls
            else None
        )
        self._conn.execute(
            """
            INSERT INTO messages
                (session_id, role, content, tool_calls, tool_call_id, interrupted, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                message.role,
                message.content,
                tool_calls,
                message.tool_call_id,
                1 if message.interrupted else 0,
                now,
            ),
        )
        row = self._conn.execute(
            "SELECT title FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is not None and message.role == "user" and row["title"] == DEFAULT_TITLE:
            self._conn.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
                ((message.content or "")[:30], now, session_id),
            )
        else:
            self._conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id)
            )
        self._conn.commit()

    def delete(self, session_id: str) -> None:
        self._conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        self._conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        self._conn.commit()

    def touch(self, session_id: str) -> None:
        self._conn.execute(
            "UPDATE sessions SET updated_at = ? WHERE id = ?", (_now(), session_id)
        )
        self._conn.commit()
