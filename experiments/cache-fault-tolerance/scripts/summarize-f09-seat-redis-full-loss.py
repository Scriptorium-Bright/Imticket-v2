#!/usr/bin/env python3
"""Rebuild the processed F09 table from immutable per-run JSON."""

import csv
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "experiments/cache-fault-tolerance/raw-results/f09-seat-redis-full-loss"
OUTPUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f09-seat-redis-full-loss-summary.csv"
VERSIONS = {"v1": "CACHE_ASIDE", "v2": "WRITE_THROUGH", "v3": "WRITE_BACK", "v4": "COALESCING"}
FIELDS = ["version", "mode", "repeat", "isolation", "seat_count", "redis_keys_before_loss",
          "flush_reply", "keys_after_flush", "keys_immediately_after_rebuild", "keys_after_projection_drain",
          "reservation_status", "physical_seat_status", "map_status", "projection_jobs_after",
          "projection_drain_seconds", "verdict_pass", "fixture_cleanup", "raw_result_path"]


def main():
    rows, errors = [], []
    for version, mode in VERSIONS.items():
        paths = sorted(RAW.joinpath(version, "RC").glob("*/result.json"))
        valid = [path for path in paths if "verdict" in json.loads(path.read_text())]
        if len(valid) != 3:
            errors.append(f"{version}: expected 3 qualified results; found {len(valid)}")
        for path in valid:
            report = json.loads(path.read_text())
            database = report.get("database_after_rebuild", {})
            rows.append({"version": version, "mode": mode, "repeat": report.get("repeat"),
                "isolation": report.get("isolation"), "seat_count": 50,
                "redis_keys_before_loss": report.get("redis_keys_before_loss"),
                "flush_reply": report.get("flushdb_reply"),
                "keys_after_flush": report.get("redis_keys_immediately_after_flush"),
                "keys_immediately_after_rebuild": report.get("redis_keys_immediately_after_rebuild"),
                "keys_after_projection_drain": report.get("redis_keys_after_rebuild"),
                "reservation_status": database.get("reservation_status"),
                "physical_seat_status": database.get("seat_status"),
                "map_status": report.get("map_after_loss", {}).get("seat_status"),
                "projection_jobs_after": report.get("projection_drain", {}).get("pending"),
                "projection_drain_seconds": report.get("projection_drain", {}).get("elapsed_seconds"),
                "verdict_pass": all(report["verdict"].values()),
                "fixture_cleanup": report.get("fixture_cleanup"),
                "raw_result_path": str(path.relative_to(ROOT))})
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({len(rows)} runs)")
    for version in VERSIONS:
        group = [row for row in rows if row["version"] == version]
        drain = [float(row["projection_drain_seconds"]) for row in group]
        print(f"{version}: PASS={sum(row['verdict_pass'] for row in group)}/3; "
              f"keys {min(row['redis_keys_before_loss'] for row in group)}–{max(row['redis_keys_before_loss'] for row in group)}→0→2; "
              f"projection drain median={statistics.median(drain)*1000:.1f}ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
