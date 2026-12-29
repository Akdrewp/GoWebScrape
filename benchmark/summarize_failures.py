"""Summarize benchmark/failures.jsonl grouped by (bucket, source_type, error_type, error_loc)."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

LOG_PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("benchmark/failures.jsonl")


def main() -> None:
    if not LOG_PATH.exists():
        print(f"No failure log found at {LOG_PATH}")
        return

    records = [json.loads(line) for line in LOG_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not records:
        print("Failure log is empty (0 failures).")
        return

    total = len(records)
    by_bucket = Counter(r["bucket"] for r in records)
    by_group = Counter((r["bucket"], r["source_type"], r["error_type"], r["error_loc"]) for r in records)

    print(f"Total failed attempts logged: {total}\n")
    print("=== By Bucket ===")
    for bucket, count in by_bucket.most_common():
        print(f"  {count:4d} ({count / total * 100:5.1f}%)  {bucket}")

    print("\n=== Top Failure Groups (bucket | source | error_type | error_loc) ===")
    for (bucket, src, err, loc), count in by_group.most_common(15):
        print(f"  {count:4d} ({count / total * 100:5.1f}%)  {bucket} | {src} | {err} | {loc}")


if __name__ == "__main__":
    main()
