"""Black-box tests for the real APScheduler-backed SchedulerService."""

from __future__ import annotations

import asyncio
from typing import AsyncIterator
from unittest.mock import patch

import httpx

from app.domain.models import (
    ConnectionCreate,
    ConnectionUpdate,
    ExtractionMode,
    ExtractorCreate,
    LLMProviderCreate,
    ProviderType,
    ResourceCreate,
    SchemaCreate,
)
from app.repositories.memory import MemoryRepositoryBundle
from app.services.scheduler import SchedulerService


async def test_scheduler_runs_enabled_connection_and_stops_when_removed() -> None:
    """Verify SchedulerService triggers periodic runs and stops after removal/disable."""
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
        SchemaCreate(
            name="Simple",
            json_schema={
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
            },
        )
    )
    resource = await repos.resources.create(
        ResourceCreate(name="Target", url="http://127.0.0.1:8001/resource")
    )
    conn = await repos.connections.create(
        ConnectionCreate(
            name="Fast Poller",
            resource_id=resource.id,
            schema_id=schema.id,
            llm_provider_id=provider.id,
            mode=ExtractionMode.EXTRACTOR,
            schedule_interval_seconds=1,
            enabled=True,
        )
    )
    await repos.extractors.save_new_active(
        ExtractorCreate(
            connection_id=conn.id,
            code="def extract(raw_data: str) -> dict:\n    return {'ok': True}\n",
        )
    )

    async def repos_factory() -> AsyncIterator[MemoryRepositoryBundle]:
        yield repos

    loop = asyncio.get_running_loop()
    first_run_event = asyncio.Event()

    async def fake_async_request(
        self: httpx.AsyncClient,
        method: str,
        url: str,
        *args: object,
        **kwargs: object,
    ) -> httpx.Response:
        loop.call_soon_threadsafe(first_run_event.set)
        return httpx.Response(
            200,
            text="static-body",
            request=httpx.Request(method, url),
        )

    def fake_sync_request(
        self: httpx.Client,
        method: str,
        url: str,
        *args: object,
        **kwargs: object,
    ) -> httpx.Response:
        loop.call_soon_threadsafe(first_run_event.set)
        return httpx.Response(
            200,
            text="static-body",
            request=httpx.Request(method, url),
        )

    scheduler = SchedulerService(repos_factory)

    with (
        patch.object(httpx.AsyncClient, "request", new=fake_async_request),
        patch.object(httpx.Client, "request", new=fake_sync_request),
    ):
        await scheduler.start()
        try:
            scheduler.sync_connection(conn)

            # Wait for the real 1-second interval job to fire
            await asyncio.wait_for(first_run_event.wait(), timeout=3.5)
            await asyncio.sleep(0.2)

            runs = await repos.runs.list_for_connection(conn.id)
            assert len(runs) >= 1

            # Disable via sync_connection and remove_connection; ensure no more runs fire
            disabled = await repos.connections.update(
                conn.id, ConnectionUpdate(enabled=False)
            )
            assert disabled is not None
            scheduler.sync_connection(disabled)
            scheduler.remove_connection(conn.id)

            await asyncio.sleep(0.2)
            count_after_stop = len(await repos.runs.list_for_connection(conn.id))
            await asyncio.sleep(1.5)
            assert len(await repos.runs.list_for_connection(conn.id)) == count_after_stop
        finally:
            scheduler.shutdown()
