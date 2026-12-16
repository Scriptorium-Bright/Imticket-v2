"""Rebuild the F10 provider-approval/app-crash CSV from immutable run JSON."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "experiments/cache-fault-tolerance/raw-results/f10-payment-reconciliation"
OUTPUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f10-payment-reconciliation-summary.csv"
FIELDS = [
    "version", "isolation", "run_id", "cohort", "repeat", "runner_exit_code",
    "passed_gates", "total_gates", "all_gates_passed", "first_verify_outcome",
    "first_verify_http_status", "provider_paid_after_crash", "payment_order_after_retry",
    "reservation_after_retry", "seat_after_retry", "attempt_rows", "outbox_rows",
    "projection_jobs", "seat_map_after_retry", "app_restart_seconds", "provider_lookup_count",
    "fixture_cleanup",
]


def load_row(path, version, cohort):
    result = json.loads(path.read_text())
    stages = result.get("stages", {})
    verdict = result.get("verdict", {})
    database = stages.get("database_after_reconciliation", {})
    first = stages.get("first_verify_client_outcome", {})
    provider_events = result.get("provider_audit_final", [])
    exit_path = path.parent / "runner-exit-code.txt"
    runner_exit = int(exit_path.read_text().strip()) if exit_path.exists() else ""
    return {
        "version": version.upper(),
        "isolation": result.get("isolation", ""),
        "run_id": path.parent.name,
        "cohort": cohort,
        "repeat": result.get("repeat", ""),
        "runner_exit_code": runner_exit,
        "passed_gates": sum(value is True for value in verdict.values()),
        "total_gates": len(verdict),
        "all_gates_passed": bool(verdict) and all(value is True for value in verdict.values()),
        "first_verify_outcome": first.get("outcome", ""),
        "first_verify_http_status": first.get("http_status", ""),
        "provider_paid_after_crash": stages.get("provider_after_sigkill", {}).get("status") == "PAID",
        "payment_order_after_retry": database.get("payment_order_status", ""),
        "reservation_after_retry": database.get("reservation_status", ""),
        "seat_after_retry": database.get("seat_status", ""),
        "attempt_rows": database.get("payment_attempt_rows", ""),
        "outbox_rows": database.get("confirmation_outbox_rows", ""),
        "projection_jobs": database.get("pending_projection_jobs", ""),
        "seat_map_after_retry": stages.get("seat_map_after_reconciliation", {}).get("status", ""),
        "app_restart_seconds": stages.get("application_restart_elapsed_seconds", ""),
        "provider_lookup_count": sum(event.get("event") == "lookup_started" for event in provider_events),
        "fixture_cleanup": result.get("fixture_cleanup", ""),
    }


def main():
    grouped = {}
    for path in RAW.glob("v*/RC/*/result.json"):
        version = path.parents[2].name
        grouped.setdefault(version, []).append(path)
    rows = []
    for version in sorted(grouped):
        runs = sorted(grouped[version], key=lambda path: path.parent.name)
        primary = set(runs[-3:])
        for path in runs:
            rows.append(load_row(path, version, "primary" if path in primary else "pilot_or_prior"))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    primary_rows = [row for row in rows if row["cohort"] == "primary"]
    print(f"Wrote {OUTPUT.relative_to(ROOT)}: {len(rows)} total, "
          f"{len(primary_rows)} primary, {sum(row['all_gates_passed'] for row in primary_rows)} passing")


if __name__ == "__main__":
    main()
