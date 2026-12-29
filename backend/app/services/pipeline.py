"""LangGraph extraction pipeline and DB-agnostic RunService."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from typing import Any, Literal, TypedDict
from uuid import UUID

import httpx
from langgraph.graph import END, START, StateGraph

from app.domain.models import (
    ConnectionUpdate,
    ExtractionMode,
    ExtractionRun,
    ExtractionRunCreate,
    ExtractorCreate,
    LLMProvider,
    RunStatus,
    utcnow,
)
from app.repositories.base import RepositoryBundle
from app.services.diagnostics import log_extractor_failure
from app.services.extractor import run_declarative_extractor
from app.services.llm import build_chat_model
from app.services.validator import validate_against_schema

logger = logging.getLogger("pipeline")


class PipelineState(TypedDict):
    url: str
    http_method: str
    headers: dict[str, str]
    mode: ExtractionMode
    force: bool
    schema: dict[str, Any]
    provider: LLMProvider
    previous_hash: str | None
    cached_extractor_code: str | None
    raw_data: str
    transformed_data: str
    content_hash: str
    changed: bool
    extractor_ok: bool
    extractor_error: str | None
    generated_extractor_code: str | None
    llm_called: bool
    status: RunStatus
    structured_response: dict[str, Any] | None


def _compact_json_sample(obj: Any, max_list: int = 2, max_str: int = 120) -> Any:
    """Shrink large JSON payloads into a small, structurally complete sample for the LLM."""
    if isinstance(obj, dict):
        return {k: _compact_json_sample(v, max_list, max_str) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_compact_json_sample(item, max_list, max_str) for item in obj[:max_list]]
    if isinstance(obj, str) and len(obj) > max_str:
        return obj[:max_str] + "..."
    return obj


def _prepare_sample(raw_data: str, max_chars: int = 6_000) -> str:
    stripped = raw_data.strip()
    if stripped.startswith(("{", "[")):
        try:
            parsed = json.loads(stripped)
            compacted = _compact_json_sample(parsed)
            return json.dumps(compacted, indent=2)[:max_chars]
        except Exception:
            pass
    return raw_data[:max_chars]


def _strip_json_fences(text: str) -> str:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*\n(.*?)```", text, flags=re.S | re.I)
    if fenced:
        return fenced.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1].strip()
    return text


def _run_spec_json(
    spec_json: str, raw_data: str, target_schema: dict[str, Any] | None = None
) -> dict[str, Any]:
    spec = json.loads(spec_json)
    return run_declarative_extractor(spec, raw_data, target_schema=target_schema)


def fetch_resource(state: PipelineState) -> dict:
    headers = {"User-Agent": "ai-webscraper/0.1", **state["headers"]}
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        resp = client.request(state["http_method"], state["url"], headers=headers)
        resp.raise_for_status()
        return {"raw_data": resp.text}


def preclean_and_hash(state: PipelineState) -> dict:
    text = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r" \1 ", state["raw_data"], flags=re.S)
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    hash_source = state["raw_data"] if state["mode"] == ExtractionMode.EXTRACTOR else text
    content_hash = hashlib.sha256(hash_source.encode("utf-8")).hexdigest()
    changed = state["force"] or (content_hash != state.get("previous_hash"))
    return {
        "transformed_data": text,
        "content_hash": content_hash,
        "changed": changed,
        "status": RunStatus.UNCHANGED if not changed else RunStatus.SUCCESS,
        "llm_called": False,
    }


def route_on_change(state: PipelineState) -> Literal["run_extractor", "llm_extract", "__end__"]:
    if not state["changed"]:
        return END
    return "run_extractor" if state["mode"] == ExtractionMode.EXTRACTOR else "llm_extract"


def run_extractor(state: PipelineState) -> dict:
    spec_json = state.get("cached_extractor_code")
    if not spec_json:
        return {"extractor_ok": False, "extractor_error": "No cached extractor yet"}
    try:
        result = _run_spec_json(spec_json, state["raw_data"], target_schema=state["schema"])
        errors = validate_against_schema(result, state["schema"])
        if errors:
            return {"extractor_ok": False, "extractor_error": "; ".join(errors)}
        return {
            "extractor_ok": True,
            "extractor_error": None,
            "structured_response": result,
            "status": RunStatus.SUCCESS,
            "llm_called": False,
        }
    except Exception as exc:
        return {"extractor_ok": False, "extractor_error": f"{type(exc).__name__}: {exc}"}


def route_after_extractor(state: PipelineState) -> Literal["generate_extractor", "__end__"]:
    return END if state["extractor_ok"] else "generate_extractor"


def generate_extractor(state: PipelineState) -> dict:
    max_attempts = 3
    schema_json = json.dumps(state["schema"], indent=2)

    last_error = state.get("extractor_error")
    last_spec = ""

    for attempt in range(1, max_attempts + 1):
        provider = state["provider"]
        if attempt > 1 and provider.temperature == 0:
            provider = provider.model_copy(update={"temperature": 0.2})
        llm = build_chat_model(provider)

        feedback = ""
        if last_error:
            feedback = f"\nPrevious attempt failed with error: {last_error}\n"
            if "expected boolean, got str" in last_error:
                feedback += 'HINT: Add `"transform": "to_bool"` to boolean fields extracted from text.\n'
            if "expected number, got str" in last_error or "expected integer, got str" in last_error:
                feedback += 'HINT: Add `"transform": "to_float"` or `"to_int"` to numeric fields extracted from text.\n'
            if last_spec:
                feedback += f"Previous broken extractor spec:\n{last_spec}\nFix the spec above.\n"

        sample = _prepare_sample(state["raw_data"])
        is_json = state["raw_data"].lstrip().startswith(("{", "["))
        format_example = (
            'Example JSON extractor spec:\n'
            '{\n'
            '  "format": "json",\n'
            '  "fields": {\n'
            '    "source": {"const": "Remotive"},\n'
            '    "jobs": {\n'
            '      "path": "jobs",\n'
            '      "each": {\n'
            '        "title": {"path": "title"},\n'
            '        "company": {"path": "company_name"},\n'
            '        "url": {"path": "url"},\n'
            '        "description": {"path": "description", "transform": "strip_html"}\n'
            '      }\n'
            '    }\n'
            '  }\n'
            '}\n'
            if is_json
            else (
                'Example HTML extractor spec:\n'
                '{\n'
                '  "format": "html",\n'
                '  "fields": {\n'
                '    "store_name": {"selector": "h1#store"},\n'
                '    "products": {\n'
                '      "selector": "div.product",\n'
                '      "each": {\n'
                '        "name": {"selector": ".name"},\n'
                '        "price": {"selector": ".price", "transform": "to_float"},\n'
                '        "in_stock": {"selector": ".stock", "transform": "to_bool"}\n'
                '      }\n'
                '    }\n'
                '  }\n'
                '}\n'
            )
        )

        prompt = (
            "Write a declarative JSON extractor spec (NOT Python code) that maps the Sample Raw Resource "
            "into the Target JSON Schema.\n"
            "Return ONLY a single valid JSON object (inside ```json ... ```), with no explanation.\n"
            "Supported rule keys: `path` (dot-path for JSON), `selector` (CSS selector for HTML/XML), "
            "`attr` (optional HTML attribute like `href`), `const` (static string when not in source), "
            "`equals` / `contains` / `not_contains` (explicit boolean match), "
            "`each` (nested field map for arrays), `all: true` (array of primitives), and optional `transform` "
            "(`trim`, `strip_html`, `to_float`, `to_int`, `to_bool`).\n"
            f"{format_example}"
            f"{feedback}\n"
            f"Target JSON Schema:\n{schema_json}\n\n"
            f"Sample Raw Resource:\n{sample}"
        )

        response = llm.invoke(prompt)
        raw_content = response.content if isinstance(response.content, str) else str(response.content)
        usage = getattr(response, "usage_metadata", None) or {}
        meta = getattr(response, "response_metadata", None) or {}
        prompt_tokens = usage.get("input_tokens")
        completion_tokens = usage.get("output_tokens")
        finish_reason = meta.get("finish_reason")
        spec_str = _strip_json_fences(raw_content)

        try:
            spec = json.loads(spec_str)
            result = run_declarative_extractor(spec, state["raw_data"], target_schema=state["schema"])
            errors = validate_against_schema(result, state["schema"])
            if errors:
                raise ValueError(
                    f"Schema validation failed: {'; '.join(errors)}. "
                    f"Actual output was: {json.dumps(result)[:500]}"
                )
            pretty_spec = json.dumps(spec, indent=2)
            return {
                "extractor_ok": True,
                "extractor_error": None,
                "generated_extractor_code": pretty_spec,
                "structured_response": result,
                "status": RunStatus.HEALED,
                "llm_called": True,
            }
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            last_spec = spec_str
            log_extractor_failure(
                source_type="json" if is_json else "html",
                attempt_num=attempt,
                raw_llm_output=raw_content,
                exc=exc,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                finish_reason=finish_reason,
            )
            logger.warning("Extractor generation attempt %d/%d failed: %s", attempt, max_attempts, last_error)

    raise RuntimeError(f"Failed to generate a valid extractor after {max_attempts} attempts: {last_error}")


def llm_extract(state: PipelineState) -> dict:
    schema_json = json.dumps(state["schema"], indent=2)
    prompt = (
        "Extract information from the following resource content so it matches "
        "the target schema.\n\n"
        f"Target JSON Schema:\n{schema_json}\n\n"
        f"Resource Content:\n{state['transformed_data'][:20_000]}"
    )
    llm = build_chat_model(state["provider"])
    structured_llm = llm.with_structured_output(state["schema"])
    result = structured_llm.invoke(prompt)
    return {
        "structured_response": result,
        "status": RunStatus.SUCCESS,
        "llm_called": True,
    }


def build_pipeline():
    graph = StateGraph(PipelineState)
    graph.add_node("fetch_resource", fetch_resource)
    graph.add_node("preclean_and_hash", preclean_and_hash)
    graph.add_node("run_extractor", run_extractor)
    graph.add_node("generate_extractor", generate_extractor)
    graph.add_node("llm_extract", llm_extract)

    graph.add_edge(START, "fetch_resource")
    graph.add_edge("fetch_resource", "preclean_and_hash")
    graph.add_conditional_edges("preclean_and_hash", route_on_change)
    graph.add_conditional_edges("run_extractor", route_after_extractor)
    graph.add_edge("generate_extractor", END)
    graph.add_edge("llm_extract", END)
    return graph.compile()


_compiled_pipeline = build_pipeline()


class RunService:
    """Orchestrates a connection run using only abstract RepositoryBundle interfaces."""

    async def execute_connection(
        self,
        repos: RepositoryBundle,
        connection_id: UUID,
        force: bool = False,
    ) -> ExtractionRun:
        conn = await repos.connections.get(connection_id)
        if not conn:
            raise ValueError(f"Connection not found: {connection_id}")

        resource = await repos.resources.get(conn.resource_id)
        schema = await repos.schemas.get(conn.schema_id)
        provider = (
            await repos.llm_providers.get(conn.llm_provider_id)
            if conn.llm_provider_id
            else await repos.llm_providers.get_default()
        )
        if not resource or not schema or not provider:
            raise ValueError("Connection is missing its resource, schema, or LLM provider")

        active_extractor = await repos.extractors.get_active(conn.id)
        t0 = time.monotonic()

        try:
            state = await asyncio.to_thread(
                _compiled_pipeline.invoke,
                {
                    "url": resource.url,
                    "http_method": resource.http_method,
                    "headers": resource.headers,
                    "mode": conn.mode,
                    "force": force,
                    "schema": schema.json_schema,
                    "provider": provider,
                    "previous_hash": conn.last_hash,
                    "cached_extractor_code": active_extractor.code if active_extractor else None,
                    "generated_extractor_code": None,
                },
            )
            duration_ms = int((time.monotonic() - t0) * 1000)

            if state.get("generated_extractor_code"):
                await repos.extractors.save_new_active(
                    ExtractorCreate(connection_id=conn.id, code=state["generated_extractor_code"])
                )

            await repos.connections.update(
                conn.id,
                ConnectionUpdate(
                    last_hash=state["content_hash"],
                    last_checked_at=utcnow(),
                ),
            )

            return await repos.runs.create(
                ExtractionRunCreate(
                    connection_id=conn.id,
                    status=state["status"],
                    mode_used=conn.mode,
                    content_hash=state["content_hash"],
                    structured_output=state.get("structured_response"),
                    duration_ms=duration_ms,
                    llm_called=state.get("llm_called", False),
                )
            )
        except Exception as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            await repos.connections.update(conn.id, ConnectionUpdate(last_checked_at=utcnow()))
            llm_was_called = "Failed to generate a valid extractor" in str(exc) or (
                conn.mode == ExtractionMode.LLM and not isinstance(exc, httpx.HTTPError)
            )
            return await repos.runs.create(
                ExtractionRunCreate(
                    connection_id=conn.id,
                    status=RunStatus.FAILED,
                    mode_used=conn.mode,
                    content_hash=conn.last_hash or "",
                    error_message=f"{type(exc).__name__}: {exc}",
                    duration_ms=duration_ms,
                    llm_called=llm_was_called,
                )
            )


run_service = RunService()
