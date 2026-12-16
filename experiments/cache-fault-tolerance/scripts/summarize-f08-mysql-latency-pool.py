#!/usr/bin/env python3
"""Build run-level CSV from F08 MySQL egress-delay and Hikari pool evidence."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "experiments/cache-fault-tolerance/raw-results/f08-mysql-latency-pool"
OUTPUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv"
STAGES = {
    "baseline_cold": "mysql_baseline_delta",
    "delayed_cold": "mysql_delayed_delta",
    "recovered_cold": None,
}
FIELDS = [
    "source_run", "cohort", "version", "isolation", "repeat", "stage",
    "fatal_error",
    "configured_egress_delay_ms", "concurrency", "request_count", "success_count",
    "error_count", "throughput_rps", "latency_min_ms", "latency_mean_ms",
    "latency_p50_ms", "latency_p95_ms", "latency_p99_ms", "latency_max_ms", "http_status_counts",
    "hikari_scrape_count", "hikari_scrape_errors", "sampled_active_max",
    "sampled_pending_max", "pool_max", "pool_connection_timeout_ms", "pool_wait_observed", "connection_timeout_delta",
    "mysql_com_select_delta", "innodb_rows_read_delta",
    "innodb_buffer_pool_read_requests_delta", "innodb_buffer_pool_reads_delta",
    "database_seats_unchanged", "projection_queue_empty",
    "qdisc_restored_to_noqueue", "safety_gates_passed", "burst_fully_successful",
]


def main():
    paths = sorted(RAW.glob("**/result.json"))
    if not paths:
        raise SystemExit(f"No F08 MySQL latency result JSON found under {RAW}")
    rows = []
    for path in paths:
        result = json.loads(path.read_text())
        parts = path.relative_to(RAW).parts
        if len(parts) < 6:
            raise ValueError(f"Unexpected result path: {path}")
        cohort, version, isolation = parts[:3]
        stages = result.get("stages", {})
        for stage, delta_name in STAGES.items():
            observed = stages.get(stage)
            if observed is None:
                continue
            burst = observed["burst"]
            latency = burst["latency_ms"]
            hikari = observed["hikari_max_during_burst"]
            samples = observed.get("hikari_samples", [])
            if delta_name:
                mysql_delta = result["stages"].get(delta_name, {})
            elif "mysql_status_after_recovery" in result["stages"]:
                before = stages.get("mysql_status_after_delay", {})
                after = stages.get("mysql_status_after_recovery", {})
                mysql_delta = {key: after[key] - before[key] for key in before.keys() & after.keys()}
            else:
                mysql_delta = {}
            rows.append({
                "source_run": str(path.relative_to(ROOT).parent),
                "cohort": cohort,
                "version": version.upper(),
                "isolation": isolation,
                "repeat": result["repeat"],
                "stage": stage,
                "fatal_error": (result.get("fatal_error") or {}).get("message", ""),
                "configured_egress_delay_ms": result["injected_egress_delay_ms"] if stage == "delayed_cold" else 0,
                "concurrency": result["concurrency"],
                "request_count": burst["request_count"],
                "success_count": burst["success_count"],
                "error_count": burst["error_count"],
                "throughput_rps": burst["throughput_rps"],
                "latency_min_ms": latency["min"],
                "latency_mean_ms": latency["mean"],
                "latency_p50_ms": latency["p50"],
                "latency_p95_ms": latency["p95"],
                "latency_p99_ms": latency["p99"],
                "latency_max_ms": latency["max"],
                "http_status_counts": json.dumps(burst.get("status_counts", {}), sort_keys=True),
                "hikari_scrape_count": sum("metrics" in sample for sample in samples),
                "hikari_scrape_errors": sum("error" in sample for sample in samples),
                "sampled_active_max": hikari.get("hikaricp_connections_active"),
                "sampled_pending_max": hikari.get("hikaricp_connections_pending"),
                "pool_max": hikari.get("hikaricp_connections_max"),
                "pool_connection_timeout_ms": result.get("pool_configuration", {}).get("connection_timeout_ms"),
                "pool_wait_observed": observed.get("pool_wait_observed"),
                "connection_timeout_delta": observed.get("connection_timeout_delta"),
                "mysql_com_select_delta": mysql_delta.get("Com_select"),
                "innodb_rows_read_delta": mysql_delta.get("Innodb_rows_read"),
                "innodb_buffer_pool_read_requests_delta": mysql_delta.get("Innodb_buffer_pool_read_requests"),
                "innodb_buffer_pool_reads_delta": mysql_delta.get("Innodb_buffer_pool_reads"),
                "database_seats_unchanged": result.get("verdict", {}).get("database_seats_unchanged"),
                "projection_queue_empty": result.get("verdict", {}).get("projection_queue_empty"),
                "qdisc_restored_to_noqueue": stages.get("latency_qdisc_cleanup", {}).get("restored_to_noqueue"),
                "safety_gates_passed": not result.get("fatal_error")
                    and bool(result.get("verdict"))
                    and all(result["verdict"].values()),
                "burst_fully_successful": set(STAGES).issubset(stages)
                    and all(stages[stage_name]["burst"]["success_count"] == result["concurrency"]
                            for stage_name in STAGES),
            })
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} stage rows from {len(paths)} immutable runs to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
