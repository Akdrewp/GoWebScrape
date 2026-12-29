"""Audited, zero-exec declarative extractor interpreter (JSON paths + HTML/XML CSS selectors)."""

from __future__ import annotations

import json
import re
from typing import Any

from bs4 import BeautifulSoup, Tag


def _apply_single_transform(value: Any, transform: str) -> Any:
    if value is None:
        return None
    t = transform.strip().lower()
    if t in ("trim", "text", "str", "string", "strip"):
        return str(value).strip()
    if t == "strip_html":
        text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", str(value), flags=re.I | re.S)
        text = re.sub(r"<[^>]+>", " ", text)
        return re.sub(r"\s+", " ", text).strip()
    if t in ("to_float", "float"):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        m = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
        if not m:
            raise ValueError(f"Cannot convert {value!r} to float")
        return float(m.group(0))
    if t in ("to_int", "int"):
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        m = re.search(r"-?\d+", str(value).replace(",", ""))
        if not m:
            raise ValueError(f"Cannot convert {value!r} to int")
        return int(m.group(0))
    if t in ("to_bool", "bool"):
        if isinstance(value, bool):
            return value
        s = str(value).strip().lower()
        if any(neg in s for neg in ("out of stock", "sold_out", "sold out", "unavailable", "false", "no", "0")):
            return False
        if any(pos in s for pos in ("in stock", "available", "true", "yes", "1")):
            return True
        return bool(s)

    raise ValueError(f"Unsupported transform: {transform!r}")


def _apply_transform(value: Any, transform: str | None) -> Any:
    if value is None or not transform:
        return value
    # Support chained transforms like "strip_html to_float" or "trim,to_int"
    parts = [p for p in re.split(r"[\s,|]+", str(transform).strip()) if p]
    cur = value
    for part in parts:
        cur = _apply_single_transform(cur, part)
    return cur


def _resolve_json_path(node: Any, path: str) -> Any:
    if not path or path in (".", "$"):
        return node
    cleaned = path.lstrip("$.").strip()
    cur = node
    for part in cleaned.split("."):
        if cur is None:
            return None
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            return None
    return cur


def _apply_match_rule(value: Any, rule: dict[str, Any]) -> Any:
    """Apply explicit deterministic boolean rules ('equals', 'contains', 'not_contains')."""
    if "equals" in rule:
        return value is not None and str(value).strip().lower() == str(rule["equals"]).strip().lower()
    if "contains" in rule:
        return value is not None and str(rule["contains"]).strip().lower() in str(value).lower()
    if "not_contains" in rule:
        return value is not None and str(rule["not_contains"]).strip().lower() not in str(value).lower()
    return value


def _coerce_to_schema(data: Any, schema: dict[str, Any] | None) -> Any:
    """Deterministically cast extracted strings into numbers/ints/booleans when the target schema expects them."""
    if not schema or data is None:
        return data
    expected = schema.get("type")
    if expected == "object" and isinstance(data, dict):
        props = schema.get("properties", {})
        return {k: _coerce_to_schema(v, props.get(k)) for k, v in data.items()}
    if expected == "array" and isinstance(data, list):
        item_schema = schema.get("items")
        return [_coerce_to_schema(item, item_schema) for item in data]
    if expected == "number" and isinstance(data, str):
        try:
            return _apply_single_transform(data, "to_float")
        except ValueError:
            return data
    if expected == "integer" and isinstance(data, str):
        try:
            return _apply_single_transform(data, "to_int")
        except ValueError:
            return data
    if expected == "boolean" and isinstance(data, str):
        return _apply_single_transform(data, "to_bool")
    return data


def _extract_json_fields(node: Any, fields: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field_name, rule in fields.items():
        if not isinstance(rule, dict):
            out[field_name] = rule
            continue
        if "const" in rule:
            out[field_name] = rule["const"]
            continue

        val = _resolve_json_path(node, rule.get("path", ""))
        if "each" in rule:
            items = val if isinstance(val, list) else []
            out[field_name] = [_extract_json_fields(item, rule["each"]) for item in items]
        elif "fields" in rule and isinstance(val, dict):
            out[field_name] = _extract_json_fields(val, rule["fields"])
        else:
            val = _apply_transform(val, rule.get("transform"))
            out[field_name] = _apply_match_rule(val, rule)
    return out


def _extract_html_value(el: Tag | None, attr: str | None) -> str | None:
    if el is None:
        return None
    if attr:
        val = el.get(attr)
        return " ".join(val) if isinstance(val, list) else (str(val) if val is not None else None)
    return el.get_text(" ", strip=True)


def _extract_html_fields(root: BeautifulSoup | Tag, fields: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field_name, rule in fields.items():
        if not isinstance(rule, dict):
            out[field_name] = rule
            continue
        if "const" in rule:
            out[field_name] = rule["const"]
            continue

        selector = rule.get("selector", "")
        attr = rule.get("attr")
        transform = rule.get("transform")

        if "each" in rule:
            elements = root.select(selector) if selector else []
            out[field_name] = [_extract_html_fields(el, rule["each"]) for el in elements]
        elif rule.get("all"):
            elements = root.select(selector) if selector else []
            out[field_name] = [
                _apply_transform(_extract_html_value(el, attr), transform) for el in elements
            ]
        else:
            el = root.select_one(selector) if selector else root
            raw_val = _extract_html_value(el if isinstance(el, Tag) else None, attr)
            val = _apply_transform(raw_val, transform)
            out[field_name] = _apply_match_rule(val, rule)
    return out


def run_declarative_extractor(
    spec: dict[str, Any],
    raw_data: str,
    target_schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute a declarative JSON extractor spec safely with zero eval/exec."""
    if not isinstance(spec, dict) or "format" not in spec or "fields" not in spec:
        raise ValueError("Extractor spec must be a JSON object with 'format' and 'fields'")

    fmt = str(spec["format"]).lower()
    fields = spec["fields"]
    if not isinstance(fields, dict):
        raise ValueError("Extractor spec 'fields' must be an object")

    if fmt == "json":
        parsed = json.loads(raw_data)
        result = _extract_json_fields(parsed, fields)
    elif fmt in ("html", "xml"):
        soup = BeautifulSoup(raw_data, "html.parser")
        result = _extract_html_fields(soup, fields)
    else:
        raise ValueError(f"Unsupported extractor format: {fmt!r}")

    return _coerce_to_schema(result, target_schema)
