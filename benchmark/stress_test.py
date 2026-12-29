"""Self-contained multi-source stress test for AI Webscraper.

Zero modifications to application code. Spins up its own local HTTP server with
varied JSON and HTML sources, creates N unique connections via /api/v1, runs
3 load rounds (cold start -> unchanged burst -> mutated-content burst), monitors
Redis queue depth + run latencies, prints a stability report, and cleans up.

Usage:
    python3 benchmark/stress_test.py --connections 12 --rounds 3
"""

from __future__ import annotations

import argparse
import json
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import redis

API_BASE = "http://127.0.0.1:8000/api/v1"
REDIS_URL = "redis://localhost:6379/0"
REDIS_QUEUE_KEY = "webscraper:jobs"
MOCK_HOST = "127.0.0.1"
MOCK_PORT = 8099

# Shared state for the self-contained mock server (version bumps mutate all sources).
_state_lock = threading.Lock()
_content_version = 1


def _build_mock_payload(kind: str, idx: int, version: int) -> tuple[str, str]:
    """Return (content_type, body) with unique data per (kind, idx, version)."""
    if kind == "json-jobs":
        data = {
            "board": f"TechBoard-{idx}",
            "openings": [
                {
                    "role": f"Engineer #{idx}-{j} (v{version})",
                    "team": f"Platform-{idx % 5}",
                    "link": f"https://jobs.example.com/{idx}/{j}?v={version}",
                }
                for j in range(1, 4)
            ],
        }
        return "application/json", json.dumps(data)

    if kind == "html-catalog":
        items = "\n".join(
            f'<div class="item">'
            f'<h3 class="item-name">Widget-{idx}-{j}</h3>'
            f'<span class="item-price">${(10 + idx + j * 3 + version * 2):.2f}</span>'
            f'<span class="item-avail">{"In Stock" if (idx + j + version) % 2 == 0 else "Out of Stock"}</span>'
            f"</div>"
            for j in range(1, 4)
        )
        html = (
            f"<html><body><h1 class='shop'>Shop-{idx}</h1>"
            f"<section>{items}</section></body></html>"
        )
        return "text/html", html

    # json-status
    data = {
        "service": f"Service-{idx}",
        "region": f"us-east-{(idx % 3) + 1}",
        "healthy": (idx + version) % 4 != 0,
        "latency_ms": 20 + idx * 2 + version * 5,
    }
    return "application/json", json.dumps(data)


class _MockHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parts = [p for p in self.path.strip("/").split("/") if p]
        if len(parts) == 3 and parts[0] == "source" and parts[2].isdigit():
            kind, idx = parts[1], int(parts[2])
            with _state_lock:
                ver = _content_version
            ctype, body = _build_mock_payload(kind, idx, ver)
            encoded = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        # Silence per-request HTTP logs during stress test.
        return


def _start_mock_server() -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((MOCK_HOST, MOCK_PORT), _MockHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


BENCH_SCHEMAS: dict[str, dict[str, Any]] = {
    "json-jobs": {
        "name": "__bench_jobs__",
        "description": "Benchmark job listings schema",
        "json_schema": {
            "title": "BenchJobs",
            "type": "object",
            "properties": {
                "board": {"type": "string"},
                "openings": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "role": {"type": "string"},
                            "team": {"type": "string"},
                            "link": {"type": "string"},
                        },
                        "required": ["role", "link"],
                    },
                },
            },
            "required": ["board", "openings"],
        },
    },
    "html-catalog": {
        "name": "__bench_catalog__",
        "description": "Benchmark HTML catalog schema",
        "json_schema": {
            "title": "BenchCatalog",
            "type": "object",
            "properties": {
                "shop": {"type": "string"},
                "items": {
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
            "required": ["shop", "items"],
        },
    },
    "json-status": {
        "name": "__bench_status__",
        "description": "Benchmark service status schema",
        "json_schema": {
            "title": "BenchStatus",
            "type": "object",
            "properties": {
                "service": {"type": "string"},
                "region": {"type": "string"},
                "healthy": {"type": "boolean"},
                "latency_ms": {"type": "number"},
            },
            "required": ["service", "region", "healthy", "latency_ms"],
        },
    },
}


def _percentile(values: list[int], pct: float) -> int:
    if not values:
        return 0
    s = sorted(values)
    k = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return s[k]


def _fire_burst_and_wait(
    api_base: str,
    conn_ids: list[str],
    expected_run_count: int,
    rds: redis.Redis | None,
    timeout_s: float,
) -> dict[str, Any]:
    """Trigger all connections concurrently, wait for completion, and collect stats."""
    t0 = time.monotonic()
    peak_queue = 0

    def _trigger(cid: str) -> int:
        r = httpx.post(f"{api_base}/connections/{cid}/run", timeout=180.0)
        r.raise_for_status()
        return r.status_code

    with ThreadPoolExecutor(max_workers=min(32, len(conn_ids))) as pool:
        statuses = list(pool.map(_trigger, conn_ids))

    queued_mode = any(s == 202 for s in statuses)

    # Poll until every connection has reached expected_run_count
    deadline = time.monotonic() + timeout_s
    latest_runs: dict[str, dict[str, Any]] = {}

    with httpx.Client(base_url=api_base, timeout=15.0) as client:
        while time.monotonic() < deadline:
            if rds is not None:
                try:
                    qlen = int(rds.llen(REDIS_QUEUE_KEY))
                    peak_queue = max(peak_queue, qlen)
                except Exception:
                    pass

            done = 0
            for cid in conn_ids:
                if cid in latest_runs:
                    done += 1
                    continue
                runs = client.get(f"/connections/{cid}/runs?limit={expected_run_count + 1}").json()
                if len(runs) >= expected_run_count:
                    latest_runs[cid] = runs[0]
                    done += 1

            if done == len(conn_ids):
                break
            time.sleep(0.25)

    wall_s = time.monotonic() - t0
    counts: dict[str, int] = {"success": 0, "healed": 0, "unchanged": 0, "failed": 0, "timed_out": 0}
    durations: list[int] = []
    llm_calls = 0

    for cid in conn_ids:
        run = latest_runs.get(cid)
        if not run:
            counts["timed_out"] += 1
            continue
        counts[run["status"]] = counts.get(run["status"], 0) + 1
        durations.append(int(run["duration_ms"]))
        if run.get("llm_called"):
            llm_calls += 1

    return {
        "queued_mode": queued_mode,
        "wall_s": round(wall_s, 2),
        "throughput_rps": round(len(latest_runs) / max(wall_s, 0.001), 2),
        "peak_queue": peak_queue,
        "counts": counts,
        "llm_calls": llm_calls,
        "p50_ms": _percentile(durations, 50),
        "p95_ms": _percentile(durations, 95),
        "p99_ms": _percentile(durations, 99),
        "mean_ms": int(statistics.mean(durations)) if durations else 0,
    }


def _print_round(label: str, stats: dict[str, Any]) -> None:
    print(f"\n=== {label} ===")
    print(
        f"  Wall time: {stats['wall_s']}s | Throughput: {stats['throughput_rps']} jobs/s | "
        f"Peak Redis Queue: {stats['peak_queue']}"
    )
    print(f"  Statuses:  {stats['counts']} | LLM calls: {stats['llm_calls']}")
    print(
        f"  Latency:   p50={stats['p50_ms']}ms  p95={stats['p95_ms']}ms  "
        f"p99={stats['p99_ms']}ms  mean={stats['mean_ms']}ms"
    )


PRESEED_SPECS: dict[str, dict[str, Any]] = {
    "json-jobs": {
        "format": "json",
        "fields": {
            "board": {"path": "board"},
            "openings": {
                "path": "openings",
                "each": {
                    "role": {"path": "role"},
                    "team": {"path": "team"},
                    "link": {"path": "link"},
                },
            },
        },
    },
    "html-catalog": {
        "format": "html",
        "fields": {
            "shop": {"selector": "h1.shop"},
            "items": {
                "selector": "div.item",
                "each": {
                    "name": {"selector": ".item-name"},
                    "price": {"selector": ".item-price", "transform": "to_float"},
                    "in_stock": {"selector": ".item-avail", "transform": "to_bool"},
                },
            },
        },
    },
    "json-status": {
        "format": "json",
        "fields": {
            "service": {"path": "service"},
            "region": {"path": "region"},
            "healthy": {"path": "healthy"},
            "latency_ms": {"path": "latency_ms"},
        },
    },
}


def _preseed_extractors_in_db(conn_kinds: list[tuple[str, str]]) -> None:
    """Insert declarative extractor specs directly into Postgres for steady-state benchmarking."""
    import asyncio
    import sys
    from pathlib import Path
    from uuid import UUID

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
    from app.domain.models import ExtractorCreate
    from app.repositories.postgres.db import SessionLocal, engine
    from app.repositories.postgres.repos import PostgresRepositoryBundle

    async def _seed() -> None:
        async with SessionLocal() as session:
            repos = PostgresRepositoryBundle(session)
            for cid, kind in conn_kinds:
                await repos.extractors.save_new_active(
                    ExtractorCreate(
                        connection_id=UUID(cid),
                        code=json.dumps(PRESEED_SPECS[kind]),
                    )
                )
        await engine.dispose()

    asyncio.run(_seed())


def main() -> None:
    global _content_version

    parser = argparse.ArgumentParser(description="Self-contained multi-source stress test")
    parser.add_argument("--connections", type=int, default=12, help="Number of unique connections to create")
    parser.add_argument("--timeout", type=float, default=300.0, help="Per-round drain timeout in seconds")
    parser.add_argument("--api", default=API_BASE, help="Backend API base URL")
    parser.add_argument(
        "--preseed-extractors",
        action="store_true",
        help="Pre-seed declarative extractors in Postgres to benchmark steady-state bursts without LLM cold starts",
    )
    args = parser.parse_args()

    mock_server = _start_mock_server()
    rds: redis.Redis | None = None
    try:
        rds = redis.Redis.from_url(REDIS_URL, decode_responses=True, socket_timeout=2.0)
        rds.ping()
    except Exception:
        rds = None

    created_schemas: list[str] = []
    created_resources: list[str] = []
    created_conns: list[str] = []

    kinds = ["json-jobs", "html-catalog", "json-status"]

    try:
        with httpx.Client(base_url=args.api, timeout=15.0) as api:
            api.get("/health").raise_for_status()
            providers = api.get("/llm-providers").json()
            if not providers:
                raise SystemExit("No LLM provider configured. Add one in Settings or run backend/seed.py first.")

            print(
                f"Setting up {args.connections} unique connections across {len(kinds)} varied source formats "
                f"(mock server on http://{MOCK_HOST}:{MOCK_PORT}) ..."
            )

            schema_ids: dict[str, str] = {}
            for kind, payload in BENCH_SCHEMAS.items():
                s = api.post("/schemas", json=payload).json()
                schema_ids[kind] = s["id"]
                created_schemas.append(s["id"])

            conn_kinds: list[tuple[str, str]] = []
            for i in range(args.connections):
                kind = kinds[i % len(kinds)]
                res = api.post(
                    "/resources",
                    json={
                        "name": f"__bench_{kind}_{i}__",
                        "url": f"http://{MOCK_HOST}:{MOCK_PORT}/source/{kind}/{i}",
                        "http_method": "GET",
                    },
                ).json()
                created_resources.append(res["id"])

                conn = api.post(
                    "/connections",
                    json={
                        "name": f"__bench_conn_{kind}_{i}__",
                        "resource_id": res["id"],
                        "schema_id": schema_ids[kind],
                        "mode": "extractor",
                        "enabled": True,
                    },
                ).json()
                created_conns.append(conn["id"])
                conn_kinds.append((conn["id"], kind))

            if args.preseed_extractors:
                _preseed_extractors_in_db(conn_kinds)
                # Round 1 (pre-seeded): Initial cached extractor burst (0 LLM calls)
                r1 = _fire_burst_and_wait(args.api, created_conns, expected_run_count=1, rds=rds, timeout_s=args.timeout)
                _print_round("Round 1: Initial Cached Burst (Pre-seeded)", r1)
            else:
                # Round 1: Cold start (LLM generates unique declarative extractor for each connection)
                r1 = _fire_burst_and_wait(args.api, created_conns, expected_run_count=1, rds=rds, timeout_s=args.timeout)
                _print_round("Round 1: Cold Start (Extractor Generation)", r1)

            # Round 2: Unchanged burst (should be 0 LLM calls, fast hash short-circuit)
            r2 = _fire_burst_and_wait(args.api, created_conns, expected_run_count=2, rds=rds, timeout_s=args.timeout)
            _print_round("Round 2: Unchanged Burst (Hash Check)", r2)

            # Round 3: Mutate all N sources with unique new data (cached extractors, 0 LLM calls)
            with _state_lock:
                _content_version += 1
            r3 = _fire_burst_and_wait(args.api, created_conns, expected_run_count=3, rds=rds, timeout_s=args.timeout)
            _print_round("Round 3: Mutated Content Burst (Cached Extractors)", r3)

            total_failed = r1["counts"]["failed"] + r2["counts"]["failed"] + r3["counts"]["failed"]
            total_timed_out = (
                r1["counts"]["timed_out"] + r2["counts"]["timed_out"] + r3["counts"]["timed_out"]
            )
            print(
                f"\nSUMMARY: {args.connections} unique connections x 3 rounds "
                f"| failed={total_failed} | timed_out={total_timed_out}"
            )
    finally:
        print("\nCleaning up benchmark data ...")
        with httpx.Client(base_url=args.api, timeout=15.0) as api:
            for cid in created_conns:
                api.delete(f"/connections/{cid}")
            for rid in created_resources:
                api.delete(f"/resources/{rid}")
            for sid in created_schemas:
                api.delete(f"/schemas/{sid}")
        mock_server.shutdown()
        print("Cleanup complete.")


if __name__ == "__main__":
    main()
