"""Run:
  Part A: vLLM Cold-Start LLM benchmark (60 connections, 3 & 6 concurrent workers)
  Part B: 500-connection steady-state matrix (5 configs x 1, 3, 6 workers = 15 runs)
Writes live results to benchmark/results_500.md.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
PYTHON = str(ROOT / ".venv/bin/python")
RESULTS_MD = ROOT / "benchmark/results_500.md"

CONFIGS: list[tuple[str, list[str]]] = [
    ("Baseline", ["-m", "app.worker_main"]),
    ("1. Concurrency (8)", ["benchmark/experiments/worker_concurrent.py", "--concurrency", "8"]),
    ("2. HTTP Pool", ["benchmark/experiments/worker_http_pool.py"]),
    ("3. Batched DB", ["benchmark/experiments/worker_batched_db.py"]),
    ("4. All 3 Combined (8)", ["benchmark/experiments/worker_all_opts.py", "--concurrency", "8"]),
]


def _cleanup_stray() -> None:
    subprocess.run(["pkill", "-f", "app.worker_main|worker_"], check=False)
    time.sleep(1)
    try:
        api = httpx.Client(base_url="http://127.0.0.1:8000/api/v1", timeout=15.0)
        for path in ("/connections", "/resources", "/schemas"):
            for item in api.get(path).json():
                if item["name"].startswith("__bench_"):
                    api.delete(f"{path}/{item['id']}")
    except Exception:
        pass


def _parse_round(output: str, header: str) -> dict[str, str]:
    idx = output.find(header)
    if idx == -1:
        return {"wall": "ERR", "rps": "ERR", "p50": "ERR", "q": "ERR", "err": "ERR"}
    chunk = output[idx : idx + 600]
    wall = re.search(r"Wall time:\s*([\d.]+s)", chunk)
    rps = re.search(r"Throughput:\s*([\d.]+)", chunk)
    q = re.search(r"Peak Redis Queue:\s*(\d+)", chunk)
    p50 = re.search(r"p50=(\d+ms)", chunk)
    p99 = re.search(r"p99=(\d+ms)", chunk)
    failed = re.search(r"'failed':\s*(\d+)", chunk)
    timed_out = re.search(r"'timed_out':\s*(\d+)", chunk)
    f_count = int(failed.group(1)) if failed else -1
    t_count = int(timed_out.group(1)) if timed_out else -1
    return {
        "wall": wall.group(1) if wall else "?",
        "rps": rps.group(1) if rps else "?",
        "p50": p50.group(1) if p50 else "?",
        "p99": p99.group(1) if p99 else "?",
        "q": q.group(1) if q else "?",
        "err": f"{f_count}f/{t_count}t",
    }


def _run_one(
    cmd_args: list[str],
    n_workers: int,
    connections: int,
    preseed: bool,
    tag: str,
) -> str:
    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend"), "QUEUE_BACKEND": "redis"}
    procs: list[subprocess.Popen] = []
    try:
        for i in range(n_workers):
            log_file = open(f"/tmp/bench_{tag}_w{i}.log", "w")  # noqa: SIM115
            p = subprocess.Popen(
                [PYTHON, *cmd_args],
                cwd=str(ROOT),
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
            )
            procs.append(p)

        time.sleep(2.0)
        stress_cmd = [
            PYTHON,
            str(ROOT / "benchmark/stress_test.py"),
            "--connections",
            str(connections),
            "--timeout",
            "900",
        ]
        if preseed:
            stress_cmd.append("--preseed-extractors")

        res = subprocess.run(stress_cmd, cwd=str(ROOT), capture_output=True, text=True)
        return res.stdout + "\n" + res.stderr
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
        time.sleep(1.0)


def main() -> None:
    _cleanup_stray()

    RESULTS_MD.write_text(
        "# Benchmark Results (vLLM Qwen2.5-7B-AWQ)\n\n"
        "## Part A: vLLM Cold-Start LLM Calls (500 Unique Connections, 3 & 6 Workers)\n\n"
        "| Config | Workers | Cold Start Wall | Throughput | p50 / p99 | Errors |\n"
        "|---|---:|---|---|---|---|\n",
        encoding="utf-8",
    )

    # Part A: LLM Cold Start with 3 and 6 workers (using All 3 Combined)
    for n_w in (3, 6):
        print(f"[Part A] vLLM Cold Start (500 conns): All 3 Combined x {n_w} workers ...", flush=True)
        out = _run_one(
            ["benchmark/experiments/worker_all_opts.py", "--concurrency", "8"],
            n_workers=n_w,
            connections=500,
            preseed=False,
            tag=f"llm_{n_w}w",
        )
        r1 = _parse_round(out, "Round 1: Cold Start")
        row = f"| All 3 Combined (8) | {n_w} | {r1['wall']} | {r1['rps']}/s | {r1['p50']} / {r1['p99']} | {r1['err']} |\n"
        with RESULTS_MD.open("a", encoding="utf-8") as f:
            f.write(row)
        print(f"  -> {row.strip()}", flush=True)

    # Part B: 500-connection steady-state matrix (5 configs x 1, 3, 6 workers = 15 runs)
    with RESULTS_MD.open("a", encoding="utf-8") as f:
        f.write(
            "\n## Part B: 500-Connection Steady-State Matrix (5 Configs x 1, 3, 6 Workers)\n\n"
            "| Config | Workers | Unchanged (jobs/s / p50 / p99 / Q) | Mutated (jobs/s / p50 / p99 / Q) | Errors |\n"
            "|---|---:|---|---|---|\n"
        )

    idx = 0
    for label, cmd_args in CONFIGS:
        for n_w in (1, 3, 6):
            idx += 1
            print(f"[Part B {idx}/15] 500 conns: {label} x {n_w} worker(s) ...", flush=True)
            out = _run_one(
                cmd_args,
                n_workers=n_w,
                connections=500,
                preseed=True,
                tag=f"ss_{idx}_{n_w}w",
            )
            r2 = _parse_round(out, "Round 2: Unchanged")
            r3 = _parse_round(out, "Round 3: Mutated")
            row = (
                f"| {label} | {n_w} "
                f"| {r2['rps']}/s / {r2['p50']} / {r2['p99']} / Q:{r2['q']} "
                f"| {r3['rps']}/s / {r3['p50']} / {r3['p99']} / Q:{r3['q']} "
                f"| {r3['err']} |\n"
            )
            with RESULTS_MD.open("a", encoding="utf-8") as f:
                f.write(row)
            print(f"  -> {row.strip()}", flush=True)

    print(f"\nAll benchmarks complete! Results saved to {RESULTS_MD}", flush=True)


if __name__ == "__main__":
    main()
