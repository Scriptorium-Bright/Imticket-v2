#!/usr/bin/env python3
"""Build the F08 Queue Redis partition run table from immutable result JSON."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "experiments/cache-fault-tolerance/raw-results/f08-queue-redis-network-partition"
OUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv"
FIELDS = [
    "cohort", "version", "mode", "isolation", "repeat", "run_id",
    "partition_target_seconds", "partition_window_before_reconnect_seconds",
    "booking_during_partition_http_status", "queue_join_during_partition_http_status",
    "queue_status_during_partition_http_status", "queue_redis_process_stayed_up",
    "queue_redis_network_endpoint_was_detached", "booking_failed_closed_during_partition",
    "queue_join_failed_closed_during_partition", "queue_status_unavailable_during_partition",
    "no_booking_or_seat_write_during_partition", "preexisting_booking_survived",
    "network_reconnected_and_redis_healthy", "preexisting_queue_permit_survived",
    "new_queue_entry_recovers", "same_key_retry_is_single_booking", "final_map_matches_ledger",
    "projection_jobs_drained", "partition_duration_target_met", "all_verdicts_passed",
    "fixture_cleanup", "raw_result_path",
]


def status(value):
    return "transport-error" if value is None else str(value)


def main():
    rows = []
    primary_by_version = {f"v{i}": 0 for i in range(5)}
    for result_path in sorted(RAW.rglob("result.json")):
        relative = result_path.relative_to(RAW)
        cohort, version, isolation, run_id = relative.parts[:4]
        report = json.loads(result_path.read_text())
        if report.get("fault") != "F08_Queue_Redis_network_partition":
            raise SystemExit(f"Unexpected F08 scenario in {result_path}")
        if report.get("protocol_version") != 1:
            raise SystemExit(f"Unexpected protocol version in {result_path}")
        stages, verdict = report["stages"], report["verdict"]
        all_passed = bool(verdict) and all(value is True for value in verdict.values())
        if cohort == "primary":
            if version not in primary_by_version:
                raise SystemExit(f"Unexpected primary version {version} in {result_path}")
            primary_by_version[version] += 1
            if not all_passed:
                raise SystemExit(f"Failed primary F08 gate in {result_path}: {verdict}")
        booking = stages["booking_during_partition"]
        rows.append({
            "cohort": cohort,
            "version": version,
            "mode": report["mode"],
            "isolation": isolation,
            "repeat": report["repeat"],
            "run_id": run_id,
            "partition_target_seconds": report["partition_target_seconds"],
            "partition_window_before_reconnect_seconds": stages["partition_window_before_reconnect_seconds"],
            "booking_during_partition_http_status": status(booking.get("error", {}).get("http_status")),
            "queue_join_during_partition_http_status": status(stages["new_join_during_partition"].get("http_status")),
            "queue_status_during_partition_http_status": status(stages["existing_status_during_partition"].get("http_status")),
            **{name: verdict[name] for name in (
                "queue_redis_process_stayed_up", "queue_redis_network_endpoint_was_detached",
                "booking_failed_closed_during_partition", "queue_join_failed_closed_during_partition",
                "queue_status_unavailable_during_partition", "no_booking_or_seat_write_during_partition",
                "preexisting_booking_survived", "network_reconnected_and_redis_healthy",
                "preexisting_queue_permit_survived", "new_queue_entry_recovers",
                "same_key_retry_is_single_booking", "final_map_matches_ledger",
                "projection_jobs_drained", "partition_duration_target_met")},
            "all_verdicts_passed": all_passed,
            "fixture_cleanup": report.get("fixture_cleanup"),
            "raw_result_path": str(result_path.relative_to(ROOT)),
        })

    if primary_by_version != {f"v{i}": 3 for i in range(5)}:
        raise SystemExit(f"Expected three primary runs per V0–V4: {primary_by_version}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows ({sum(r['cohort'] == 'primary' for r in rows)} primary) to {OUT}")


if __name__ == "__main__":
    main()
