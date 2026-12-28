"""Simple FastAPI test server to exercise LLM mode and self-healing Extractor mode."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

app = FastAPI(title="MVP Test Resource Server")


# --- 1. JSON Status Resource (for direct LLM mode) ---
class ResourcePayload(BaseModel):
    title: str
    status: str
    announcements: list[str]


current_resource = ResourcePayload(
    title="Acme Status Page",
    status="operational",
    announcements=[
        "v1.0 launched with initial API endpoints.",
        "Scheduled maintenance window on Sunday at 02:00 UTC.",
    ],
)


@app.get("/resource")
def get_resource() -> ResourcePayload:
    return current_resource


@app.post("/resource")
def update_resource(payload: ResourcePayload) -> ResourcePayload:
    global current_resource
    current_resource = payload
    return current_resource


# --- 2. HTML Product Catalog (for Extractor mode: content change vs layout drift) ---
catalog_state = {
    "store_name": "Acme Hardware",
    "layout_version": 1,
    "products": [
        {"name": "Mechanical Keyboard", "price": 129.99, "in_stock": True},
        {"name": "Ergonomic Mouse", "price": 59.50, "in_stock": True},
        {"name": "USB-C Dock", "price": 89.00, "in_stock": False},
    ],
}


@app.get("/products", response_class=HTMLResponse)
def get_products() -> str:
    """Return an HTML catalog page. Layout v1 and v2 use completely different tags/classes."""
    store = catalog_state["store_name"]
    items = catalog_state["products"]

    if catalog_state["layout_version"] == 1:
        cards = "\n".join(
            f'<div class="product">'
            f'<h2 class="name">{p["name"]}</h2>'
            f'<span class="price">${p["price"]:.2f}</span>'
            f'<span class="stock">{"In Stock" if p["in_stock"] else "Out of Stock"}</span>'
            f"</div>"
            for p in items
        )
        return f"<html><body><h1 id='store'>{store}</h1><section id='catalog'>{cards}</section></body></html>"

    # Layout v2: redesigned markup to simulate site drift and trigger extractor self-healing
    rows = "\n".join(
        f'<article data-item="true">'
        f'<p class="title">{p["name"]}</p>'
        f'<b class="cost">USD {p["price"]:.2f}</b>'
        f'<em class="availability">{"available" if p["in_stock"] else "sold_out"}</em>'
        f"</article>"
        for p in items
    )
    return f"<html><body><header class='shop-title'>{store}</header><main>{rows}</main></body></html>"


@app.post("/products/change-content")
def change_products_content() -> dict:
    """Change prices/stock while keeping the SAME HTML layout (tests 0-LLM cached extractor)."""
    for p in catalog_state["products"]:
        p["price"] = round(p["price"] + 5.0, 2)
        p["in_stock"] = not p["in_stock"]
    return {"message": "Content updated (same layout)", "layout_version": catalog_state["layout_version"]}


@app.post("/products/change-layout")
def change_products_layout() -> dict:
    """Switch between HTML layout v1 and v2 (breaks cached extractor -> triggers self-healing)."""
    catalog_state["layout_version"] = 2 if catalog_state["layout_version"] == 1 else 1
    return {"message": "Layout switched", "layout_version": catalog_state["layout_version"]}
