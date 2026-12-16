#!/usr/bin/env python3
"""Summarize F08 database network partition probes."""

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "experiments/cache-fault-tolerance/raw-results/f08-mysql-network-partition"
OUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f08-mysql-network-partition-summary.csv"
VERSIONS = {"v0": "OFF", "v1": "CACHE_ASIDE", "v2": "WRITE_THROUGH", "v3": "WRITE_BACK", "v4": "COALESCING"}
FIELDS = ["version", "mode", "repeat", "isolation", "partition_target_seconds",
          "partition_window_before_reconnect_seconds", "partition_probe_seconds", "partition_hold_wait_seconds",
          "partition_target_met", "mysql_process_alive",
          "automatic_recovery", "automatic_recovery_seconds", "manual_restart_required",
          "manual_restart_recovery_seconds", "map_during_partition", "reservation_http_status", "preexisting_status",
          "reservation_error_type", "reservation_exception_class", "request_reached_endpoint",
          "retried_reservation_status", "final_map", "pending_jobs", "all_gates_pass", "raw_result_path"]


def main():
    rows, errors = [], []
    for version, mode in VERSIONS.items():
        paths = sorted(RAW.joinpath(version, "RC").rglob("result.json"))
        qualified = []
        for path in paths:
            report = json.loads(path.read_text())
            if report.get("protocol_version") == 4 and "verdict" in report:
                qualified.append((path, report))
        if len(qualified) != 3:
            errors.append(f"{version}: expected 3 qualified trials; found {len(qualified)}")
        for path, report in qualified:
            outage = report.get("reservation_during_partition", {})
            row = {
                "version": version, "mode": mode, "repeat": report.get("repeat"),
                "isolation": report.get("isolation"),
                "partition_target_seconds": report.get("partition_target_seconds"),
                "partition_window_before_reconnect_seconds": report.get("partition_actual_seconds"),
                "partition_probe_seconds": report.get("partition_probe_seconds"),
                "partition_hold_wait_seconds": report.get("partition_hold_wait_seconds"),
                "partition_target_met": report.get("partition_target_met"),
                "mysql_process_alive": report.get("mysql_process_ping_during_partition"),
                "automatic_recovery": report.get("app_database_recovery", {}).get("recovered"),
                "automatic_recovery_seconds": report.get("app_database_recovery", {}).get("elapsed_seconds"),
                "manual_restart_required": report.get("manual_restart_recovery", {}).get("required"),
                "manual_restart_recovery_seconds": report.get("manual_restart_recovery", {}).get("elapsed_seconds"),
                "map_during_partition": json.dumps(report.get("map_during_partition", {}), sort_keys=True),
                "reservation_http_status": outage.get("error", {}).get("http_status"),
                "reservation_error_type": outage.get("error", {}).get("type"),
                "reservation_exception_class": outage.get("error", {}).get("exception_class"),
                "request_reached_endpoint": outage.get("reached_endpoint"),
                "preexisting_status": report.get("existing_booking_after_reconnect", {}).get("reservation_status"),
                "retried_reservation_status": report.get("recovered_booking", {}).get("database", {}).get("reservation_status"),
                "final_map": json.dumps(report.get("final_map", {}), sort_keys=True),
                "pending_jobs": report.get("projection_drain", {}).get("pending"),
                "all_gates_pass": all(report["verdict"].values()),
                "raw_result_path": str(path.relative_to(ROOT)),
            }
            rows.append(row)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    for version in VERSIONS:
        group = [r for r in rows if r["version"] == version]
        passed = sum(r["all_gates_pass"] for r in group)
        automatic = sum(r["automatic_recovery"] is True for r in group)
        manual = sum(r["manual_restart_required"] is True for r in group)
        print(f"{version}: integrity/recovery gates={passed}/3; automatic app-pool recovery={automatic}/3; app restart required={manual}/3")
        if passed != 3:
            return 1
    print(f"wrote {OUT.relative_to(ROOT)} ({len(rows)} runs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

