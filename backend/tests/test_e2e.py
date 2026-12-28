"""E2E tests against the live MVP test_server (127.0.0.1:8000) and local Ollama (qwen2.5:7b).

Run with:
    PYTHONPATH=backend pytest -m e2e backend/tests/test_e2e.py
"""

from __future__ import annotations

import asyncio

import httpx

from app.domain.models import (
    ConnectionCreate,
    ExtractionMode,
    LLMProviderCreate,
    ProviderType,
    ResourceCreate,
    RunStatus,
    SchemaCreate,
)
from app.repositories.memory import MemoryRepositoryBundle
from app.services.pipeline import RunService

PRODUCT_SCHEMA = {
    "title": "ProductCatalog",
    "type": "object",
    "properties": {
        "store_name": {"type": "string"},
        "products": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "price": {"type": "number"},
                    "in_stock": {"type": "boolean"},
                },
                "required": ["name", "price", "in_stock"],
            },
        },
    },
    "required": ["store_name", "products"],
}


async def run_e2e_extractor_lifecycle() -> None:
    repos = MemoryRepositoryBundle()
    provider = await repos.llm_providers.create(
        LLMProviderCreate(
            name="Local Ollama",
            provider_type=ProviderType.OLLAMA,
            model_name="qwen2.5:7b",
            is_default=True,
        )
    )
    schema = await repos.schemas.create(
        SchemaCreate(name="ProductCatalog", json_schema=PRODUCT_SCHEMA)
    )
    resource = await repos.resources.create(
        ResourceCreate(name="Local Products", url="http://127.0.0.1:8000/products")
    )
    conn = await repos.connections.create(
        ConnectionCreate(
            name="Local Products E2E",
            resource_id=resource.id,
            schema_id=schema.id,
            llm_provider_id=provider.id,
            mode=ExtractionMode.EXTRACTOR,
        )
    )

    service = RunService()

    # 1. Cold start -> HEALED (extractor v1)
    r1 = await service.execute_connection(repos, conn.id)
    assert r1.status == RunStatus.HEALED and r1.llm_called is True
    assert len(r1.structured_output["products"]) == 3

    # 2. No change -> UNCHANGED
    r2 = await service.execute_connection(repos, conn.id)
    assert r2.status == RunStatus.UNCHANGED and r2.llm_called is False

    # 3. Content change (same layout) -> SUCCESS with 0 LLM calls
    httpx.post("http://127.0.0.1:8000/products/change-content", timeout=5.0).raise_for_status()
    r3 = await service.execute_connection(repos, conn.id)
    assert r3.status == RunStatus.SUCCESS and r3.llm_called is False

    # 4. Layout drift -> HEALED (extractor v2)
    httpx.post("http://127.0.0.1:8000/products/change-layout", timeout=5.0).raise_for_status()
    r4 = await service.execute_connection(repos, conn.id)
    assert r4.status == RunStatus.HEALED and r4.llm_called is True
    assert (await repos.extractors.get_active(conn.id)).version == 2


def test_e2e_extractor_lifecycle() -> None:
    asyncio.run(run_e2e_extractor_lifecycle())
