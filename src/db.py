import json
from pathlib import Path
import sqlite3
from typing import Any

DB_FILE = Path("data/agent_memory.db")


def get_connection(db_path: Path = DB_FILE) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys enabled and Row dict-like access."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path = DB_FILE) -> None:
    """Create tables for sessions, conversation messages, tool call traces, and casual chats."""
    schema_sql = """
    CREATE TABLE IF NOT EXISTS sessions (
        session_id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('system', 'user', 'assistant', 'tool')),
        content TEXT NOT NULL,
        tool_name TEXT,
        tool_calls_json TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS tool_calls (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        message_id INTEGER,
        tool_name TEXT NOT NULL,
        arguments_json TEXT NOT NULL,
        result_json TEXT,
        status TEXT NOT NULL CHECK(status IN ('success', 'error')),
        latency_ms REAL NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
        FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS casual_chats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        user_message TEXT NOT NULL,
        assistant_reply TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
    );

    CREATE INDEX IF NOT EXISTS idx_messages_session_id ON messages(session_id, id);
    CREATE INDEX IF NOT EXISTS idx_tool_calls_session_id ON tool_calls(session_id, id);
    CREATE INDEX IF NOT EXISTS idx_casual_chats_session_id ON casual_chats(session_id, id);
    """
    with get_connection(db_path) as conn:
        conn.executescript(schema_sql)


def ensure_session(session_id: str, db_path: Path = DB_FILE) -> None:
    """Insert a session row if it does not already exist."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO sessions (session_id) VALUES (?);",
            (session_id,),
        )


def add_message(
    session_id: str,
    role: str,
    content: str,
    tool_name: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    db_path: Path = DB_FILE,
) -> int:
    """Persist a chat message and return its inserted row ID."""
    ensure_session(session_id, db_path)
    tool_calls_json = json.dumps(tool_calls, ensure_ascii=False) if tool_calls else None
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO messages (session_id, role, content, tool_name, tool_calls_json)
            VALUES (?, ?, ?, ?, ?);
            """,
            (session_id, role, content, tool_name, tool_calls_json),
        )
        return int(cursor.lastrowid)


def log_casual_chat(
    session_id: str,
    user_message: str,
    assistant_reply: str,
    db_path: Path = DB_FILE,
) -> int:
    """Persist casual conversation turns separately from document messages."""
    ensure_session(session_id, db_path)
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO casual_chats (session_id, user_message, assistant_reply)
            VALUES (?, ?, ?);
            """,
            (session_id, user_message, assistant_reply),
        )
        return int(cursor.lastrowid)


def get_recent_messages(
    session_id: str,
    limit: int = 10,
    db_path: Path = DB_FILE,
) -> list[dict[str, Any]]:
    """Fetch the most recent `limit` messages in chronological order."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, session_id, role, content, tool_name, tool_calls_json, created_at
            FROM messages
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?;
            """,
            (session_id, limit),
        ).fetchall()

    ordered_rows = list(reversed(rows))
    messages: list[dict[str, Any]] = []
    for row in ordered_rows:
        msg: dict[str, Any] = {
            "role": row["role"],
            "content": row["content"],
        }
        if row["tool_name"]:
            msg["tool_name"] = row["tool_name"]
        if row["tool_calls_json"]:
            msg["tool_calls"] = json.loads(row["tool_calls_json"])
        messages.append(msg)
    return messages


def log_tool_call(
    session_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    result: Any,
    status: str,
    latency_ms: float,
    message_id: int | None = None,
    db_path: Path = DB_FILE,
) -> int:
    """Record tool execution details, status, and latency."""
    ensure_session(session_id, db_path)
    args_json = json.dumps(arguments, ensure_ascii=False, default=str)
    res_json = json.dumps(result, ensure_ascii=False, default=str)
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO tool_calls (
                session_id, message_id, tool_name, arguments_json, result_json, status, latency_ms
            )
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (session_id, message_id, tool_name, args_json, res_json, status, latency_ms),
        )
        return int(cursor.lastrowid)


if __name__ == "__main__":
    test_session = "smoke_test_session"
    add_message(test_session, "user", "Explain monsoon winds in India.")
    add_message(test_session, "assistant", "Let me search the notes.")
    log_casual_chat(test_session, "hey", "Hey! How's your day going?")
    log_tool_call(
        session_id=test_session,
        tool_name="hybrid_search_notes",
        arguments={"query": "Indian monsoon winds", "top_k": 3},
        result={"hits": 3},
        status="success",
        latency_ms=42.5,
    )
    history = get_recent_messages(test_session, limit=10)
    print(f"Loaded {len(history)} messages for '{test_session}':")
    for m in history:
        print(f"  - [{m['role']}] {m['content']}")