"""Full-stack black-box E2E tests against live FastAPI backend, Postgres, Ollama, and test_server."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

API_BASE = "http://127.0.0.1:8000/api/v1"
TEST_SERVER_BASE = "http://127.0.0.1:8001"
LLM_TIMEOUT = 180.0


def _require_live_services() -> None:
    """Skip E2E tests cleanly if the live backend or test_server is not running."""
    try:
        r_api = httpx.get(f"{API_BASE}/llm-providers", timeout=5.0)
        r_api.raise_for_status()
    except Exception as exc:
        pytest.skip(f"Live backend API at {API_BASE} not reachable: {exc}")

    try:
        r_srv = httpx.get(f"{TEST_SERVER_BASE}/products", timeout=5.0)
        r_srv.raise_for_status()
    except Exception as exc:
        pytest.skip(f"Live test_server at {TEST_SERVER_BASE} not reachable: {exc}")


def _ensure_ollama_provider(client: httpx.Client) -> tuple[str, bool]:
    """Return (provider_id, created_by_test) for an Ollama qwen2.5:7b provider."""
    resp = client.get("/llm-providers")
    resp.raise_for_status()
    for p in resp.json():
        if p.get("provider_type") == "ollama" and p.get("model_name") == "qwen2.5:7b":
            return p["id"], False

    created = client.post(
        "/llm-providers",
        json={
            "name": "E2E Ollama qwen2.5:7b",
            "provider_type": "ollama",
            "model_name": "qwen2.5:7b",
            "base_url": "http://127.0.0.1:11434",
            "temperature": 0.0,
            "timeout_seconds": 120,
            "is_default": False,
        },
    )
    created.raise_for_status()
    return created.json()["id"], True


def _safe_delete(client: httpx.Client, path: str) -> None:
    try:
        client.delete(path)
    except Exception:
        pass


@pytest.mark.e2e
def test_e2e_extractor_mode_lifecycle() -> None:
    """Test cold start -> unchanged -> content change (0-LLM) -> layout drift (self-heal)."""
    _require_live_services()

    with httpx.Client(base_url=API_BASE, timeout=LLM_TIMEOUT) as api, httpx.Client(
        base_url=TEST_SERVER_BASE, timeout=15.0
    ) as target:
        provider_id, created_provider = _ensure_ollama_provider(api)
        schema_id: str | None = None
        resource_id: str | None = None
        connection_id: str | None = None

        try:
            # Create target schema for /products
            schema_resp = api.post(
                "/schemas",
                json={
                    "name": "E2E Product Catalog",
                    "description": "Catalog of products with prices and stock status",
                    "json_schema": {
                        "type": "object",
                        "properties": {
                            "store_name": {
                                "type": "string",
                                "description": "Name of the store",
                            },
                            "products": {
                                "type": "array",
                                "description": "List of products in the catalog",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "name": {"type": "string"},
                                        "price": {
                                            "type": "number",
                                            "description": "Numeric price without currency symbol",
                                        },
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
            schema_resp.raise_for_status()
            schema_id = schema_resp.json()["id"]

            # Create resource pointing to test_server /products
            res_resp = api.post(
                "/resources",
                json={
                    "name": "E2E Products Page",
                    "url": f"{TEST_SERVER_BASE}/products",
                    "http_method": "GET",
                },
            )
            res_resp.raise_for_status()
            resource_id = res_resp.json()["id"]

            # Create extractor-mode connection
            conn_resp = api.post(
                "/connections",
                json={
                    "name": "E2E Products Extractor",
                    "resource_id": resource_id,
                    "schema_id": schema_id,
                    "llm_provider_id": provider_id,
                    "mode": "extractor",
                    "enabled": True,
                },
            )
            conn_resp.raise_for_status()
            connection_id = conn_resp.json()["id"]

            # 1. Cold start -> healed, llm_called=True
            run1 = api.post(f"/connections/{connection_id}/run")
            run1.raise_for_status()
            r1: dict[str, Any] = run1.json()
            assert r1["status"] == "healed"
            assert r1["llm_called"] is True
            assert r1["structured_output"] is not None
            initial_prices = {
                p["name"]: p["price"] for p in r1["structured_output"]["products"]
            }
            assert len(initial_prices) == 3

            # 2. Unchanged -> unchanged, llm_called=False
            run2 = api.post(f"/connections/{connection_id}/run")
            run2.raise_for_status()
            r2 = run2.json()
            assert r2["status"] == "unchanged"
            assert r2["llm_called"] is False

            # 3. Content change (same layout) -> success, llm_called=False, updated prices
            cc = target.post("/products/change-content")
            cc.raise_for_status()

            run3 = api.post(f"/connections/{connection_id}/run")
            run3.raise_for_status()
            r3 = run3.json()
            assert r3["status"] == "success"
            assert r3["llm_called"] is False
            updated_prices = {
                p["name"]: p["price"] for p in r3["structured_output"]["products"]
            }
            assert updated_prices != initial_prices
            for name, old_price in initial_prices.items():
                assert updated_prices[name] == pytest.approx(old_price + 5.0, abs=0.01)

            # 4. Layout change -> healed, llm_called=True, extractor version == 2
            cl = target.post("/products/change-layout")
            cl.raise_for_status()

            run4 = api.post(f"/connections/{connection_id}/run")
            run4.raise_for_status()
            r4 = run4.json()
            assert r4["status"] == "healed"
            assert r4["llm_called"] is True
            assert r4["structured_output"] is not None

            # 5. Verify /extractor, /latest, /runs
            ext_resp = api.get(f"/connections/{connection_id}/extractor")
            ext_resp.raise_for_status()
            ext = ext_resp.json()
            assert ext["version"] == 2
            assert ext["is_active"] is True
            assert '"format"' in ext["code"]

            latest_resp = api.get(f"/connections/{connection_id}/latest")
            latest_resp.raise_for_status()
            latest = latest_resp.json()
            assert latest["run_id"] == r4["id"]
            assert latest["data"] == r4["structured_output"]

            runs_resp = api.get(f"/connections/{connection_id}/runs")
            runs_resp.raise_for_status()
            runs = runs_resp.json()
            assert len(runs) >= 4
        finally:
            if connection_id:
                _safe_delete(api, f"/connections/{connection_id}")
            if resource_id:
                _safe_delete(api, f"/resources/{resource_id}")
            if schema_id:
                _safe_delete(api, f"/schemas/{schema_id}")
            if created_provider:
                _safe_delete(api, f"/llm-providers/{provider_id}")


@pytest.mark.e2e
def test_e2e_extractor_large_json_api() -> None:
    """Test extractor mode on a real-world large JSON API (Remotive jobs)."""
    try:
        r_api = httpx.get(f"{API_BASE}/llm-providers", timeout=5.0)
        r_api.raise_for_status()
    except Exception as exc:
        pytest.skip(f"Live backend API at {API_BASE} not reachable: {exc}")

    with httpx.Client(base_url=API_BASE, timeout=LLM_TIMEOUT) as api:
        provider_id, created_provider = _ensure_ollama_provider(api)
        schema_id: str | None = None
        resource_id: str | None = None
        connection_id: str | None = None

        try:
            schema_resp = api.post(
                "/schemas",
                json={
                    "name": "E2E JobBoardListings",
                    "description": "Job postings from a public JSON job board API",
                    "json_schema": {
                        "title": "JobBoardListings",
                        "type": "object",
                        "properties": {
                            "source": {"type": "string"},
                            "jobs": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "title": {"type": "string"},
                                        "company": {"type": "string"},
                                        "url": {"type": "string"},
                                    },
                                    "required": ["title", "company", "url"],
                                },
                            },
                        },
                        "required": ["source", "jobs"],
                    },
                },
            )
            schema_resp.raise_for_status()
            schema_id = schema_resp.json()["id"]

            res_resp = api.post(
                "/resources",
                json={
                    "name": "E2E Remotive Jobs",
                    "url": "https://remotive.com/api/remote-jobs?category=software-dev&limit=5",
                    "http_method": "GET",
                },
            )
            res_resp.raise_for_status()
            resource_id = res_resp.json()["id"]

            conn_resp = api.post(
                "/connections",
                json={
                    "name": "E2E Remotive Extractor",
                    "resource_id": resource_id,
                    "schema_id": schema_id,
                    "llm_provider_id": provider_id,
                    "mode": "extractor",
                    "enabled": True,
                },
            )
            conn_resp.raise_for_status()
            connection_id = conn_resp.json()["id"]

            # 1. Cold start -> healed, llm_called=True, parses real jobs
            r1 = api.post(f"/connections/{connection_id}/run").json()
            assert r1["status"] == "healed", r1
            assert r1["llm_called"] is True
            assert len(r1["structured_output"]["jobs"]) >= 1

            # 2. Force run -> uses cached JSON extractor with 0 LLM calls
            r2 = api.post(f"/connections/{connection_id}/run?force=true").json()
            assert r2["status"] == "success", r2
            assert r2["llm_called"] is False
            assert len(r2["structured_output"]["jobs"]) == len(r1["structured_output"]["jobs"])
        finally:
            if connection_id:
                _safe_delete(api, f"/connections/{connection_id}")
            if resource_id:
                _safe_delete(api, f"/resources/{resource_id}")
            if schema_id:
                _safe_delete(api, f"/schemas/{schema_id}")
            if created_provider:
                _safe_delete(api, f"/llm-providers/{provider_id}")


@pytest.mark.e2e
def test_e2e_llm_mode_lifecycle() -> None:
    """Test direct LLM mode: initial run -> unchanged -> updated payload."""
    _require_live_services()

    with httpx.Client(base_url=API_BASE, timeout=LLM_TIMEOUT) as api, httpx.Client(
        base_url=TEST_SERVER_BASE, timeout=15.0
    ) as target:
        provider_id, created_provider = _ensure_ollama_provider(api)
        schema_id: str | None = None
        resource_id: str | None = None
        connection_id: str | None = None

        try:
            schema_resp = api.post(
                "/schemas",
                json={
                    "name": "E2E Status Schema",
                    "description": "Service status page summary",
                    "json_schema": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "status": {"type": "string"},
                            "announcements": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                        "required": ["title", "status", "announcements"],
                    },
                },
            )
            schema_resp.raise_for_status()
            schema_id = schema_resp.json()["id"]

            res_resp = api.post(
                "/resources",
                json={
                    "name": "E2E Status Resource",
                    "url": f"{TEST_SERVER_BASE}/resource",
                    "http_method": "GET",
                },
            )
            res_resp.raise_for_status()
            resource_id = res_resp.json()["id"]

            conn_resp = api.post(
                "/connections",
                json={
                    "name": "E2E Status LLM",
                    "resource_id": resource_id,
                    "schema_id": schema_id,
                    "llm_provider_id": provider_id,
                    "mode": "llm",
                    "enabled": True,
                },
            )
            conn_resp.raise_for_status()
            connection_id = conn_resp.json()["id"]

            # 1. Initial run -> success, llm_called=True
            run1 = api.post(f"/connections/{connection_id}/run")
            run1.raise_for_status()
            r1 = run1.json()
            assert r1["status"] == "success"
            assert r1["llm_called"] is True
            assert r1["structured_output"] is not None
            assert "title" in r1["structured_output"]

            # 2. Unchanged -> unchanged, llm_called=False
            run2 = api.post(f"/connections/{connection_id}/run")
            run2.raise_for_status()
            r2 = run2.json()
            assert r2["status"] == "unchanged"
            assert r2["llm_called"] is False

            # 3. Update payload on test_server -> success, reflects updated payload
            updated_payload = {
                "title": "Acme Status Page (Updated)",
                "status": "degraded",
                "announcements": ["Investigating elevated API latency."],
            }
            upd = target.post("/resource", json=updated_payload)
            upd.raise_for_status()

            run3 = api.post(f"/connections/{connection_id}/run")
            run3.raise_for_status()
            r3 = run3.json()
            assert r3["status"] == "success"
            assert r3["llm_called"] is True
            assert r3["structured_output"]["status"].lower() == "degraded"
            assert "Updated" in r3["structured_output"]["title"]
        finally:
            if connection_id:
                _safe_delete(api, f"/connections/{connection_id}")
            if resource_id:
                _safe_delete(api, f"/resources/{resource_id}")
            if schema_id:
                _safe_delete(api, f"/schemas/{schema_id}")
            if created_provider:
                _safe_delete(api, f"/llm-providers/{provider_id}")


@pytest.mark.e2e
def test_e2e_extractor_large_json_api() -> None:
    """Test extractor mode on a real-world large JSON API (Remotive jobs)."""
    try:
        r_api = httpx.get(f"{API_BASE}/llm-providers", timeout=5.0)
        r_api.raise_for_status()
    except Exception as exc:
        pytest.skip(f"Live backend API at {API_BASE} not reachable: {exc}")

    with httpx.Client(base_url=API_BASE, timeout=LLM_TIMEOUT) as api:
        provider_id, created_provider = _ensure_ollama_provider(api)
        schema_id: str | None = None
        resource_id: str | None = None
        connection_id: str | None = None

        try:
            schema_resp = api.post(
                "/schemas",
                json={
                    "name": "E2E JobBoardListings",
                    "description": "Job postings from a public JSON job board API",
                    "json_schema": {
                        "title": "JobBoardListings",
                        "type": "object",
                        "properties": {
                            "source": {"type": "string"},
                            "jobs": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "title": {"type": "string"},
                                        "company": {"type": "string"},
                                        "url": {"type": "string"},
                                    },
                                    "required": ["title", "company", "url"],
                                },
                            },
                        },
                        "required": ["source", "jobs"],
                    },
                },
            )
            schema_resp.raise_for_status()
            schema_id = schema_resp.json()["id"]

            res_resp = api.post(
                "/resources",
                json={
                    "name": "E2E Remotive Jobs",
                    "url": "https://remotive.com/api/remote-jobs?category=software-dev&limit=5",
                    "http_method": "GET",
                },
            )
            res_resp.raise_for_status()
            resource_id = res_resp.json()["id"]

            conn_resp = api.post(
                "/connections",
                json={
                    "name": "E2E Remotive Extractor",
                    "resource_id": resource_id,
                    "schema_id": schema_id,
                    "llm_provider_id": provider_id,
                    "mode": "extractor",
                    "enabled": True,
                },
            )
            conn_resp.raise_for_status()
            connection_id = conn_resp.json()["id"]

            # 1. Cold start -> healed, llm_called=True, parses real jobs
            r1 = api.post(f"/connections/{connection_id}/run").json()
            assert r1["status"] == "healed", r1
            assert r1["llm_called"] is True
            assert len(r1["structured_output"]["jobs"]) >= 1

            # 2. Force run -> uses cached JSON extractor with 0 LLM calls
            r2 = api.post(f"/connections/{connection_id}/run?force=true").json()
            assert r2["status"] == "success", r2
            assert r2["llm_called"] is False
            assert len(r2["structured_output"]["jobs"]) == len(r1["structured_output"]["jobs"])
        finally:
            if connection_id:
                _safe_delete(api, f"/connections/{connection_id}")
            if resource_id:
                _safe_delete(api, f"/resources/{resource_id}")
            if schema_id:
                _safe_delete(api, f"/schemas/{schema_id}")
            if created_provider:
                _safe_delete(api, f"/llm-providers/{provider_id}")
