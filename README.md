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

## Benchmarks (120 Unique Connections)

Benchmarked with [benchmark/stress_test.py](benchmark/stress_test.py) across 120 unique connections (varied JSON & HTML sources) x 3 rounds (Cold Start -> Unchanged Burst -> Mutated Content Burst) using local Ollama (`qwen2.5:7b`), Redis, and PostgreSQL (**0 failures, 0 timeouts** across all runs below):

| Configuration | Cold Start (wall / p50) | Unchanged Burst (jobs/s / p50) | Mutated Burst (jobs/s / p50 / Peak Q) |
|---|---|---|---|
| **Baseline (2 workers)** | 106.6s / 1,807ms | 56.2 / 12ms | 56.7 / 13ms / Q:87 |
| **1. Concurrency only (`16`, 1w)** | 111.7s / 13,242ms | 62.0 / 77ms | 72.1 / 88ms / Q:61 |
| **2. HTTP Keep-Alive Pool (1w)** | 113.7s / 877ms | 56.5 / **1ms** | 56.3 / **1ms** / Q:95 |
| **3. Batched DB only (1w)** | 114.1s / 874ms | 43.4 / 9ms | 43.4 / 10ms / Q:105 |
| **4. All 3 Combined (`16`, 1w)** | 107.0s / 3,803ms | 62.6 / 9ms | 62.7 / 22ms / Q:11 |
| **Tuned 3 Workers (`llm_slots=2`)** | 111.6s / 1,789ms | **64.8** / 22ms | 64.6 / 23ms / Q:29 |
| **Tuned 6 Workers (`llm_slots=2`)** | **107.2s** / 1,800ms | 63.0 / 51ms | 62.9 / 42ms / **Q:0** |

```mermaid
xychart-beta
    title "Mutated Content Burst Throughput (jobs/s, 120 Unique Connections)"
    x-axis ["Base 2w", "Conc 16", "HTTP Pool", "Batch DB", "All Opts", "Tuned 3w", "Tuned 6w"]
    y-axis "Throughput (jobs/s)" 0 --> 80
    bar [56.7, 72.1, 56.3, 43.4, 62.7, 64.6, 62.9]
```

**Takeaways:** Reusing a shared `httpx.AsyncClient` keep-alive pool was the biggest per-job win, cutting median cached-extractor latency from **13ms to 1ms** (10x faster). Adding a shared Redis LLM semaphore (`llm_slots=2`) kept cold-start LLM p50 latency flat at **~1.8s** across 3–6 workers (compared to 13.2s unthrottled), while 6 tuned workers drained the Redis queue to **0** faster than the benchmark could enqueue jobs.

