"""LLM backbone factory and connectivity test helper."""

from __future__ import annotations

import asyncio
from typing import Any

from langchain.chat_models import init_chat_model

from app.domain.models import LLMProvider, ProviderType


def build_chat_model(provider: LLMProvider):
    """Instantiate a LangChain chat model from a domain LLMProvider."""
    kwargs: dict[str, Any] = {"temperature": provider.temperature}

    if provider.provider_type == ProviderType.OLLAMA:
        model_id = f"ollama:{provider.model_name}"
        if provider.base_url:
            kwargs["base_url"] = provider.base_url
        kwargs["client_kwargs"] = {"timeout": provider.timeout_seconds}
    elif provider.provider_type == ProviderType.OPENAI_COMPATIBLE:
        model_id = f"openai:{provider.model_name}"
        if provider.base_url:
            kwargs["base_url"] = provider.base_url
        kwargs["api_key"] = provider.api_key or "local"
        kwargs["timeout"] = provider.timeout_seconds
        kwargs["max_retries"] = 1
    else:
        model_id = f"{provider.provider_type.value}:{provider.model_name}"
        if provider.base_url:
            kwargs["base_url"] = provider.base_url
        if provider.api_key:
            kwargs["api_key"] = provider.api_key
        kwargs["timeout"] = provider.timeout_seconds
        kwargs["max_retries"] = 1

    return init_chat_model(model_id, **kwargs)


async def test_provider(provider: LLMProvider) -> dict[str, Any]:
    """Send a minimal ping prompt to verify the LLM provider is reachable."""
    def _ping() -> str:
        llm = build_chat_model(provider)
        resp = llm.invoke("Reply with the single word: ok")
        return resp.content if isinstance(resp.content, str) else str(resp.content)

    reply = await asyncio.to_thread(_ping)
    return {"ok": True, "reply": reply.strip()[:100]}
