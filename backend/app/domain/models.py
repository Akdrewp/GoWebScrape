"""Database-agnostic Pydantic domain models and DTOs."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ProviderType(StrEnum):
    OLLAMA = "ollama"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GOOGLE_GENAI = "google_genai"
    OPENAI_COMPATIBLE = "openai_compatible"


class ExtractionMode(StrEnum):
    EXTRACTOR = "extractor"
    LLM = "llm"


class RunStatus(StrEnum):
    UNCHANGED = "unchanged"
    SUCCESS = "success"
    HEALED = "healed"
    FAILED = "failed"


# --- LLM Providers ---
class LLMProviderCreate(BaseModel):
    name: str
    provider_type: ProviderType
    model_name: str
    base_url: str | None = None
    api_key: str | None = None
    temperature: float = 0.0
    timeout_seconds: int = 120
    is_default: bool = False


class LLMProviderUpdate(BaseModel):
    name: str | None = None
    provider_type: ProviderType | None = None
    model_name: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    temperature: float | None = None
    timeout_seconds: int | None = None
    is_default: bool | None = None


class LLMProvider(LLMProviderCreate):
    id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# --- Target Schemas ---
class SchemaCreate(BaseModel):
    name: str
    description: str | None = None
    json_schema: dict[str, Any]


class SchemaUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    json_schema: dict[str, Any] | None = None


class SchemaDef(SchemaCreate):
    id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# --- Resources ---
class ResourceCreate(BaseModel):
    name: str
    url: str
    http_method: str = "GET"
    headers: dict[str, str] = Field(default_factory=dict)


class ResourceUpdate(BaseModel):
    name: str | None = None
    url: str | None = None
    http_method: str | None = None
    headers: dict[str, str] | None = None


class Resource(ResourceCreate):
    id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# --- Connections ---
class ConnectionCreate(BaseModel):
    name: str
    resource_id: UUID
    schema_id: UUID
    llm_provider_id: UUID | None = None
    mode: ExtractionMode = ExtractionMode.EXTRACTOR
    schedule_interval_seconds: int | None = None
    enabled: bool = True


class ConnectionUpdate(BaseModel):
    name: str | None = None
    resource_id: UUID | None = None
    schema_id: UUID | None = None
    llm_provider_id: UUID | None = None
    mode: ExtractionMode | None = None
    schedule_interval_seconds: int | None = None
    enabled: bool | None = None
    last_hash: str | None = None
    last_checked_at: datetime | None = None


class Connection(ConnectionCreate):
    id: UUID = Field(default_factory=uuid4)
    last_hash: str | None = None
    last_checked_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# --- Generated Extractors ---
class ExtractorCreate(BaseModel):
    connection_id: UUID
    code: str


class Extractor(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    connection_id: UUID
    version: int = 1
    code: str
    is_active: bool = True
    created_at: datetime = Field(default_factory=utcnow)


# --- Extraction Runs ---
class ExtractionRunCreate(BaseModel):
    connection_id: UUID
    status: RunStatus
    mode_used: ExtractionMode
    content_hash: str
    structured_output: dict[str, Any] | None = None
    error_message: str | None = None
    duration_ms: int = 0
    llm_called: bool = False


class ExtractionRun(ExtractionRunCreate):
    id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=utcnow)
