#!/usr/bin/env python3
"""Rebuild F06 processed CSV and print per-version medians from raw results."""

import csv
import json
import statistics
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "experiments/cache-fault-tolerance/raw-results/f06-cold-cache"
OUTPUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f06-cold-cache-summary.csv"
VERSIONS = {"v0": "OFF", "v1": "CACHE_ASIDE", "v2": "WRITE_THROUGH",
            "v3": "WRITE_BACK", "v4": "COALESCING"}
FIELDS = [
    "version", "mode", "isolation", "repeat", "concurrency", "seat_count",
    "cold_requests", "cold_successes", "cold_errors", "cold_rps",
    "cold_p50_ms", "cold_p95_ms", "cold_p99_ms", "warm_requests", "warm_successes",
    "warm_errors", "warm_rps", "warm_p50_ms", "warm_p95_ms", "warm_p99_ms",
    "mysql_cold_com_select", "mysql_cold_rows_read", "mysql_cold_buffer_pool_reads",
    "mysql_warm_com_select", "mysql_warm_rows_read", "mysql_warm_buffer_pool_reads",
    "redis_cold_hits", "redis_cold_misses", "redis_cold_commands",
    "redis_warm_hits", "redis_warm_misses", "redis_warm_commands",
    "seat_cache_cold_hit_delta", "seat_cache_cold_miss_delta", "seat_cache_cold_fill_delta",
    "seat_cache_warm_hit_delta", "seat_cache_warm_miss_delta", "seat_cache_warm_fill_delta",
    "db_seat_state", "projection_jobs_after", "verdict_pass", "fixture_cleanup",
    "raw_result_path",
]


def metric_counts(lines):
    counts = {}
    for line in lines or []:
        if not line.startswith("seat_cache_operations_total{"):
            continue
        labels, value = line.split("} ", 1)
        outcome = next((part.split("=", 1)[1].strip('"') for part in labels.split(",")
                        if part.startswith("outcome=")), None)
        if outcome:
            counts[outcome] = int(float(value))
    return counts


def metric_phase(before, after):
    left, right = metric_counts(before), metric_counts(after)
    return {key: right.get(key, 0) - left.get(key, 0) for key in set(left) | set(right)}


def get(nested, *keys):
    value = nested
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def row_for(path, version):
    report = json.loads(path.read_text())
    cold, warm = report["cold_burst"], report["warm_burst"]
    cold_metrics = metric_phase(report.get("metrics_before"), report.get("metrics_after_cold"))
    warm_metrics = metric_phase(report.get("metrics_after_cold"), report.get("metrics_after_warm"))
    state = report.get("database_seat_state")
    state_text = json.dumps(state, sort_keys=True, separators=(",", ":")) if state else ""
    passed = bool(report.get("verdict")) and all(report["verdict"].values())
    return {
        "version": version, "mode": report.get("mode"), "isolation": report.get("isolation"),
        "repeat": report.get("repeat"), "concurrency": report.get("concurrency"),
        "seat_count": get(report, "identity", "seat_count"),
        "cold_requests": cold.get("request_count"), "cold_successes": cold.get("success_count"),
        "cold_errors": cold.get("error_count"), "cold_rps": cold.get("throughput_rps"),
        "cold_p50_ms": get(cold, "latency_ms", "p50"), "cold_p95_ms": get(cold, "latency_ms", "p95"),
        "cold_p99_ms": get(cold, "latency_ms", "p99"),
        "warm_requests": warm.get("request_count"), "warm_successes": warm.get("success_count"),
        "warm_errors": warm.get("error_count"), "warm_rps": warm.get("throughput_rps"),
        "warm_p50_ms": get(warm, "latency_ms", "p50"), "warm_p95_ms": get(warm, "latency_ms", "p95"),
        "warm_p99_ms": get(warm, "latency_ms", "p99"),
        "mysql_cold_com_select": get(report, "mysql_cold_delta", "Com_select"),
        "mysql_cold_rows_read": get(report, "mysql_cold_delta", "Innodb_rows_read"),
        "mysql_cold_buffer_pool_reads": get(report, "mysql_cold_delta", "Innodb_buffer_pool_reads"),
        "mysql_warm_com_select": get(report, "mysql_warm_delta", "Com_select"),
        "mysql_warm_rows_read": get(report, "mysql_warm_delta", "Innodb_rows_read"),
        "mysql_warm_buffer_pool_reads": get(report, "mysql_warm_delta", "Innodb_buffer_pool_reads"),
        "redis_cold_hits": get(report, "redis_cold_delta", "keyspace_hits"),
        "redis_cold_misses": get(report, "redis_cold_delta", "keyspace_misses"),
        "redis_cold_commands": get(report, "redis_cold_delta", "total_commands_processed"),
        "redis_warm_hits": get(report, "redis_warm_delta", "keyspace_hits"),
        "redis_warm_misses": get(report, "redis_warm_delta", "keyspace_misses"),
        "redis_warm_commands": get(report, "redis_warm_delta", "total_commands_processed"),
        "seat_cache_cold_hit_delta": cold_metrics.get("hit"),
        "seat_cache_cold_miss_delta": cold_metrics.get("miss"),
        "seat_cache_cold_fill_delta": cold_metrics.get("filled"),
        "seat_cache_warm_hit_delta": warm_metrics.get("hit"),
        "seat_cache_warm_miss_delta": warm_metrics.get("miss"),
        "seat_cache_warm_fill_delta": warm_metrics.get("filled"),
        "db_seat_state": state_text, "projection_jobs_after": report.get("projection_jobs_after", 0),
        "verdict_pass": passed, "fixture_cleanup": report.get("fixture_cleanup"),
        "raw_result_path": str(path.relative_to(ROOT)),
    }


def main():
    rows = []
    missing = []
    for version, mode in VERSIONS.items():
        paths = sorted(RAW.joinpath(version, "RC").glob("*/result.json"))
        valid = [path for path in paths if "verdict" in json.loads(path.read_text())]
        if len(valid) != 3:
            missing.append(f"{version}: expected 3 qualified results; found {len(valid)}")
        rows.extend(row_for(path, version) for path in valid)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    if missing:
        print("\n".join(missing), file=sys.stderr)
        return 1
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({len(rows)} runs)")
    for version in VERSIONS:
        group = [row for row in rows if row["version"] == version]
        vals = lambda key: [float(row[key]) for row in group if row[key] is not None]
        cold_p95, warm_p95 = vals("cold_p95_ms"), vals("warm_p95_ms")
        cold_rows, warm_rows = vals("mysql_cold_rows_read"), vals("mysql_warm_rows_read")
        cold_misses, warm_misses = vals("redis_cold_misses"), vals("redis_warm_misses")
        print(f"{version}: pass={sum(row['verdict_pass'] for row in group)}/3 "
              f"cold_p95_median_ms={statistics.median(cold_p95):.1f} "
              f"warm_p95_median_ms={statistics.median(warm_p95):.1f} "
              f"mysql_rows_read_median_cold/warm={statistics.median(cold_rows):.0f}/{statistics.median(warm_rows):.0f} "
              f"redis_misses_median_cold/warm={statistics.median(cold_misses) if cold_misses else 0:.0f}/"
              f"{statistics.median(warm_misses) if warm_misses else 0:.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
