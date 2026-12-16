#!/usr/bin/env python3
"""Summarize immutable F08 seat-Redis network partition results."""

import csv
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "experiments/cache-fault-tolerance/raw-results/f08-seat-redis-partition"
OUTPUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f08-seat-redis-partition-summary.csv"


def main():
    rows = []
    for result_path in sorted(SOURCE.glob("v*/RC/*/result.json")):
        result = json.loads(result_path.read_text())
        outage_map = result.get("map_during_partition", {})
        recovered_map = result.get("map_after_reconnect", {})
        db = result.get("database_after_recovery", {})
        verdict = result.get("verdict", {})
        def metric_value(snapshot, outcome):
            marker = f'outcome="{outcome}"'
            return next((float(line.rsplit(" ", 1)[1]) for line in (snapshot or []) if marker in line), 0.0)
        fallback_delta = metric_value(result.get("prometheus_after_recovery"), "read_fallback") - metric_value(result.get("prometheus_before_fault"), "read_fallback")
        rows.append({
            "version": result_path.parts[-4],
            "repeat": result.get("repeat"),
            "run_id": result_path.parent.name,
            "partition_probe_seconds": result.get("partition_probe_seconds"),
            "read_fallback_counter_delta": fallback_delta,
            "redis_process_ping": result.get("redis_process_ping_during_partition"),
            "queue_redis_ping": result.get("queue_redis_ping_during_partition"),
            "map_during_partition": outage_map.get("seat_status"),
            "map_after_reconnect": recovered_map.get("seat_status"),
            "reservation_after_recovery": db.get("reservation_status"),
            "physical_seat_after_recovery": db.get("seat_status"),
            "all_verdicts_pass": bool(verdict) and all(verdict.values()),
            "source_result": result_path.relative_to(ROOT).as_posix(),
        })
    if len(rows) != 12:
        raise SystemExit(f"Expected 12 qualified F08 rows; found {len(rows)}")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for version in sorted({row["version"] for row in rows}):
        values = [float(row["partition_probe_seconds"]) for row in rows if row["version"] == version]
        print(f"{version}: runs={len(values)}, pass={sum(row['all_verdicts_pass'] for row in rows if row['version'] == version)}/3, "
              f"partition-to-reconcile median={statistics.median(values):.3f}s, range={min(values):.3f}-{max(values):.3f}s")
    print(f"wrote {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
