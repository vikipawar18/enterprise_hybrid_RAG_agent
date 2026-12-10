# RaisingSky Tech — Enterprise Hybrid RAG & Tool-Calling Agent

A local-first AI assistant and web chat workspace built with **FastAPI**, **Ollama**, **SQLite**, and a clean separated frontend (**HTML, CSS, JavaScript**) branded under **RaisingSky Tech**.

## Features

- **Hybrid RAG & Tool Calling:** Searches indexed PDF documents (`data/pdfs`) and returns grounded answers with source references.
- **Stateful SQLite Memory:** Persists conversation history and tool execution logs in `data/agent_memory.db`.
- **Fast Casual Chat Path:** Handles casual greetings/small-talk quickly in a friendly tone without running document tool searches, keeping SQLite records intact while keeping the main document UI focused.
- **RaisingSky Tech Web UI (`static/`):**
  - Separated frontend files (`index.html`, `styles.css`, `app.js`)
  - Light and Dark mode support
  - Live date-time header and dynamic topic title
  - Right-side resizable chat history sidebar with search
  - PDF upload (`/ingest`) and index rebuild
  - Query sent timestamp, animated thinking indicator with time-based status messages and elapsed timer, and response generated timestamp
- **Export & Sharing (`src/exporter.py`):** Download conversations as **PDF** or **DOCX**, delete sessions, or copy transcripts to clipboard.

## Project Structure

```text
enterprise_rag_agent/
├── data/
│   ├── agent_memory.db
│   └── pdfs/
├── src/
│   ├── api.py
│   ├── agent.py
│   ├── db.py
│   ├── exporter.py
│   ├── retriever.py
│   └── tools.py
├── static/
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── requirements.txt
└── README.md