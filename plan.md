# AI Webscraper — Implementation Plan

This plan breaks [spec.md](file:///home/james-paul/ai-webscraper/spec.md) into 6 incremental, independently verifiable phases.

---

## Phase 1: Infrastructure & Backend Skeleton
**Goal:** Stand up PostgreSQL via Docker Compose and initialize the FastAPI backend with configuration and health check.

1. Create `docker-compose.yml` with a `postgres:16` service (persistent volume, local port `5432`).
2. Create `backend/pyproject.toml` with dependencies (`fastapi`, `uvicorn`, `sqlalchemy[asyncio]`, `asyncpg`, `alembic`, `pydantic-settings`, `httpx`, `apscheduler`, `langchain`, `langgraph`, `langchain-ollama`, `langchain-openai`).
3. Create `backend/app/config.py` (`Settings` loaded from `.env` / environment variables).
4. Create `backend/app/main.py` with FastAPI app, CORS middleware (for local Vite dev server), and `GET /api/v1/health`.

**Verification:** `docker compose up -d` starts Postgres cleanly; `uvicorn app.main:app` serves `GET /api/v1/health` -> `200 OK`.

---

## Phase 2: Domain Models & Swappable Repository Layer
**Goal:** Define DB-agnostic domain models and repository Protocols, then implement the PostgreSQL backend behind them.

1. Create `backend/app/domain/models.py` — pure Pydantic models + enums (`LLMProvider`, `SchemaDef`, `Resource`, `Connection`, `Extractor`, `ExtractionRun`, plus Create/Update DTOs).
2. Create `backend/app/repositories/base.py` — abstract `Protocol` interfaces (`LLMProviderRepo`, `SchemaRepo`, `ResourceRepo`, `ConnectionRepo`, `ExtractorRepo`, `RunRepo`) + `UnitOfWork` / repo bundle.
3. Create `backend/app/repositories/postgres/db.py` — async SQLAlchemy engine, session factory, and `Base`.
4. Create `backend/app/repositories/postgres/orm.py` — SQLAlchemy ORM tables matching the 6 entities in `spec.md`.
5. Create `backend/app/repositories/postgres/repos.py` — concrete Postgres implementations of each `Protocol`, converting ORM rows <-> domain Pydantic models.
6. Create `backend/app/api/deps.py` — FastAPI dependency providers returning the abstract repo interfaces (so routes never import SQLAlchemy).
7. Add an in-memory repository implementation (`backend/app/repositories/memory.py`) for fast unit tests and to prove DB swappability.

**Verification:** Unit tests pass against both `memory` repos and live Postgres repos (CRUD round-trips for all 6 entities).

---

## Phase 3: Core Pipeline & Scheduler Services
**Goal:** Port and harden the MVP LangGraph workflow into clean, DB-backed services.

1. Create `backend/app/services/validator.py` — JSON Schema validator (supporting nested objects, arrays, primitives, and required fields).
2. Create `backend/app/services/llm.py` — helper wrapping `init_chat_model` for `LLMProvider` records (`ollama`, `openai`, `anthropic`, `google_genai`, `openai_compatible`) plus a `test_provider()` connectivity check.
3. Create `backend/app/services/pipeline.py` — LangGraph workflow:
   - `fetch_resource` (`httpx` with custom method/headers/timeout)
   - `preclean_and_hash` (`raw_data` hash for `extractor` mode; cleaned text hash for `llm` mode)
   - `run_extractor` (loads active code from `ExtractorRepo`, executes, validates)
   - `generate_extractor` (self-healing 3-attempt retry loop with error feedback, saves new active version to `ExtractorRepo`)
   - `llm_extract` (direct `with_structured_output(json_schema)` for `llm` mode)
   - `RunService.execute_connection(connection_id, force=False)` — orchestrates the graph, updates `last_hash`/`last_checked_at`, and persists the `ExtractionRun`.
4. Create `backend/app/services/scheduler.py` — `APScheduler` wrapper that loads enabled connections on startup and exposes `sync_connection(conn)` / `remove_connection(conn_id)`.

**Verification:** Trigger `RunService.execute_connection` against `MVP/test_server/app.py` for all 4 scenarios (cold start, unchanged, content change with 0 LLM calls, layout drift self-healing) and verify `extraction_runs` + `extractors` rows in Postgres.

---

## Phase 4: REST API (`/api/v1`)
**Goal:** Expose all CRUD, testing, manual run, history, and latest-snapshot endpoints.

1. Create `backend/app/api/v1/llm_providers.py` — CRUD + `POST /{id}/test` (mask `api_key` in responses).
2. Create `backend/app/api/v1/schemas.py` — CRUD for target schemas.
3. Create `backend/app/api/v1/resources.py` — CRUD for resources (mask sensitive header values in responses).
4. Create `backend/app/api/v1/connections.py` — CRUD (syncing `APScheduler` on create/update/delete) +:
   - `POST /{id}/run?force=false`
   - `GET /{id}/runs` (paginated)
   - `GET /{id}/latest`
   - `GET /{id}/extractor`
5. Wire all routers into `backend/app/main.py` and hook `scheduler.start()` / `scheduler.shutdown()` into FastAPI lifespan.

**Verification:** FastAPI Swagger UI (`/docs`) shows all endpoints; end-to-end API test script creates a provider, schema, resource, connection, triggers a run, and fetches `/latest` and `/runs`.

---

## Phase 5: Basic, Clean Web UI (React + Vite + TypeScript)
**Goal:** Build a minimal, uncluttered frontend covering all user workflows.

1. Scaffold `frontend/` with Vite (`react-ts`), minimal clean CSS (clean typography, simple tables/forms, no heavy UI bloat), and `react-router-dom`.
2. Create `frontend/src/api/client.ts` — typed API client for all `/api/v1` endpoints.
3. Create `frontend/src/components/Layout.tsx` — simple top nav bar (`Dashboard`, `Connections`, `Schemas`, `Resources`, `LLM Providers`).
4. Build pages:
   - `Dashboard.tsx` — connections table with status badges, last checked time, and "Run Now" button.
   - `Schemas.tsx` + `SchemaBuilder.tsx` — visual field builder (name, type, required, clarifying description) with a toggle to view/edit raw JSON Schema.
   - `Resources.tsx` — list + form for URL, method, and optional key-value headers.
   - `Connections.tsx` — list + form linking Resource + Schema + LLM Provider, mode (`extractor` / `llm`), schedule interval, enable/pause toggle.
   - `ConnectionDetail.tsx` — run history table, JSON viewer for structured outputs, simple diff view between two runs, and read-only viewer for the active generated Python extractor.
   - `Settings.tsx` — LLM provider list/form + "Test Connection" button.

**Verification:** `npm run build` succeeds with zero TypeScript errors; full manual walkthrough in browser creating a provider, schema, resource, connection, running it, and inspecting history/extractor.

---

## Phase 6: Polish & Developer Experience
**Goal:** Make the project effortless to run and maintain.

1. Add root `README.md` with quickstart instructions (`docker compose up -d`, backend, frontend).
2. Add `.env.example` and `.gitignore` (ignoring `.venv`, `node_modules`, `.env`, `__pycache__`).
3. Run full test suite (backend unit/integration tests + frontend typecheck/build).
