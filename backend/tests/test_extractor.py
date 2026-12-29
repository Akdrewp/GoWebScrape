"""Unit tests for the zero-exec declarative extractor interpreter."""

from __future__ import annotations

import json

from app.services.extractor import run_declarative_extractor


def test_json_declarative_extractor() -> None:
    raw = json.dumps(
        {
            "jobs": [
                {
                    "title": "Backend Engineer",
                    "company_name": "Acme",
                    "url": "https://example.com/1",
                    "description": "<p>Build <b>APIs</b></p>",
                }
            ]
        }
    )
    spec = {
        "format": "json",
        "fields": {
            "source": {"const": "Remotive"},
            "jobs": {
                "path": "jobs",
                "each": {
                    "title": {"path": "title"},
                    "company": {"path": "company_name"},
                    "url": {"path": "url"},
                    "description": {"path": "description", "transform": "strip_html"},
                },
            },
        },
    }
    out = run_declarative_extractor(spec, raw)
    assert out == {
        "source": "Remotive",
        "jobs": [
            {
                "title": "Backend Engineer",
                "company": "Acme",
                "url": "https://example.com/1",
                "description": "Build APIs",
            }
        ],
    }


def test_html_declarative_extractor_and_transforms() -> None:
    raw = (
        "<html><body>"
        "<h1 id='store'>Acme Hardware</h1>"
        "<div class='product'><h2 class='name'>Keyboard</h2>"
        "<span class='price'>$129.99</span><span class='stock'>In Stock</span></div>"
        "<div class='product'><h2 class='name'>Dock</h2>"
        "<span class='price'>USD 89.00</span><span class='stock'>Out of Stock</span></div>"
        "</body></html>"
    )
    spec = {
        "format": "html",
        "fields": {
            "store_name": {"selector": "h1#store"},
            "products": {
                "selector": "div.product",
                "each": {
                    "name": {"selector": ".name"},
                    "price": {"selector": ".price", "transform": "to_float"},
                    "in_stock": {"selector": ".stock", "transform": "to_bool"},
                },
            },
        },
    }
    out = run_declarative_extractor(spec, raw)
    assert out == {
        "store_name": "Acme Hardware",
        "products": [
            {"name": "Keyboard", "price": 129.99, "in_stock": True},
            {"name": "Dock", "price": 89.0, "in_stock": False},
        ],
    }


def test_explicit_match_rules_and_schema_coercion() -> None:
    raw = (
        "<html><body>"
        "<div class='item'><span class='price'>$1,299.50</span>"
        "<span class='status'>In Stock</span><span class='qty'>42 units</span></div>"
        "</body></html>"
    )
    schema = {
        "type": "object",
        "properties": {
            "price": {"type": "number"},
            "qty": {"type": "integer"},
            "available": {"type": "boolean"},
            "exact_match": {"type": "boolean"},
        },
    }
    # No explicit transforms needed for price/qty/available; explicit equals rule for exact_match
    spec = {
        "format": "html",
        "fields": {
            "price": {"selector": ".price"},
            "qty": {"selector": ".qty"},
            "available": {"selector": ".status"},
            "exact_match": {"selector": ".status", "equals": "In Stock"},
        },
    }
    out = run_declarative_extractor(spec, raw, target_schema=schema)
    assert out == {"price": 1299.5, "qty": 42, "available": True, "exact_match": True}
