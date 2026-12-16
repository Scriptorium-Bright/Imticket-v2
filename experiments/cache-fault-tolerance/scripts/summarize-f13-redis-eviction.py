#!/usr/bin/env python3
"""Summarize qualified F13 Redis eviction/write-rejection trials."""

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction"
OUTPUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f13-seat-redis-eviction-summary.csv"
VERSIONS = {"v1": "CACHE_ASIDE", "v2": "WRITE_THROUGH", "v3": "WRITE_BACK", "v4": "COALESCING"}
POLICIES = ("allkeys-lru", "noeviction")
FIELDS = ["policy", "version", "mode", "repeat", "isolation", "pressure_errors",
          "evictions_delta", "cache_data_evicted_before_ttl", "cache_data_exists_after_pressure",
          "stale_map_observed", "reservation_status", "physical_seat_status",
          "projection_jobs_pending", "map_after_ttl", "all_gates_pass", "fixture_cleanup",
          "raw_result_path"]


def main():
    rows, errors = [], []
    for policy in POLICIES:
        for version, mode in VERSIONS.items():
            paths = sorted(RAW.joinpath(policy, version, "RC").glob("*/result.json"))
            qualified = [(path, json.loads(path.read_text())) for path in paths
                         if "verdict" in json.loads(path.read_text())]
            if len(qualified) != 3:
                errors.append(f"{policy}/{version}: expected 3 qualified trials; found {len(qualified)}")
            for path, report in qualified:
                observation = report.get("pressure_observation", {})
                database = report.get("database_after_projection_drain", {})
                rows.append({
                    "policy": policy, "version": version, "mode": mode,
                    "repeat": report.get("repeat"), "isolation": report.get("isolation"),
                    "pressure_errors": report.get("pressure", {}).get("errors"),
                    "evictions_delta": observation.get("evictions_delta"),
                    "cache_data_evicted_before_ttl": observation.get("cache_data_evicted_before_ttl"),
                    "cache_data_exists_after_pressure": observation.get("cache_data_exists_after_pressure"),
                    "stale_map_observed": report.get("stale_map_observed"),
                    "reservation_status": database.get("reservation_status"),
                    "physical_seat_status": database.get("seat_status"),
                    "projection_jobs_pending": database.get("pending_projection_jobs"),
                    "map_after_ttl": report.get("map_after_ttl", {}).get("seat_status"),
                    "all_gates_pass": all(report["verdict"].values()),
                    "fixture_cleanup": report.get("fixture_cleanup"),
                    "raw_result_path": str(path.relative_to(ROOT)),
                })
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({len(rows)} runs)")
    for policy in POLICIES:
        for version in VERSIONS:
            group = [row for row in rows if row["policy"] == policy and row["version"] == version]
            passed = sum(row["all_gates_pass"] for row in group)
            stale = sum(row["stale_map_observed"] is True for row in group)
            print(f"{policy}/{version}: gates={passed}/3; immediate stale={stale}/3")
            if passed != 3:
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

