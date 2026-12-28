"""Application configuration loaded from environment variables / .env."""

from __future__ import annotations

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AI Webscraper"
    storage_backend: Literal["postgres", "memory"] = "postgres"
    queue_backend: Literal["inline", "redis"] = "inline"
    database_url: str = "postgresql+asyncpg://webscraper:webscraper@localhost:5432/webscraper"
    redis_url: str = "redis://localhost:6379/0"
    redis_queue_key: str = "webscraper:jobs"
    cors_origins: list[str] = ["http://localhost:5173"]


settings = Settings()
