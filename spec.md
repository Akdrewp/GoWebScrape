# AI Webscraper — Design & Technical Specification

## 1. Overview & Goals

A self-hosted, single-user web application that monitors HTTP resources (JSON APIs, RSS/XML feeds, static HTML) on user-defined schedules, detects content changes, and parses changed content into user-defined target schemas using configurable LLM endpoints (local Ollama or cloud providers).

### Core Principles
- **Dynamic Parsing:** Users define any target schema (with optional clarifying field descriptions) and point any HTTP resource at it.
- **Cost & Speed Efficiency:** Supports both a self-healing **Extractor mode** (LLM writes a deterministic Python parser once; subsequent runs cost $0 and take ~1ms until layout drift triggers regeneration) and direct **LLM mode** (for volatile/unstructured content or synthesis).
- **Database Independence:** All persistence is isolated behind abstract Repository interfaces so the backing database (PostgreSQL by default) can be swapped without modifying business logic, pipeline code, or API routes.
- **Minimal, Clean UI:** A very basic, clean, functional web interface without unnecessary visual clutter.

---

## 2. System Architecture

```mermaid
flowchart LR
    UI["React + Vite + TS<br/>(Basic, Clean Web UI)"] -->|REST API| API["FastAPI Backend"]
    SCHED["APScheduler<br/>(Background Poller)"] --> SVC["Pipeline Service<br/>(LangGraph)"]
    API --> SVC
    API --> REPO["Repository Interfaces<br/>(Abstract Protocols)"]
    SVC --> REPO
    REPO --> PG["PostgreSQL Impl<br/>(SQLAlchemy / asyncpg)"]
    SVC --> LLM["LLM Backbone<br/>(LangChain init_chat_model)"]
    SVC --> HTTP["HTTP Fetcher<br/>(httpx)"]
```

### Tech Stack
- **Backend:** Python 3.12+, FastAPI, LangGraph, LangChain (`init_chat_model`), `httpx`, `APScheduler`, Pydantic v2.
- **Database (Default):** PostgreSQL (via Docker Compose for easy local setup), accessed strictly through a swappable Repository layer (SQLAlchemy 2.0).
- **Frontend:** React + Vite + TypeScript (minimal, clean styling).

---

## 3. Data Model & Persistence Layer

Domain models are plain Pydantic models shared across services and API routes. Persistence is abstracted behind repository interfaces (`LLMProviderRepo`, `SchemaRepo`, `ResourceRepo`, `ConnectionRepo`, `ExtractorRepo`, `RunRepo`) injected via FastAPI dependency injection.

### Entities

1. **`llm_providers`**
   - `id` (UUID, PK)
   - `name` (str)
   - `provider_type` (enum: `ollama` | `openai` | `anthropic` | `google_genai` | `openai_compatible`)
   - `model_name` (str, e.g. `qwen2.5:7b`, `gpt-4o-mini`)
   - `base_url` (str, optional)
   - `api_key` (str, optional — masked in API responses)
   - `temperature` (float, default `0.0`)
   - `timeout_seconds` (int, default `120`)
   - `is_default` (bool)
   - `created_at`, `updated_at` (timestamp)

2. **`schemas`**
   - `id` (UUID, PK)
   - `name` (str)
   - `description` (str, optional)
   - `json_schema` (JSONB — standard JSON Schema with per-field `description` for clarifying instructions)
   - `created_at`, `updated_at` (timestamp)

3. **`resources`**
   - `id` (UUID, PK)
   - `name` (str)
   - `url` (str)
   - `http_method` (str, default `GET`)
   - `headers` (JSONB, optional — e.g. `Authorization` or custom API key headers; masked in API responses)
   - `created_at`, `updated_at` (timestamp)

4. **`connections`**
   - `id` (UUID, PK)
   - `name` (str)
   - `resource_id` (FK -> `resources.id`)
   - `schema_id` (FK -> `schemas.id`)
   - `llm_provider_id` (FK -> `llm_providers.id`, optional — falls back to default provider)
   - `mode` (enum: `extractor` | `llm`, default `extractor`)
   - `schedule_interval_seconds` (int, optional — e.g. `300` for every 5 minutes; `null` = manual only)
   - `enabled` (bool, default `true`)
   - `last_hash` (str, optional)
   - `last_checked_at` (timestamp, optional)
   - `created_at`, `updated_at` (timestamp)

5. **`extractors`**
   - `id` (UUID, PK)
   - `connection_id` (FK -> `connections.id`)
   - `version` (int)
   - `code` (text — generated Python module defining `def extract(raw_data: str) -> dict`)
   - `is_active` (bool)
   - `created_at` (timestamp)

6. **`extraction_runs`**
   - `id` (UUID, PK)
   - `connection_id` (FK -> `connections.id`)
   - `status` (enum: `unchanged` | `success` | `healed` | `failed`)
   - `mode_used` (enum: `extractor` | `llm`)
   - `content_hash` (str)
   - `structured_output` (JSONB, optional)
   - `error_message` (text, optional)
   - `duration_ms` (int)
   - `llm_called` (bool)
   - `created_at` (timestamp)

---

## 4. Core Pipeline, Scheduling & Extraction Modes

### Scheduling & Triggers
- On startup, the backend loads all `enabled` connections with a non-null `schedule_interval_seconds` and registers interval jobs in `APScheduler`.
- Creating, updating, pausing, or deleting a connection dynamically syncs its scheduled job.
- Manual execution via `POST /api/v1/connections/{id}/run` supports `?force=true` to bypass the hash check.

### LangGraph Execution Pipeline
1. **Fetch:** Sends an HTTP request via `httpx` to `resource.url` using `resource.http_method` and `resource.headers`.
2. **Pre-clean & Hash:**
   - In `extractor` mode, hashes `raw_data` (SHA-256) so both content changes and markup/layout drift are detected.
   - In `llm` mode, pre-cleans markup/CDATA/whitespace before hashing to avoid noise-triggered LLM calls.
   - If `content_hash == connection.last_hash` and not forced: records an `unchanged` run and exits.
3. **Mode Dispatch:**
   - **`extractor` mode:**
     - Loads the active extractor from `ExtractorRepo` and executes `extract(raw_data)`.
     - Validates the returned dict against `schema.json_schema`.
     - **Valid:** Records a `success` run (`llm_called=false`), updates `connection.last_hash`.
     - **Missing / Runtime Error / Validation Failure (Self-Heal):** Prompts the configured LLM (up to 3 attempts with error + broken-code feedback, returning plain Python in a code block) to generate a stdlib-only `extract(raw_data: str) -> dict` function, validates it, saves it as the new active version in `ExtractorRepo`, updates `last_hash`, and records a `healed` run (`llm_called=true`).
   - **`llm` mode:**
     - Builds a prompt with the target `json_schema` and cleaned content, invokes `init_chat_model(...).with_structured_output(json_schema)`, validates the output, updates `last_hash`, and records a `success` run (`llm_called=true`).

---

## 5. REST API (`/api/v1`)

| Resource | Endpoints |
|---|---|
| **LLM Providers** | `GET/POST /llm-providers`, `GET/PUT/DELETE /llm-providers/{id}`, `POST /llm-providers/{id}/test` |
| **Schemas** | `GET/POST /schemas`, `GET/PUT/DELETE /schemas/{id}` |
| **Resources** | `GET/POST /resources`, `GET/PUT/DELETE /resources/{id}` |
| **Connections** | `GET/POST /connections`, `GET/PUT/DELETE /connections/{id}` |
| **Execution & Data** | `POST /connections/{id}/run?force=false`, `GET /connections/{id}/runs`, `GET /connections/{id}/latest`, `GET /connections/{id}/extractor` |

---

## 6. Web UI (Basic & Clean)

A minimal, clean React + Vite + TypeScript SPA with simple top-level navigation and zero visual bloat:

1. **Dashboard:** Table of connections showing name, mode (`extractor`/`llm`), schedule, last status, last checked time, and a "Run Now" button.
2. **Schemas:** List + form with a **Visual Field Builder** (field name, type, required checkbox, optional clarifying description) and a **Raw JSON Schema** toggle.
3. **Resources:** List + form for name, URL, HTTP method, and optional key-value headers (masked).
4. **Connections:** List + form linking a Resource, Schema, and LLM Provider, with mode selector (`extractor` / `llm`), schedule interval, and enable/pause toggle.
5. **Connection Detail / History:** Chronological list of runs, JSON viewer for structured outputs, side-by-side diff between any two runs, and a read-only viewer for the active generated Python extractor.
6. **LLM Providers:** List + form for provider type, model name, optional base URL, optional API key, default toggle, and a "Test Connection" button.

---

## 7. Proposed Project Structure

```text
ai-webscraper/
├── docker-compose.yml          # PostgreSQL service
├── spec.md                     # This specification
├── MVP/                        # Original CLI MVP prototype
├── backend/
│   ├── pyproject.toml
│   └── app/
│       ├── main.py             # FastAPI entrypoint + lifespan (scheduler)
│       ├── config.py           # App settings (DB URL, etc.)
│       ├── domain/
│       │   └── models.py       # Pure Pydantic domain models
│       ├── repositories/
│       │   ├── base.py         # Abstract repository Protocols (DB-agnostic)
│       │   └── postgres/       # SQLAlchemy models + Postgres repo implementations
│       ├── services/
│       │   ├── pipeline.py     # LangGraph fetch/hash/extractor/LLM workflow
│       │   ├── scheduler.py    # APScheduler integration
│       │   └── validator.py    # JSON Schema validation
│       └── api/
│           └── v1/             # FastAPI routers
└── frontend/
    ├── package.json
    └── src/
        ├── api/                # Typed fetch client
        ├── pages/              # Dashboard, Schemas, Resources, Connections, Settings
        └── components/         # SchemaBuilder, JsonDiff, Layout
```
