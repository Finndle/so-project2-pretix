#!/usr/bin/env python3
"""Summarize the P1 10-rep matrix with bootstrap CIs."""

from __future__ import annotations

import csv
import json
import random
import statistics
import sys
from pathlib import Path

CSV = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("results/p1-10reps-20261120-233157.csv")
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("results/p1-10reps-stats.json")
random.seed(42)


def median_ci(values: list[float], n: int = 10000) -> tuple[float, float]:
    meds = []
    for _ in range(n):
        sample = [random.choice(values) for _ in values]
        meds.append(statistics.median(sample))
    meds.sort()
    return meds[int(0.025 * n)], meds[int(0.975 * n)]


def main() -> None:
    rows = list(csv.DictReader(CSV.open(encoding="utf-8-sig")))
    groups = {}
    for row in rows:
        key = (row["config"], int(row["concurrency"]))
        groups.setdefault(key, []).append(row)

    result = {}
    for (config, concurrency), g in sorted(groups.items()):
        tp = [float(r["throughput"]) for r in g]
        p95 = [float(r["p95_ms"]) for r in g]
        tp_ci = median_ci(tp)
        p95_ci = median_ci(p95)
        result[f"{config}/{concurrency}"] = {
            "runs": len(g),
            "success": sum(int(r["success"]) for r in g),
            "orders": sum(int(r["orders"]) for r in g),
            "throughput_median": round(statistics.median(tp), 3),
            "throughput_ci95": [round(x, 3) for x in tp_ci],
            "p95_median_ms": round(statistics.median(p95), 3),
            "p95_ci95_ms": [round(x, 3) for x in p95_ci],
            "throughput_values": [round(x, 3) for x in tp],
            "p95_values": [round(x, 3) for x in p95],
        }
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(OUT)


if __name__ == "__main__":
    main()
