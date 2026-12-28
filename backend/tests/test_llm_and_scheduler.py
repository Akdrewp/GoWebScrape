"""Unit tests for LLM factory kwargs and SchedulerService job syncing."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.domain.models import Connection, ExtractionMode, LLMProvider, ProviderType
from app.services.llm import build_chat_model


def test_build_chat_model_ollama_kwargs() -> None:
    provider = LLMProvider(
        name="Local",
        provider_type=ProviderType.OLLAMA,
        model_name="qwen2.5:7b",
        base_url="http://127.0.0.1:11434",
        temperature=0.1,
        timeout_seconds=90,
    )
    with patch("app.services.llm.init_chat_model") as mock_init:
        build_chat_model(provider)
        mock_init.assert_called_once_with(
            "ollama:qwen2.5:7b",
            temperature=0.1,
            base_url="http://127.0.0.1:11434",
            client_kwargs={"timeout": 90},
        )


def test_build_chat_model_openai_compatible_kwargs() -> None:
    provider = LLMProvider(
        name="vLLM",
        provider_type=ProviderType.OPENAI_COMPATIBLE,
        model_name="llama3",
        base_url="http://127.0.0.1:8080/v1",
        api_key=None,
        timeout_seconds=60,
    )
    with patch("app.services.llm.init_chat_model") as mock_init:
        build_chat_model(provider)
        mock_init.assert_called_once_with(
            "openai:llama3",
            temperature=0.0,
            base_url="http://127.0.0.1:8080/v1",
            api_key="local",
            timeout=60,
            max_retries=1,
        )


def test_scheduler_sync_add_update_and_remove() -> None:
    from app.services.scheduler import SchedulerService

    async def dummy_factory():
        yield MagicMock()

    svc = SchedulerService(dummy_factory)
    svc._scheduler = MagicMock()
    svc._scheduler.get_job.return_value = MagicMock()

    conn = Connection(
        name="Test",
        resource_id=uuid4(),
        schema_id=uuid4(),
        mode=ExtractionMode.EXTRACTOR,
        schedule_interval_seconds=120,
        enabled=True,
    )

    # Enabled with interval -> adds job
    svc.sync_connection(conn)
    svc._scheduler.add_job.assert_called_once()
    assert svc._scheduler.add_job.call_args.kwargs["seconds"] == 120

    # Disabled -> removes job
    disabled = conn.model_copy(update={"enabled": False})
    svc.sync_connection(disabled)
    svc._scheduler.remove_job.assert_called_once_with(str(conn.id))
