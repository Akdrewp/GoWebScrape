"""Thorough unit tests for JSON Schema validation."""

from __future__ import annotations

from app.services.validator import validate_against_schema

CATALOG_SCHEMA = {
    "type": "object",
    "properties": {
        "store_name": {"type": "string"},
        "rating": {"type": "integer"},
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
}


def test_valid_nested_payload_passes() -> None:
    payload = {
        "store_name": "Acme",
        "products": [
            {"name": "Keyboard", "price": 129.99, "in_stock": True},
            {"name": "Mouse", "price": 50, "in_stock": False},
        ],
    }
    assert validate_against_schema(payload, CATALOG_SCHEMA) == []


def test_optional_field_type_checked_when_present() -> None:
    payload = {
        "store_name": "Acme",
        "rating": True,  # bool must NOT pass as integer
        "products": [{"name": "Keyboard", "price": 99.0, "in_stock": True}],
    }
    errors = validate_against_schema(payload, CATALOG_SCHEMA)
    assert any("$.rating" in e and "integer" in e for e in errors)


def test_nested_array_item_errors_report_exact_path() -> None:
    payload = {
        "store_name": "Acme",
        "products": [
            {"name": "Keyboard", "price": 99.0, "in_stock": True},
            {"name": "   ", "price": False, "in_stock": "yes"},
        ],
    }
    errors = validate_against_schema(payload, CATALOG_SCHEMA)
    assert any("$.products[1].name" in e for e in errors)
    assert any("$.products[1].price" in e for e in errors)
    assert any("$.products[1].in_stock" in e for e in errors)


def test_empty_array_and_missing_required_fields_fail() -> None:
    errors = validate_against_schema({"products": []}, CATALOG_SCHEMA)
    assert any("$.store_name" in e for e in errors)
    assert any("$.products" in e and "empty" in e for e in errors)


def test_wrong_root_type_fails() -> None:
    errors = validate_against_schema(["not", "an", "object"], CATALOG_SCHEMA)
    assert errors == ["$: expected object, got list"]
