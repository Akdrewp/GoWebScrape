"""Run Part A (vLLM 500-connection Cold Start, 3 & 6 workers, llm_slots=16) and print 3-bucket failure summary."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path

import redis

ROOT = Path(__file__).resolve().parent.parent
PYTHON = str(ROOT / ".venv/bin/python")
FAILURES_LOG = ROOT / "benchmark/failures.jsonl"


def run_workers(n_workers: int) -> None:
    print(f"\n========================================", flush=True)
    print(f"PART A (vLLM 500 CONNS): {n_workers} WORKERS (llm_slots=16)", flush=True)
    print(f"========================================", flush=True)

    redis.Redis.from_url("redis://localhost:6379/0").delete("webscraper:llm_active_slots")
    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend"), "QUEUE_BACKEND": "redis"}

    procs: list[subprocess.Popen] = []
    try:
        for i in range(n_workers):
            log_file = open(f"/tmp/parta_v2_{n_workers}_w{i}.log", "w")  # noqa: SIM115
            p = subprocess.Popen(
                [
                    PYTHON,
                    "benchmark/experiments/worker_tuned.py",
                    "--concurrency",
                    "8",
                    "--llm-slots",
                    "16",
                ],
                cwd=str(ROOT),
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
            )
            procs.append(p)

        time.sleep(2.0)
        subprocess.run(
            [PYTHON, "benchmark/stress_test.py", "--connections", "500", "--timeout", "900"],
            cwd=str(ROOT),
            check=False,
        )
    finally:
        for p in procs:
            try:
                p.send_signal(signal.SIGTERM)
            except Exception:
                pass
        for p in procs:
            try:
                p.wait(timeout=5)
            except Exception:
                p.kill()
        time.sleep(1.5)


def main() -> None:
    if FAILURES_LOG.exists():
        FAILURES_LOG.unlink()

    run_workers(3)
    run_workers(6)

    print("\n=== 3-BUCKET FAILURE DIAGNOSTICS ===", flush=True)
    subprocess.run([PYTHON, "benchmark/summarize_failures.py"], cwd=str(ROOT), check=False)


if __name__ == "__main__":
    main()
