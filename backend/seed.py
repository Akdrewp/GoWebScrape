"""Idempotent seed script to populate sample LLM provider, schemas, resources, and connections."""

from __future__ import annotations

import os
import httpx

API_BASE = os.getenv("API_BASE", "http://127.0.0.1:8000/api/v1")


def get_or_create(client: httpx.Client, path: str, payload: dict) -> dict:
    existing = client.get(path).json()
    for item in existing:
        if item.get("name") == payload["name"]:
            print(f"  [exists] {path} -> {payload['name']}")
            return item
    resp = client.post(path, json=payload)
    resp.raise_for_status()
    print(f"  [created] {path} -> {payload['name']}")
    return resp.json()


def main() -> None:
    print(f"Seeding {API_BASE} ...")
    with httpx.Client(base_url=API_BASE, timeout=15) as c:
        c.get("/health").raise_for_status()

        # 1. LLM Provider
        get_or_create(
            c,
            "/llm-providers",
            {
                "name": "Local Ollama",
                "provider_type": "ollama",
                "model_name": "qwen2.5:7b",
                "temperature": 0,
                "timeout_seconds": 120,
                "is_default": True,
            },
        )

        # 2. Schemas
        s_news = get_or_create(
            c,
            "/schemas",
            {
                "name": "NewsFeedSummary",
                "description": "Top headlines and summaries from a news RSS feed",
                "json_schema": {
                    "title": "NewsFeedSummary",
                    "type": "object",
                    "properties": {
                        "feed_title": {"type": "string", "description": "Title of the news feed"},
                        "top_stories": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "headline": {"type": "string"},
                                    "summary": {"type": "string"},
                                },
                                "required": ["headline", "summary"],
                            },
                        },
                    },
                    "required": ["feed_title", "top_stories"],
                },
            },
        )

        s_web = get_or_create(
            c,
            "/schemas",
            {
                "name": "WebpageSummary",
                "description": "Basic title and paragraph from a simple webpage",
                "json_schema": {
                    "title": "WebpageSummary",
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                    },
                    "required": ["title", "description"],
                },
            },
        )

        s_prod = get_or_create(
            c,
            "/schemas",
            {
                "name": "ProductCatalog",
                "description": "Products from the local FastAPI test server",
                "json_schema": {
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
                },
            },
        )

        # 3. Resources
        r_bbc = get_or_create(
            c, "/resources", {"name": "BBC News RSS", "url": "https://feeds.bbci.co.uk/news/rss.xml"}
        )
        r_ex = get_or_create(
            c, "/resources", {"name": "Example.com", "url": "https://example.com"}
        )
        r_prod = get_or_create(
            c,
            "/resources",
            {"name": "Local Products (port 8001)", "url": "http://127.0.0.1:8001/products"},
        )

        # 4. Connections
        get_or_create(
            c,
            "/connections",
            {
                "name": "BBC News Feed",
                "resource_id": r_bbc["id"],
                "schema_id": s_news["id"],
                "mode": "llm",
            },
        )
        get_or_create(
            c,
            "/connections",
            {
                "name": "Example.com Monitor",
                "resource_id": r_ex["id"],
                "schema_id": s_web["id"],
                "mode": "extractor",
            },
        )
        get_or_create(
            c,
            "/connections",
            {
                "name": "Local Products Catalog",
                "resource_id": r_prod["id"],
                "schema_id": s_prod["id"],
                "mode": "extractor",
            },
        )

    print("Done!")


if __name__ == "__main__":
    main()
