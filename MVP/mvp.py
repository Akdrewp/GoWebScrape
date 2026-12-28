"""MVP with LLM + self-healing Extractor pattern driven by JSON configs."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Literal, TypedDict
from urllib.request import Request, urlopen

from langchain.chat_models import init_chat_model
from langgraph.graph import END, START, StateGraph

HASH_STORE_PATH = Path(".hashes.json")
EXTRACTORS_DIR = Path("extractors")
logger = logging.getLogger("mvp")

EXTRACTOR_CODE_SCHEMA: dict[str, Any] = {
    "title": "ExtractorCode",
    "description": "Python module containing an extract(raw_data: str) -> dict function.",
    "type": "object",
    "properties": {
        "code": {
            "type": "string",
            "description": (
                "Complete Python code using only the Python standard library "
                "(e.g. json, re, html.parser, xml.etree.ElementTree) that defines "
                "a function `def extract(raw_data: str) -> dict:` returning a dict "
                "strictly matching the target JSON Schema. No markdown fences."
            ),
        }
    },
    "required": ["code"],
}


class WorkflowState(TypedDict):
    connection_id: str
    mode: str
    url: str
    schema: dict[str, Any]
    llm_config: dict[str, Any]
    previous_hash: str | None
    raw_data: str
    transformed_data: str
    content_hash: str
    changed: bool
    prompt: str
    extractor_ok: bool
    extractor_error: str | None
    structured_response: dict[str, Any] | None


def validate_against_schema(data: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Lightweight JSON Schema validator for object/array/primitive types and required fields."""
    errors: list[str] = []
    expected = schema.get("type")

    if expected == "object":
        if not isinstance(data, dict):
            return [f"{path}: expected object, got {type(data).__name__}"]
        for req in schema.get("required", []):
            if req not in data or data[req] is None:
                errors.append(f"{path}.{req}: missing required field")
        props = schema.get("properties", {})
        for key, subschema in props.items():
            if key in data and data[key] is not None:
                errors.extend(validate_against_schema(data[key], subschema, f"{path}.{key}"))
    elif expected == "array":
        if not isinstance(data, list):
            return [f"{path}: expected array, got {type(data).__name__}"]
        if len(data) == 0:
            errors.append(f"{path}: extracted array is empty")
        item_schema = schema.get("items")
        if item_schema:
            for i, item in enumerate(data):
                errors.extend(validate_against_schema(item, item_schema, f"{path}[{i}]"))
    elif expected == "string":
        if not isinstance(data, str) or not data.strip():
            errors.append(f"{path}: expected non-empty string, got {data!r}")
    elif expected == "boolean":
        if not isinstance(data, bool):
            errors.append(f"{path}: expected boolean, got {type(data).__name__}")
    elif expected == "integer":
        if not isinstance(data, int) or isinstance(data, bool):
            errors.append(f"{path}: expected integer, got {type(data).__name__}")
    elif expected == "number":
        if not isinstance(data, (int, float)) or isinstance(data, bool):
            errors.append(f"{path}: expected number, got {type(data).__name__}")

    return errors


def _build_llm(cfg: dict[str, Any]):
    model_name = cfg["model"]
    temperature = cfg.get("temperature", 0)
    timeout = cfg.get("timeout", 120)

    kwargs: dict[str, Any] = {"temperature": temperature}
    if model_name.startswith("ollama:"):
        kwargs["client_kwargs"] = {"timeout": timeout}
    else:
        kwargs["timeout"] = timeout
        kwargs["max_retries"] = cfg.get("max_retries", 1)

    return init_chat_model(model_name, **kwargs)


def _strip_code_fences(code: str) -> str:
    code = code.strip()
    fenced = re.search(r"```(?:python|py)?\s*\n(.*?)```", code, flags=re.S | re.I)
    if fenced:
        code = fenced.group(1).strip()
    elif code.startswith("```"):
        code = re.sub(r"^```[a-zA-Z]*\n?", "", code)
        code = re.sub(r"\n?```$", "", code).strip()
    # Handle models that emit a bare language tag like "python\nimport ..."
    code = re.sub(r"^(?:python|py)\s*\n", "", code, flags=re.I)
    return code.strip() + "\n"


def _exec_extractor(code: str, raw_data: str) -> dict[str, Any]:
    namespace: dict[str, Any] = {}
    exec(code, namespace)  # noqa: S102 - local MVP extractor execution
    fn = namespace.get("extract")
    if not callable(fn):
        raise ValueError("Extractor module does not define a callable `extract(raw_data)`")
    return fn(raw_data)


def fetch_resource(state: WorkflowState) -> dict:
    """Step 1: Ping the resource to get its raw data."""
    logger.info("Step 1: Fetching %s ...", state["url"])
    t0 = time.monotonic()
    req = Request(state["url"], headers={"User-Agent": "ai-webscraper-mvp/0.1"})
    with urlopen(req, timeout=15) as response:
        raw_data = response.read().decode("utf-8", errors="replace")
        logger.info(
            "Step 1: Fetched %d bytes (HTTP %s) in %.2fs",
            len(raw_data),
            response.status,
            time.monotonic() - t0,
        )
    return {"raw_data": raw_data}


def transform_data(state: WorkflowState) -> dict:
    """Step 2: Transform/normalize raw data before hashing and prompting."""
    logger.info("Step 2: Transforming raw data ...")
    text = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r" \1 ", state["raw_data"], flags=re.S)
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    logger.info("Step 2: Transformed into %d chars", len(text))
    logger.debug("Transformed preview: %s", text[:300])
    return {"transformed_data": text}


def check_hash(state: WorkflowState) -> dict:
    """Step 3: Compute hash of content and compare against previous hash."""
    # In extractor mode, hash raw_data so layout changes are also detected.
    source = state["raw_data"] if state["mode"] == "extractor" else state["transformed_data"]
    content_hash = hashlib.sha256(source.encode("utf-8")).hexdigest()
    prev = state.get("previous_hash")
    changed = content_hash != prev
    logger.info(
        "Step 3: Hash=%s prev=%s changed=%s",
        content_hash[:12],
        prev[:12] if prev else "None",
        changed,
    )
    return {"content_hash": content_hash, "changed": changed}


def route_on_change(state: WorkflowState) -> Literal["run_extractor", "build_prompt", "__end__"]:
    """Route unchanged resources to END, or dispatch by mode."""
    if not state["changed"]:
        return END
    return "run_extractor" if state["mode"] == "extractor" else "build_prompt"


def run_extractor(state: WorkflowState) -> dict:
    """Extractor mode: run cached deterministic extractor and validate against schema."""
    extractor_path = EXTRACTORS_DIR / f"{state['connection_id']}.py"
    if not extractor_path.exists():
        logger.info("Extractor: No cached extractor at %s -> will generate via LLM", extractor_path)
        return {"extractor_ok": False, "extractor_error": "No cached extractor yet"}

    logger.info("Extractor: Running cached extractor %s ...", extractor_path)
    t0 = time.monotonic()
    try:
        code = extractor_path.read_text(encoding="utf-8")
        result = _exec_extractor(code, state["raw_data"])
        errors = validate_against_schema(result, state["schema"])
        if errors:
            err_msg = "; ".join(errors)
            logger.warning("Extractor: Schema validation failed (%s) -> self-healing", err_msg)
            return {"extractor_ok": False, "extractor_error": err_msg}

        logger.info(
            "Extractor: Succeeded in %.4fs (0 LLM calls!)",
            time.monotonic() - t0,
        )
        return {
            "extractor_ok": True,
            "extractor_error": None,
            "structured_response": result,
        }
    except Exception as exc:
        logger.warning("Extractor: Runtime error (%s) -> self-healing", exc)
        return {"extractor_ok": False, "extractor_error": str(exc)}


def route_after_extractor(state: WorkflowState) -> Literal["generate_extractor", "__end__"]:
    return END if state["extractor_ok"] else "generate_extractor"


def generate_extractor(state: WorkflowState) -> dict:
    """Self-heal / cold start: ask the LLM to write a deterministic extractor, with retry-on-error."""
    cfg = state["llm_config"]
    max_attempts = cfg.get("extractor_retries", 3)
    schema_json = json.dumps(state["schema"], indent=2)
    llm = _build_llm(cfg)

    last_error = state.get("extractor_error")
    last_code = ""

    for attempt in range(1, max_attempts + 1):
        logger.info(
            "Extractor: Generating extractor with LLM (%s, attempt %d/%d) ...",
            cfg["model"],
            attempt,
            max_attempts,
        )
        t0 = time.monotonic()

        feedback = ""
        if last_error:
            feedback = f"\nPrevious attempt failed with error: {last_error}\n"
            if last_code:
                feedback += f"Previous broken code:\n{last_code}\nFix the bug above.\n"

        prompt = (
            "Write a simple, clean Python module using ONLY the Python standard library "
            "(prefer `re` or `json` over complex stateful `HTMLParser` classes) that defines:\n"
            "    def extract(raw_data: str) -> dict:\n\n"
            "Return ONLY the Python code (inside a single ```python code block), with no explanation.\n"
            "The function must parse the raw resource data below and return a dict "
            "strictly matching the Target JSON Schema.\n"
            "Do NOT hardcode the sample values — parse them dynamically from `raw_data` "
            "so the function keeps working when the content changes.\n"
            f"{feedback}\n"
            f"Target JSON Schema:\n{schema_json}\n\n"
            f"Sample Raw Resource:\n{state['raw_data'][:15_000]}"
        )

        response = llm.invoke(prompt)
        raw_content = response.content if isinstance(response.content, str) else str(response.content)
        code = _strip_code_fences(raw_content)
        logger.info(
            "Extractor: LLM generated %d chars of code in %.2fs",
            len(code),
            time.monotonic() - t0,
        )
        logger.debug("Generated extractor code:\n%s", code)

        try:
            result = _exec_extractor(code, state["raw_data"])
            errors = validate_against_schema(result, state["schema"])
            if errors:
                raise ValueError(f"Schema validation failed: {'; '.join(errors)}")

            EXTRACTORS_DIR.mkdir(parents=True, exist_ok=True)
            extractor_path = EXTRACTORS_DIR / f"{state['connection_id']}.py"
            extractor_path.write_text(code, encoding="utf-8")
            logger.info("Extractor: Saved validated extractor to %s", extractor_path)

            return {
                "extractor_ok": True,
                "extractor_error": None,
                "structured_response": result,
            }
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            last_code = code
            logger.warning("Extractor: Attempt %d/%d failed (%s)", attempt, max_attempts, last_error)

    raise RuntimeError(f"Failed to generate a valid extractor after {max_attempts} attempts: {last_error}")


def build_prompt(state: WorkflowState) -> dict:
    """LLM mode Step 4: Create a prompt with the transformed data and target schema."""
    logger.info("Step 4: Building prompt ...")
    schema_json = json.dumps(state["schema"], indent=2)
    prompt = (
        "Extract information from the following resource content so it matches "
        "the target schema.\n\n"
        f"Target JSON Schema:\n{schema_json}\n\n"
        f"Resource Content:\n{state['transformed_data'][:20_000]}"
    )
    logger.info("Step 4: Prompt ready (%d chars)", len(prompt))
    logger.debug("Full prompt:\n%s", prompt)
    return {"prompt": prompt}


def extract_structured_data(state: WorkflowState) -> dict:
    """LLM mode Step 5: Send the prompt to the LLM and get a structured response."""
    cfg = state["llm_config"]
    logger.info("Step 5: Calling LLM (%s, timeout=%ss) ...", cfg["model"], cfg.get("timeout", 120))
    t0 = time.monotonic()
    llm = _build_llm(cfg)
    structured_llm = llm.with_structured_output(state["schema"])
    response = structured_llm.invoke(state["prompt"])
    logger.info("Step 5: LLM responded in %.2fs", time.monotonic() - t0)
    return {"structured_response": response}


def build_workflow():
    """Wire the workflow with both direct LLM mode and self-healing Extractor mode."""
    graph = StateGraph(WorkflowState)
    graph.add_node("fetch_resource", fetch_resource)
    graph.add_node("transform_data", transform_data)
    graph.add_node("check_hash", check_hash)
    graph.add_node("run_extractor", run_extractor)
    graph.add_node("generate_extractor", generate_extractor)
    graph.add_node("build_prompt", build_prompt)
    graph.add_node("extract_structured_data", extract_structured_data)

    graph.add_edge(START, "fetch_resource")
    graph.add_edge("fetch_resource", "transform_data")
    graph.add_edge("transform_data", "check_hash")
    graph.add_conditional_edges("check_hash", route_on_change)
    graph.add_conditional_edges("run_extractor", route_after_extractor)
    graph.add_edge("generate_extractor", END)
    graph.add_edge("build_prompt", "extract_structured_data")
    graph.add_edge("extract_structured_data", END)
    return graph.compile()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_hashes() -> dict[str, str]:
    if HASH_STORE_PATH.exists():
        return load_json(HASH_STORE_PATH)
    return {}


def save_hashes(hashes: dict[str, str]) -> None:
    HASH_STORE_PATH.write_text(json.dumps(hashes, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Detect changes in resources and parse into schemas.")
    parser.add_argument("--config", type=Path, default=Path("config.json"), help="Path to LLM config JSON")
    parser.add_argument("--resources", type=Path, default=Path("resources.json"), help="Path to resources JSON")
    parser.add_argument("--schemas", type=Path, default=Path("schemas.json"), help="Path to schemas JSON")
    parser.add_argument("--connections", type=Path, default=Path("connections.json"), help="Path to connections JSON")
    parser.add_argument("--connection-id", help="Run only a single connection by ID")
    parser.add_argument("--debug", action="store_true", help="Enable verbose debug logging")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    llm_config: dict[str, Any] = load_json(args.config)
    resources: dict[str, dict[str, Any]] = load_json(args.resources)
    schemas: dict[str, dict[str, Any]] = load_json(args.schemas)
    connections: list[dict[str, str]] = load_json(args.connections)

    if args.connection_id:
        connections = [c for c in connections if c["id"] == args.connection_id]
        if not connections:
            raise SystemExit(f"Connection ID not found: {args.connection_id}")

    hashes = load_hashes()
    workflow = build_workflow()

    for conn in connections:
        conn_id = conn["id"]
        mode = conn.get("mode", "llm")
        logger.info("Running connection '%s' (mode=%s) ...", conn_id, mode)
        resource = resources[conn["resource_id"]]
        schema = schemas[conn["schema_id"]]

        try:
            result = workflow.invoke(
                {
                    "connection_id": conn_id,
                    "mode": mode,
                    "url": resource["url"],
                    "schema": schema,
                    "llm_config": llm_config,
                    "previous_hash": hashes.get(conn_id),
                }
            )
        except Exception:
            logger.exception("[%s] Workflow failed", conn_id)
            raise SystemExit(1)

        if not result["changed"]:
            print(f"[{conn_id}] No change detected ({result['content_hash'][:12]}...)")
            continue

        hashes[conn_id] = result["content_hash"]
        save_hashes(hashes)

        print(f"[{conn_id}] Change detected! Structured output:")
        print(json.dumps(result["structured_response"], indent=2))


if __name__ == "__main__":
    main()
