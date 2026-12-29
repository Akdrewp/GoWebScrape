"""Generate benchmark/benchmark_500.png from the 500-connection 5x3 matrix results."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

OUT_PATH = Path(__file__).resolve().parent / "benchmark_500.png"

CONFIGS = ["Baseline", "Concurrency\n(8)", "HTTP Pool", "Batched DB", "All 3\nCombined"]

# Mutated Content Burst throughput (jobs/s) at 500 unique connections
THROUGHPUT = {
    "1 Worker": [34.1, 74.7, 65.2, 45.6, 113.8],
    "3 Workers": [71.2, 97.4, 103.9, 85.7, 110.7],
    "6 Workers": [95.7, 97.2, 115.3, 108.9, 110.1],
}

# Median per-job latency (p50 ms) for Mutated Content Burst
P50_MS = {
    "1 Worker": [13, 33, 1, 11, 6],
    "3 Workers": [14, 40, 1, 12, 8],
    "6 Workers": [18, 65, 3, 16, 20],
}

COLORS = ["#64748b", "#3b82f6", "#10b981"]


def main() -> None:
    plt.style.use("seaborn-v0_8-whitegrid")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5), dpi=150)

    x = np.arange(len(CONFIGS))
    width = 0.25

    # Panel 1: Throughput (jobs/s)
    for idx, (label, vals) in enumerate(THROUGHPUT.items()):
        bars = ax1.bar(x + (idx - 1) * width, vals, width, label=label, color=COLORS[idx])
        for bar in bars:
            h = bar.get_height()
            ax1.text(
                bar.get_x() + bar.get_width() / 2,
                h + 1.8,
                f"{h:.0f}",
                ha="center",
                va="bottom",
                fontsize=8,
            )

    ax1.set_title("Steady-State Throughput (500 Unique Connections)", fontsize=11, fontweight="bold")
    ax1.set_ylabel("Throughput (jobs / sec)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(CONFIGS, fontsize=9)
    ax1.set_ylim(0, 132)
    ax1.legend(frameon=True)

    # Panel 2: Median Latency (p50 ms)
    for idx, (label, vals) in enumerate(P50_MS.items()):
        bars = ax2.bar(x + (idx - 1) * width, vals, width, label=label, color=COLORS[idx])
        for bar in bars:
            h = bar.get_height()
            ax2.text(
                bar.get_x() + bar.get_width() / 2,
                h + 1.0,
                f"{h}ms",
                ha="center",
                va="bottom",
                fontsize=8,
            )

    ax2.set_title("Median Per-Job Latency (p50 ms, Lower is Better)", fontsize=11, fontweight="bold")
    ax2.set_ylabel("Latency (ms)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(CONFIGS, fontsize=9)
    ax2.set_ylim(0, 76)
    ax2.legend(frameon=True)

    fig.suptitle(
        "AI Webscraper — 500-Connection Worker Optimization Benchmarks (0 Failures / 15,000 Jobs)",
        fontsize=12,
        fontweight="bold",
        y=1.02,
    )
    plt.tight_layout()
    fig.savefig(OUT_PATH, bbox_inches="tight")
    print(f"Saved chart to {OUT_PATH}")


if __name__ == "__main__":
    main()
