"""Lightweight JSON Schema validator for extracted structured data."""

from __future__ import annotations

from typing import Any


def validate_against_schema(data: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Validate data against a JSON Schema dict, returning a list of error strings."""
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
