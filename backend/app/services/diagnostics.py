"""3-bucket LLM extractor failure classifier and JSONL diagnostic logger."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_LOG_PATH = Path(os.getenv("FAILURE_LOG_PATH", "benchmark/failures.jsonl"))


def _normalize_loc(msg: str) -> str:
    """Extract and normalize the first JSONPath location (e.g. $.items[0].in_stock -> $.items[*].in_stock)."""
    m = re.search(r"(\$(?:\.[a-zA-Z0-9_]+|\[\d+\])*)", msg)
    if not m:
        return "$"
    return re.sub(r"\[\d+\]", "[*]", m.group(1))


def classify_failure(exc: Exception, finish_reason: str | None = None) -> tuple[str, str, str]:
    """Classify an extractor generation failure into (bucket, error_type, error_loc)."""
    msg = str(exc)
    loc = _normalize_loc(msg)

    # Bucket A: Syntax / Truncation
    if isinstance(exc, json.JSONDecodeError) or finish_reason == "length":
        err_type = "max_tokens_truncated" if finish_reason == "length" else "invalid_json"
        return "Bucket A (Syntax/Truncation)", err_type, loc

    # Bucket B: Schema / Type Mismatch
    if "Unsupported transform" in msg:
        return "Bucket B (Schema/Type)", "unsupported_transform", loc
    m_type = re.search(r"expected (\w+), got (\w+)", msg)
    if m_type:
        return "Bucket B (Schema/Type)", f"expected_{m_type.group(1)}_got_{m_type.group(2)}", loc

    # Bucket C: Semantic / Hallucinated Selector
    if "extracted array is empty" in msg:
        return "Bucket C (Semantic/Selector)", "empty_array", loc
    if "missing required field" in msg:
        return "Bucket C (Semantic/Selector)", "missing_required_field", loc
    if "expected non-empty string" in msg:
        return "Bucket C (Semantic/Selector)", "empty_string", loc

    return "Bucket C (Semantic/Selector)", type(exc).__name__, loc


def log_extractor_failure(
    *,
    source_type: str,
    attempt_num: int,
    raw_llm_output: str,
    exc: Exception,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    finish_reason: str | None = None,
    log_path: Path | None = None,
) -> dict[str, Any]:
    """Classify and append a failed extractor attempt to a JSONL file."""
    bucket, error_type, error_loc = classify_failure(exc, finish_reason=finish_reason)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source_type": source_type,
        "attempt_num": attempt_num,
        "bucket": bucket,
        "error_type": error_type,
        "error_loc": error_loc,
        "error_message": f"{type(exc).__name__}: {exc}",
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "finish_reason": finish_reason,
        "raw_llm_output": raw_llm_output[:2000],
    }

    target = log_path or DEFAULT_LOG_PATH
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    except Exception:
        pass
    return record
