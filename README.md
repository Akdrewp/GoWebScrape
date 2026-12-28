# AI Webscraper

Self-hosted, single-user web application that monitors HTTP resources on a schedule, detects content changes, and parses changed content into user-defined JSON Schemas using configurable LLMs (local Ollama or cloud providers).

See [spec.md](spec.md) for the full architecture and [plan.md](plan.md) for the implementation plan.

## Features
- **Two extraction modes per connection:**
  - **`extractor` (self-healing):** LLM writes a deterministic Python parser once; subsequent changes run in ~1ms with 0 LLM calls. If layout drift breaks schema validation, the LLM automatically regenerates the extractor.
  - **`llm`:** Direct structured-output LLM parsing on every detected change.
- **Swappable Repository Layer:** Business logic and API routes depend only on abstract `Protocol` interfaces (`backend/app/repositories/base.py`), with PostgreSQL and in-memory implementations included.
- **Basic, Clean Web UI:** Manage LLM providers, visual/raw JSON Schemas, resources, scheduled connections, run history, snapshot comparisons, and inspect generated extractors.

## Quickstart

### 1. Start PostgreSQL (optional — or use `STORAGE_BACKEND=memory`)
```bash
docker compose up -d
```

### 2. Start the Backend
```bash
uv pip install -e "./backend[dev]"
cd backend

# With PostgreSQL:
uvicorn app.main:app --reload

# Or without Postgres (in-memory storage):
STORAGE_BACKEND=memory uvicorn app.main:app --reload
```
API docs: `http://127.0.0.1:8000/docs`

### 3. Start the Frontend
```bash
cd frontend
npm install
npm run dev
```
Web UI: `http://localhost:5173`

## Running Tests
```bash
# Backend unit & API tests (offline, fast)
PYTHONPATH=backend pytest backend/tests --ignore=backend/tests/test_e2e.py

# Live E2E test (requires MVP/test_server and local Ollama running)
PYTHONPATH=backend pytest backend/tests/test_e2e.py

# Frontend typecheck & production build
cd frontend && npm run build
```
