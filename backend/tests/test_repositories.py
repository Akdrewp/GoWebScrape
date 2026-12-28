"""DB-agnostic repository contract tests (runs against any RepositoryBundle)."""

from __future__ import annotations

import asyncio
from uuid import uuid4

from app.domain.models import (
    ConnectionCreate,
    ConnectionUpdate,
    ExtractionMode,
    ExtractionRunCreate,
    ExtractorCreate,
    LLMProviderCreate,
    LLMProviderUpdate,
    ProviderType,
    ResourceCreate,
    ResourceUpdate,
    RunStatus,
    SchemaCreate,
    SchemaUpdate,
)
from app.repositories.base import RepositoryBundle
from app.repositories.memory import MemoryRepositoryBundle


async def run_repository_contract(repos: RepositoryBundle) -> None:
    missing_id = uuid4()

    # --- 1. Missing IDs ---
    assert await repos.llm_providers.get(missing_id) is None
    assert await repos.llm_providers.delete(missing_id) is False
    assert await repos.schemas.get(missing_id) is None
    assert await repos.resources.get(missing_id) is None
    assert await repos.connections.get(missing_id) is None
    assert await repos.extractors.get_active(missing_id) is None
    assert await repos.runs.get_latest_successful(missing_id) is None

    # --- 2. LLM Providers: default switching & fallback ---
    p1 = await repos.llm_providers.create(
        LLMProviderCreate(
            name="Ollama",
            provider_type=ProviderType.OLLAMA,
            model_name="qwen2.5:7b",
            is_default=False,
        )
    )
    # Fallback to first provider when none is marked default
    assert (await repos.llm_providers.get_default()).id == p1.id

    p2 = await repos.llm_providers.create(
        LLMProviderCreate(
            name="OpenAI",
            provider_type=ProviderType.OPENAI,
            model_name="gpt-4o-mini",
            is_default=True,
        )
    )
    assert (await repos.llm_providers.get_default()).id == p2.id

    # Promoting p1 to default unsets p2
    await repos.llm_providers.update(p1.id, LLMProviderUpdate(is_default=True))
    assert (await repos.llm_providers.get_default()).id == p1.id
    assert (await repos.llm_providers.get(p2.id)).is_default is False

    # --- 3. Schemas & Resources: partial updates ---
    schema = await repos.schemas.create(
        SchemaCreate(
            name="Products",
            description="v1",
            json_schema={"type": "object", "properties": {"name": {"type": "string"}}},
        )
    )
    updated_schema = await repos.schemas.update(schema.id, SchemaUpdate(description="v2"))
    assert updated_schema is not None
    assert updated_schema.name == "Products"  # untouched field preserved
    assert updated_schema.description == "v2"

    resource = await repos.resources.create(
        ResourceCreate(
            name="Store",
            url="http://127.0.0.1:8000/products",
            headers={"X-API-Key": "secret"},
        )
    )
    updated_res = await repos.resources.update(resource.id, ResourceUpdate(name="Store v2"))
    assert updated_res is not None
    assert updated_res.url == "http://127.0.0.1:8000/products"
    assert updated_res.headers == {"X-API-Key": "secret"}

    # --- 4. Connections: enabled_only filter ---
    c1 = await repos.connections.create(
        ConnectionCreate(
            name="Active Conn",
            resource_id=resource.id,
            schema_id=schema.id,
            llm_provider_id=p1.id,
            mode=ExtractionMode.EXTRACTOR,
            schedule_interval_seconds=60,
            enabled=True,
        )
    )
    c2 = await repos.connections.create(
        ConnectionCreate(
            name="Paused Conn",
            resource_id=resource.id,
            schema_id=schema.id,
            mode=ExtractionMode.LLM,
            enabled=False,
        )
    )
    assert len(await repos.connections.list()) == 2
    enabled = await repos.connections.list(enabled_only=True)
    assert [c.id for c in enabled] == [c1.id]

    await repos.connections.update(c1.id, ConnectionUpdate(last_hash="hash-1"))
    assert (await repos.connections.get(c1.id)).last_hash == "hash-1"

    # --- 5. Extractors: monotonic versioning & single active ---
    e1 = await repos.extractors.save_new_active(
        ExtractorCreate(connection_id=c1.id, code="def extract(r): return {'v': 1}")
    )
    e2 = await repos.extractors.save_new_active(
        ExtractorCreate(connection_id=c1.id, code="def extract(r): return {'v': 2}")
    )
    e3 = await repos.extractors.save_new_active(
        ExtractorCreate(connection_id=c1.id, code="def extract(r): return {'v': 3}")
    )
    assert [e1.version, e2.version, e3.version] == [1, 2, 3]
    active = await repos.extractors.get_active(c1.id)
    assert active is not None and active.id == e3.id
    all_ext = await repos.extractors.list_for_connection(c1.id)
    assert sum(1 for e in all_ext if e.is_active) == 1

    # --- 6. Runs: ordering, pagination, and latest successful ---
    r_healed = await repos.runs.create(
        ExtractionRunCreate(
            connection_id=c1.id,
            status=RunStatus.HEALED,
            mode_used=ExtractionMode.EXTRACTOR,
            content_hash="h1",
            structured_output={"name": "First"},
            llm_called=True,
        )
    )
    r_unchanged = await repos.runs.create(
        ExtractionRunCreate(
            connection_id=c1.id,
            status=RunStatus.UNCHANGED,
            mode_used=ExtractionMode.EXTRACTOR,
            content_hash="h1",
        )
    )
    r_failed = await repos.runs.create(
        ExtractionRunCreate(
            connection_id=c1.id,
            status=RunStatus.FAILED,
            mode_used=ExtractionMode.EXTRACTOR,
            content_hash="h2",
            error_message="boom",
        )
    )
    latest = await repos.runs.get_latest_successful(c1.id)
    assert latest is not None and latest.id == r_healed.id

    page1 = await repos.runs.list_for_connection(c1.id, limit=2, offset=0)
    page2 = await repos.runs.list_for_connection(c1.id, limit=2, offset=2)
    assert [r.id for r in page1] == [r_failed.id, r_unchanged.id]
    assert [r.id for r in page2] == [r_healed.id]

    # --- 7. Deletes ---
    assert await repos.connections.delete(c2.id) is True
    assert await repos.connections.get(c2.id) is None


def test_memory_repository_contract() -> None:
    asyncio.run(run_repository_contract(MemoryRepositoryBundle()))
