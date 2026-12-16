"""Create a compact F12 summary from preserved raw run JSON."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "experiments/cache-fault-tolerance/raw-results/f12-writeback-transition-order"
DEST = ROOT / "experiments/cache-fault-tolerance/processed-results/f12-writeback-transition-order-summary.csv"
FIELDS = ["version", "mode", "isolation", "repeat", "initial_transition_jobs", "jobs_after_duplicates",
          "timestamps_reversed", "worker_drain_seconds", "expired_reservation", "confirmed_reservation",
          "payment_order", "active_reservations", "active_seat_links", "attempt_rows", "verified_attempts",
          "physical_seat", "public_map", "pending_jobs", "passed_gates", "total_gates", "all_gates_passed",
          "source_result_json"]


def rows():
    for path in sorted(SOURCE.glob("v*/RC/*/result.json")):
        result = json.loads(path.read_text())
        final = result.get("database_after_drain", {})
        verdict = result.get("verdict", {})
        yield {
            "version": result.get("version", path.parts[-4]), "mode": result.get("mode", ""),
            "isolation": result.get("isolation", ""), "repeat": result.get("repeat", ""),
            "initial_transition_jobs": len(result.get("job_order_injection", {}).get("original_jobs", [])),
            "jobs_after_duplicates": len(result.get("job_order_injection", {}).get("jobs_before_worker_restart", [])),
            "timestamps_reversed": result.get("job_order_injection", {}).get("created_at_descending_in_id_order", False),
            "worker_drain_seconds": result.get("worker_drain_elapsed_seconds", ""),
            "expired_reservation": final.get("expired_reservation_status", ""),
            "confirmed_reservation": final.get("confirmed_reservation_status", ""),
            "payment_order": final.get("payment_order_status", ""),
            "active_reservations": final.get("active_reservations_for_seat", ""),
            "active_seat_links": final.get("active_seat_links_for_seat", ""),
            "attempt_rows": final.get("payment_attempt_rows", ""),
            "verified_attempts": final.get("verified_attempt_rows", ""),
            "physical_seat": final.get("physical_seat", ""),
            "public_map": result.get("stages", {}).get("map_after_worker_replay", ""),
            "pending_jobs": final.get("pending_jobs_for_seat", ""),
            "passed_gates": sum(value is True for value in verdict.values()),
            "total_gates": len(verdict), "all_gates_passed": bool(verdict) and all(verdict.values()),
            "source_result_json": path.relative_to(ROOT).as_posix(),
        }


def main():
    DEST.parent.mkdir(parents=True, exist_ok=True)
    result_rows = list(rows())
    with DEST.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(result_rows)
    print(f"Wrote {len(result_rows)} F12 rows to {DEST.relative_to(ROOT)}")
    print(f"Passed: {sum(row['all_gates_passed'] for row in result_rows)}/{len(result_rows)}")


if __name__ == "__main__":
    main()
