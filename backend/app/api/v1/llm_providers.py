"""REST API router for LLM Providers."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_repos
from app.domain.models import LLMProvider, LLMProviderCreate, LLMProviderUpdate
from app.repositories.base import RepositoryBundle
from app.services.llm import test_provider

router = APIRouter(prefix="/llm-providers", tags=["llm-providers"])


def _mask_provider(provider: LLMProvider) -> LLMProvider:
    if provider.api_key:
        return provider.model_copy(update={"api_key": "***"})
    return provider


@router.get("", response_model=list[LLMProvider])
async def list_providers(repos: RepositoryBundle = Depends(get_repos)) -> list[LLMProvider]:
    return [_mask_provider(p) for p in await repos.llm_providers.list()]


@router.post("", response_model=LLMProvider, status_code=status.HTTP_201_CREATED)
async def create_provider(
    data: LLMProviderCreate,
    repos: RepositoryBundle = Depends(get_repos),
) -> LLMProvider:
    created = await repos.llm_providers.create(data)
    return _mask_provider(created)


@router.get("/{provider_id}", response_model=LLMProvider)
async def get_provider(
    provider_id: UUID,
    repos: RepositoryBundle = Depends(get_repos),
) -> LLMProvider:
    provider = await repos.llm_providers.get(provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="LLM provider not found")
    return _mask_provider(provider)


@router.put("/{provider_id}", response_model=LLMProvider)
async def update_provider(
    provider_id: UUID,
    data: LLMProviderUpdate,
    repos: RepositoryBundle = Depends(get_repos),
) -> LLMProvider:
    updated = await repos.llm_providers.update(provider_id, data)
    if not updated:
        raise HTTPException(status_code=404, detail="LLM provider not found")
    return _mask_provider(updated)


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(
    provider_id: UUID,
    repos: RepositoryBundle = Depends(get_repos),
) -> None:
    if not await repos.llm_providers.delete(provider_id):
        raise HTTPException(status_code=404, detail="LLM provider not found")


@router.post("/{provider_id}/test")
async def test_llm_provider(
    provider_id: UUID,
    repos: RepositoryBundle = Depends(get_repos),
) -> dict:
    provider = await repos.llm_providers.get(provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="LLM provider not found")
    try:
        return await test_provider(provider)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Provider test failed: {exc}") from exc
