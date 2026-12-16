#!/usr/bin/env python3
"""Regenerate the V2 MySQL booking-delay CSV from immutable result JSON files."""

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "experiments/cache-fault-tolerance/raw-results/v2-booking-write-delay/v2/RC"
OUTPUT = ROOT / "experiments/cache-fault-tolerance/processed-results/v2-booking-write-delay.csv"

FIELDS = [
    "delay_ms", "repeat", "artifact", "record_status", "fatal_error",
    "baseline_booking_ms", "baseline_http_success", "delayed_booking_ms",
    "delayed_http_success", "delayed_reconciled", "same_key_replay_same_reservation",
    "idempotency_rows", "idempotency_status", "reservation_status", "physical_seat_status",
    "seat_links", "baseline_map_status", "delayed_map_status", "write_through_updated_delta",
    "write_through_cold_delta", "hikari_timeout_delta", "hikari_pending_peak",
    "mysql_global_deltas_json", "qdisc_after_cleanup", "qdisc_restored",
    "fixture_cleanup", "safety_passed", "request_path_passed",
]


def metric(lines, name, outcome):
    for line in lines or []:
        if line.startswith(name) and f'outcome="{outcome}"' in line:
            try:
                return float(line.rsplit(" ", 1)[1])
            except (ValueError, IndexError):
                return None
    return 0.0


def booking_db(booking):
    return (booking or {}).get("database") or {}


def make_row(path):
    data = json.loads(path.read_text())
    stages = data.get("stages", {})
    verdict = data.get("verdict", {})
    fatal = data.get("fatal_error")
    baseline = stages.get("baseline_booking", {})
    delayed = stages.get("delayed_booking", {})
    replay = stages.get("same_key_replay_after_delay", {})
    db = booking_db(delayed)
    samples = stages.get("delayed_hikari_samples", [])
    pending_values = [
        item["values"].get("hikaricp_connections_pending")
        for item in samples
        if isinstance(item, dict) and isinstance(item.get("values"), dict)
        and item["values"].get("hikaricp_connections_pending") is not None
    ]
    before = stages.get("prometheus_before_delay", [])
    after = stages.get("prometheus_after_delay", [])
    hikari_before = stages.get("hikari_before_delay", {}).get("hikaricp_connections_timeout_total")
    hikari_after = stages.get("hikari_after_reconciliation", {}).get("hikaricp_connections_timeout_total")
    timeout_delta = None if hikari_before is None or hikari_after is None else hikari_after - hikari_before
    qdisc = stages.get("qdisc_cleanup", {})
    map_after = stages.get("map_after_delay_delayed_seat", {})
    replay_matches = (
        replay.get("http_success") is True
        and replay.get("reservation_id") == delayed.get("reservation_id")
    ) if replay else None
    if fatal:
        status = "HARNESS_FAILURE"
    elif verdict.get("safety_passed") and verdict.get("request_path_passed"):
        status = "QUALIFIED_PASS"
    else:
        status = "CHECK_REQUIRED"

    return {
        "delay_ms": data.get("delay_ms"),
        "repeat": data.get("repeat"),
        "artifact": str(path.parent.relative_to(ROOT)),
        "record_status": status,
        "fatal_error": "" if not fatal else f"{fatal.get('type')}: {fatal.get('message')}",
        "baseline_booking_ms": (baseline.get("client_elapsed_ms") if baseline else None),
        "baseline_http_success": baseline.get("http_success"),
        "delayed_booking_ms": delayed.get("client_elapsed_ms"),
        "delayed_http_success": delayed.get("http_success"),
        "delayed_reconciled": verdict.get("delayed_booking_reconciled"),
        "same_key_replay_same_reservation": replay_matches,
        "idempotency_rows": db.get("idempotency_rows"),
        "idempotency_status": db.get("idempotency_status"),
        "reservation_status": db.get("reservation_status"),
        "physical_seat_status": db.get("seat_status"),
        "seat_links": db.get("seat_links"),
        "baseline_map_status": stages.get("baseline_map_after_booking", {}).get("status"),
        "delayed_map_status": map_after.get("status"),
        "write_through_updated_delta": metric(after, "seat_cache_operations_total", "write_through_updated")
        - metric(before, "seat_cache_operations_total", "write_through_updated"),
        "write_through_cold_delta": metric(after, "seat_cache_operations_total", "write_through_cold")
        - metric(before, "seat_cache_operations_total", "write_through_cold"),
        "hikari_timeout_delta": timeout_delta,
        "hikari_pending_peak": max(pending_values) if pending_values else None,
        "mysql_global_deltas_json": json.dumps(data.get("mysql_delay_delta", {}), sort_keys=True),
        "qdisc_after_cleanup": qdisc.get("qdisc_after_cleanup"),
        "qdisc_restored": qdisc.get("restored_to_noqueue"),
        "fixture_cleanup": (
            (path.parent / "operator-cleanup.txt").read_text().strip().splitlines()[0].split("=", 1)[1]
            if (path.parent / "operator-cleanup.txt").exists()
            else "not-created" if fatal and not data.get("identity")
            else data.get("fixture_cleanup")
        ),
        "safety_passed": verdict.get("safety_passed"),
        "request_path_passed": verdict.get("request_path_passed"),
    }


def main():
    paths = sorted(SOURCE.glob("delay-*/*/result.json"))
    if not paths:
        raise SystemExit(f"No V2 booking-delay result files found under {SOURCE}")
    rows = [make_row(path) for path in paths]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} records to {OUTPUT}")


if __name__ == "__main__":
    main()
