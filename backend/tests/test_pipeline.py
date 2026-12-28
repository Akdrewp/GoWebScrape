"""Comprehensive unit tests for all pipeline branches and error paths."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx

from app.domain.models import (
    ConnectionCreate,
    ExtractionMode,
    ExtractorCreate,
    LLMProviderCreate,
    ProviderType,
    ResourceCreate,
    RunStatus,
    SchemaCreate,
)
from app.repositories.memory import MemoryRepositoryBundle
from app.services.pipeline import RunService

SIMPLE_SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string"}},
    "required": ["title"],
}

VALID_EXTRACTOR = (
    "```python\n"
    "import re\n"
    "def extract(raw_data: str) -> dict:\n"
    "    m = re.search(r'<h1>(.*?)</h1>', raw_data)\n"
    "    return {'title': m.group(1) if m else ''}\n"
    "```"
)


async def _seed_connection(repos: MemoryRepositoryBundle, mode: ExtractionMode):
    provider = await repos.llm_providers.create(
        LLMProviderCreate(
            name="Ollama",
            provider_type=ProviderType.OLLAMA,
            model_name="qwen2.5:7b",
            is_default=True,
        )
    )
    schema = await repos.schemas.create(SchemaCreate(name="Simple", json_schema=SIMPLE_SCHEMA))
    resource = await repos.resources.create(
        ResourceCreate(name="Mock", url="http://mock.local/page")
    )
    conn = await repos.connections.create(
        ConnectionCreate(
            name="Mock Conn",
            resource_id=resource.id,
            schema_id=schema.id,
            llm_provider_id=provider.id,
            mode=mode,
        )
    )
    return conn


def _mock_http(text: str, status_error: Exception | None = None):
    mock_resp = MagicMock()
    mock_resp.text = text
    if status_error:
        mock_resp.raise_for_status.side_effect = status_error
    else:
        mock_resp.raise_for_status = MagicMock()
    return mock_resp


def test_extractor_cold_start_cached_unchanged_and_force() -> None:
    async def _run() -> None:
        repos = MemoryRepositoryBundle()
        conn = await _seed_connection(repos, ExtractionMode.EXTRACTOR)
        service = RunService()

        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(content=VALID_EXTRACTOR)

        with (
            patch("app.services.pipeline.httpx.Client") as mock_client,
            patch("app.services.pipeline.build_chat_model", return_value=mock_llm),
        ):
            mock_client.return_value.__enter__.return_value.request.return_value = _mock_http(
                "<html><h1>V1 Title</h1></html>"
            )

            # 1. Cold start -> HEALED, saves extractor v1
            r1 = await service.execute_connection(repos, conn.id)
            assert r1.status == RunStatus.HEALED
            assert r1.llm_called is True
            assert r1.structured_output == {"title": "V1 Title"}
            ext = await repos.extractors.get_active(conn.id)
            assert ext is not None and ext.version == 1

            # 2. Same content -> UNCHANGED
            r2 = await service.execute_connection(repos, conn.id)
            assert r2.status == RunStatus.UNCHANGED
            assert r2.llm_called is False

            # 3. Same content with force=True -> runs cached extractor (0 LLM calls)
            r3 = await service.execute_connection(repos, conn.id, force=True)
            assert r3.status == RunStatus.SUCCESS
            assert r3.llm_called is False
            assert r3.structured_output == {"title": "V1 Title"}

            # 4. Content changes (same layout) -> cached extractor (0 LLM calls)
            mock_client.return_value.__enter__.return_value.request.return_value = _mock_http(
                "<html><h1>V2 Title</h1></html>"
            )
            r4 = await service.execute_connection(repos, conn.id)
            assert r4.status == RunStatus.SUCCESS
            assert r4.llm_called is False
            assert r4.structured_output == {"title": "V2 Title"}
            assert mock_llm.invoke.call_count == 1  # only called on cold start!

    asyncio.run(_run())


def test_extractor_self_heal_with_retry_feedback() -> None:
    async def _run() -> None:
        repos = MemoryRepositoryBundle()
        conn = await _seed_connection(repos, ExtractionMode.EXTRACTOR)
        # Seed a broken extractor that raises RuntimeError
        await repos.extractors.save_new_active(
            ExtractorCreate(
                connection_id=conn.id,
                code="def extract(raw_data: str) -> dict:\n    raise RuntimeError('old layout broken')\n",
            )
        )

        mock_llm = MagicMock()
        # Attempt 1 returns invalid syntax; Attempt 2 returns valid extractor
        mock_llm.invoke.side_effect = [
            MagicMock(content="def extract(raw_data): return {broken"),
            MagicMock(content=VALID_EXTRACTOR),
        ]

        service = RunService()
        with (
            patch("app.services.pipeline.httpx.Client") as mock_client,
            patch("app.services.pipeline.build_chat_model", return_value=mock_llm),
        ):
            mock_client.return_value.__enter__.return_value.request.return_value = _mock_http(
                "<html><h1>Healed!</h1></html>"
            )
            run = await service.execute_connection(repos, conn.id)
            assert run.status == RunStatus.HEALED
            assert run.llm_called is True
            assert run.structured_output == {"title": "Healed!"}
            assert mock_llm.invoke.call_count == 2
            # Second prompt should include the SyntaxError feedback
            second_prompt = mock_llm.invoke.call_args_list[1].args[0]
            assert "SyntaxError" in second_prompt
            assert (await repos.extractors.get_active(conn.id)).version == 2

    asyncio.run(_run())


def test_extractor_exhausted_retries_preserves_state() -> None:
    async def _run() -> None:
        repos = MemoryRepositoryBundle()
        conn = await _seed_connection(repos, ExtractionMode.EXTRACTOR)
        e1 = await repos.extractors.save_new_active(
            ExtractorCreate(connection_id=conn.id, code="def extract(r): return {}")
        )

        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(content="not valid python!!!")

        service = RunService()
        with (
            patch("app.services.pipeline.httpx.Client") as mock_client,
            patch("app.services.pipeline.build_chat_model", return_value=mock_llm),
        ):
            mock_client.return_value.__enter__.return_value.request.return_value = _mock_http(
                "<html><h1>Data</h1></html>"
            )
            run = await service.execute_connection(repos, conn.id)
            assert run.status == RunStatus.FAILED
            assert run.error_message and "Failed to generate a valid extractor" in run.error_message
            assert mock_llm.invoke.call_count == 3
            # Previous active extractor and last_hash must NOT be overwritten
            assert (await repos.extractors.get_active(conn.id)).id == e1.id
            assert (await repos.connections.get(conn.id)).last_hash is None

    asyncio.run(_run())


def test_llm_mode_cdata_preclean_and_http_error() -> None:
    async def _run() -> None:
        repos = MemoryRepositoryBundle()
        conn = await _seed_connection(repos, ExtractionMode.LLM)

        structured_mock = MagicMock()
        structured_mock.invoke.return_value = {"title": "Breaking News"}
        mock_llm = MagicMock()
        mock_llm.with_structured_output.return_value = structured_mock

        service = RunService()
        with (
            patch("app.services.pipeline.httpx.Client") as mock_client,
            patch("app.services.pipeline.build_chat_model", return_value=mock_llm),
        ):
            mock_client.return_value.__enter__.return_value.request.return_value = _mock_http(
                "<rss><script>bad()</script><title><![CDATA[Breaking News]]></title></rss>"
            )
            r1 = await service.execute_connection(repos, conn.id)
            assert r1.status == RunStatus.SUCCESS
            assert r1.llm_called is True
            assert r1.structured_output == {"title": "Breaking News"}
            sent_prompt = structured_mock.invoke.call_args.args[0]
            assert "Breaking News" in sent_prompt
            assert "bad()" not in sent_prompt

            # Simulate HTTP 500 error -> records FAILED without corrupting last_hash
            prev_hash = (await repos.connections.get(conn.id)).last_hash
            mock_client.return_value.__enter__.return_value.request.return_value = _mock_http(
                "", status_error=httpx.HTTPStatusError("500", request=MagicMock(), response=MagicMock())
            )
            r2 = await service.execute_connection(repos, conn.id)
            assert r2.status == RunStatus.FAILED
            assert r2.error_message and "HTTPStatusError" in r2.error_message
            assert (await repos.connections.get(conn.id)).last_hash == prev_hash

    asyncio.run(_run())


def test_missing_connection_raises() -> None:
    async def _run() -> None:
        repos = MemoryRepositoryBundle()
        service = RunService()
        try:
            await service.execute_connection(repos, uuid4())
            assert False, "Expected ValueError"
        except ValueError as exc:
            assert "Connection not found" in str(exc)

    asyncio.run(_run())
