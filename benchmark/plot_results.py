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
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(16, 5), dpi=150)

    x = np.arange(len(CONFIGS))
    width = 0.25

    # Panel 1: Steady-State Throughput (jobs/s)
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
                fontsize=7.5,
            )

    ax1.set_title("Steady-State Throughput (500 Conns)", fontsize=10.5, fontweight="bold")
    ax1.set_ylabel("Throughput (jobs / sec)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(CONFIGS, fontsize=8.5)
    ax1.set_ylim(0, 132)
    ax1.legend(frameon=True, fontsize=8)

    # Panel 2: Median Per-Job Latency (p50 ms)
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
                fontsize=7.5,
            )

    ax2.set_title("Steady-State Median Latency (p50 ms)", fontsize=10.5, fontweight="bold")
    ax2.set_ylabel("Latency (ms)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(CONFIGS, fontsize=8.5)
    ax2.set_ylim(0, 76)
    ax2.legend(frameon=True, fontsize=8)

    # Panel 3: vLLM Cold-Start & Tuned Tail Latency (p50 vs p99)
    p3_labels = ["vLLM Cold\n(3w)", "vLLM Cold\n(6w)", "Cached\n(3w)", "Cached\n(6w)"]
    p3_x = np.arange(len(p3_labels))
    p50_sec = [4.765, 4.782, 0.009, 0.021]
    p99_sec = [7.444, 7.530, 1.909, 2.171]

    b1 = ax3.bar(p3_x - 0.18, p50_sec, 0.36, label="p50", color="#3b82f6")
    b2 = ax3.bar(p3_x + 0.18, p99_sec, 0.36, label="p99 (tail)", color="#ef4444")
    for bar in list(b1) + list(b2):
        h = bar.get_height()
        lbl = f"{h:.2f}s" if h >= 0.1 else f"{int(h * 1000)}ms"
        ax3.text(bar.get_x() + bar.get_width() / 2, h + 0.15, lbl, ha="center", va="bottom", fontsize=7.5)

    ax3.set_title("p50 vs. p99 Tail Latency (500 Conns)", fontsize=10.5, fontweight="bold")
    ax3.set_ylabel("Latency (seconds)")
    ax3.set_xticks(p3_x)
    ax3.set_xticklabels(p3_labels, fontsize=8.5)
    ax3.set_ylim(0, 8.8)
    ax3.legend(frameon=True, fontsize=8)

    fig.suptitle(
        "AI Webscraper — 500-Connection Benchmarks (0 Failures / 18,000 Total Jobs)",
        fontsize=12,
        fontweight="bold",
        y=1.02,
    )
    plt.tight_layout()
    fig.savefig(OUT_PATH, bbox_inches="tight")
    print(f"Saved chart to {OUT_PATH}")


if __name__ == "__main__":
    main()
