"""API integration tests using FastAPI TestClient + MemoryRepositoryBundle."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.api.deps import get_repos
from app.main import app
from app.repositories.memory import MemoryRepositoryBundle


def _make_client() -> TestClient:
    bundle = MemoryRepositoryBundle()

    async def _override_repos():
        yield bundle

    app.dependency_overrides[get_repos] = _override_repos
    return TestClient(app)


def test_api_end_to_end_crud_masking_and_run() -> None:
    client = _make_client()
    try:
        # Health
        assert client.get("/api/v1/health").json() == {"status": "ok"}

        # 1. Create LLM Provider (verify api_key is masked)
        p_resp = client.post(
            "/api/v1/llm-providers",
            json={
                "name": "Local Ollama",
                "provider_type": "ollama",
                "model_name": "qwen2.5:7b",
                "api_key": "super-secret",
                "is_default": True,
            },
        )
        assert p_resp.status_code == 201
        provider = p_resp.json()
        assert provider["api_key"] == "***"

        # 2. Create Schema
        s_resp = client.post(
            "/api/v1/schemas",
            json={
                "name": "Simple",
                "json_schema": {
                    "type": "object",
                    "properties": {"title": {"type": "string"}},
                    "required": ["title"],
                },
            },
        )
        assert s_resp.status_code == 201
        schema = s_resp.json()

        # 3. Create Resource (verify Authorization header is masked)
        r_resp = client.post(
            "/api/v1/resources",
            json={
                "name": "Mock Page",
                "url": "http://mock.local/page",
                "headers": {"Authorization": "Bearer secret-token", "Accept": "text/html"},
            },
        )
        assert r_resp.status_code == 201
        resource = r_resp.json()
        assert resource["headers"]["Authorization"] == "***"
        assert resource["headers"]["Accept"] == "text/html"

        # 4. Create Connection
        c_resp = client.post(
            "/api/v1/connections",
            json={
                "name": "Mock Conn",
                "resource_id": resource["id"],
                "schema_id": schema["id"],
                "llm_provider_id": provider["id"],
                "mode": "extractor",
            },
        )
        assert c_resp.status_code == 201
        conn = c_resp.json()

        # 5. Trigger manual run (mock HTTP + LLM)
        mock_http = MagicMock()
        mock_http.text = "<html><h1>API Works</h1></html>"
        mock_http.raise_for_status = MagicMock()

        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(
            content=(
                "```python\n"
                "import re\n"
                "def extract(raw_data: str) -> dict:\n"
                "    m = re.search(r'<h1>(.*?)</h1>', raw_data)\n"
                "    return {'title': m.group(1) if m else ''}\n"
                "```"
            )
        )

        with (
            patch("app.services.pipeline.httpx.Client") as mock_client,
            patch("app.services.pipeline.build_chat_model", return_value=mock_llm),
        ):
            mock_client.return_value.__enter__.return_value.request.return_value = mock_http
            run_resp = client.post(f"/api/v1/connections/{conn['id']}/run")
            assert run_resp.status_code == 200
            run_data = run_resp.json()
            assert run_data["status"] == "healed"
            assert run_data["structured_output"] == {"title": "API Works"}

        # 6. Check /latest, /runs, and /extractor
        latest = client.get(f"/api/v1/connections/{conn['id']}/latest")
        assert latest.status_code == 200
        assert latest.json()["data"] == {"title": "API Works"}

        runs = client.get(f"/api/v1/connections/{conn['id']}/runs")
        assert runs.status_code == 200
        assert len(runs.json()) == 1

        ext = client.get(f"/api/v1/connections/{conn['id']}/extractor")
        assert ext.status_code == 200
        assert ext.json()["version"] == 1
        assert "def extract" in ext.json()["code"]
    finally:
        app.dependency_overrides.clear()
