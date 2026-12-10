import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.agent import DEFAULT_MODEL, run_turn
from src.db import get_recent_messages
from src.exporter import generate_docx_bytes, generate_pdf_bytes
from src.retriever import build_index

BASE_DIR = Path(__file__).resolve().parent.parent
UI_FILE = BASE_DIR / "static" / "index.html"
PDF_DIR = BASE_DIR / "data" / "pdfs"
DB_FILE = BASE_DIR / "data" / "agent_memory.db"

app = FastAPI(
    title="Enterprise Hybrid RAG & Tool-Calling Agent API",
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


class ChatRequest(BaseModel):
    session_id: str = Field(default="api_session_1", min_length=1, max_length=100)
    message: str = Field(..., min_length=1, max_length=4000)
    model: str = Field(default=DEFAULT_MODEL, min_length=1, max_length=100)


class ChatResponse(BaseModel):
    session_id: str
    model: str
    answer: str


def _get_all_session_messages(session_id: str) -> list[dict[str, Any]]:
    if not DB_FILE.exists():
        return []
    with sqlite3.connect(DB_FILE) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT role, content, created_at
            FROM messages
            WHERE session_id = ?
            ORDER BY id ASC
            """,
            (session_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/")
def serve_ui() -> FileResponse:
    if not UI_FILE.exists():
        raise HTTPException(status_code=404, detail="UI file not found.")
    return FileResponse(UI_FILE)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "model": DEFAULT_MODEL}


@app.get("/sessions")
def list_sessions() -> dict[str, Any]:
    if not DB_FILE.exists():
        return {"sessions": []}

    with sqlite3.connect(DB_FILE) as conn:
        conn.row_factory = sqlite3.Row
        session_rows = conn.execute(
            """
            SELECT session_id, MAX(created_at) AS updated_at
            FROM messages
            GROUP BY session_id
            ORDER BY MAX(id) DESC
            """
        ).fetchall()

        sessions: list[dict[str, Any]] = []
        for s in session_rows:
            sid = s["session_id"]
            first_user = conn.execute(
                """
                SELECT content
                FROM messages
                WHERE session_id = ? AND role = 'user'
                ORDER BY id ASC
                LIMIT 1
                """,
                (sid,),
            ).fetchone()
            raw_title = (first_user["content"] if first_user else "New Conversation").strip().splitlines()[0]
            title = raw_title[:68] + ("..." if len(raw_title) > 68 else "")
            sessions.append({
                "session_id": sid,
                "title": title or "New Conversation",
                "updated_at": s["updated_at"] or "",
            })

    return {"sessions": sessions}


@app.delete("/sessions/{session_id}")
def delete_session(session_id: str) -> dict[str, Any]:
    if DB_FILE.exists():
        with sqlite3.connect(DB_FILE) as conn:
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            conn.execute(
                "DELETE FROM tool_calls WHERE session_id = ?",
                (session_id,),
            )
            conn.commit()
    return {"status": "deleted", "session_id": session_id}


@app.get("/sessions/{session_id}/export/pdf")
def export_session_pdf(session_id: str, topic: str | None = None) -> Response:
    messages = _get_all_session_messages(session_id)
    pdf_bytes = generate_pdf_bytes(messages, topic_override=topic)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{session_id}.pdf"'},
    )


@app.get("/sessions/{session_id}/export/docx")
def export_session_docx(session_id: str, topic: str | None = None) -> Response:
    messages = _get_all_session_messages(session_id)
    docx_bytes = generate_docx_bytes(messages, topic_override=topic)
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{session_id}.docx"'},
    )


@app.post("/chat", response_model=ChatResponse)
def chat_endpoint(req: ChatRequest) -> ChatResponse:
    """Run one stateful agent turn and return the grounded answer."""
    try:
        answer = run_turn(
            session_id=req.session_id,
            user_prompt=req.message,
            model=req.model,
        )
        return ChatResponse(
            session_id=req.session_id,
            model=req.model,
            answer=answer,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/ingest", summary="Upload a PDF into data/pdfs and rebuild the hybrid index")
async def ingest_pdf(file: UploadFile = File(...)) -> dict:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only .pdf files are allowed.")

    PDF_DIR.mkdir(parents=True, exist_ok=True)
    safe_filename = Path(file.filename).name
    dest_path = PDF_DIR / safe_filename

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")

    dest_path.write_bytes(content)

    try:
        embeddings, chunks = build_index(pdf_dir=str(PDF_DIR))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Index rebuild failed: {exc}") from exc

    return {
        "status": "ingested",
        "filename": safe_filename,
        "saved_to": str(dest_path),
        "bytes": len(content),
        "total_chunks": len(chunks),
        "embedding_shape": list(embeddings.shape),
    }


@app.get("/sessions/{session_id}/history")
def get_session_history(session_id: str, limit: int = 20) -> dict[str, Any]:
    """Read bounded conversation messages for a session from SQLite."""
    messages = get_recent_messages(session_id=session_id, limit=limit)
    return {"session_id": session_id, "count": len(messages), "messages": messages}


@app.get("/sessions/{session_id}/tools")
def get_session_tool_logs(session_id: str) -> dict[str, Any]:
    """Inspect tool call executions, latency_ms, and statuses from SQLite."""
    if not DB_FILE.exists():
        return {"session_id": session_id, "count": 0, "tool_calls": []}

    with sqlite3.connect(DB_FILE) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, tool_name, arguments_json, status, latency_ms, created_at
            FROM tool_calls
            WHERE session_id = ?
            ORDER BY id ASC
            """,
            (session_id,),
        ).fetchall()

    return {
        "session_id": session_id,
        "count": len(rows),
        "tool_calls": [dict(r) for r in rows],
    }