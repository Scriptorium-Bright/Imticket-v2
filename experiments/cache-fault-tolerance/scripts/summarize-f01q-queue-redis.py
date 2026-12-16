"""Create a CSV index from immutable F01-Q raw run records."""

import csv
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "experiments/cache-fault-tolerance/raw-results/f01q-queue-redis"
OUTPUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f01q-queue-redis-summary.csv"
FIELDS = ["version", "mode", "isolation", "run_id", "status", "included_in_three_run_matrix",
          "booking_http_during_outage", "new_join_http_during_outage", "no_db_change_during_outage",
          "old_permit_after_restart", "new_entry_after_restart", "reservation_id", "replay_id",
          "reservation_status", "seat_status", "seat_map_status", "projection_jobs_pending",
          "redis_restart_to_ping_seconds", "raw_result"]


def elapsed(start, end):
    if not start or not end:
        return ""
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()


def main():
    rows = []
    for version_dir in sorted(RAW.glob("v*")):
        for result_path in sorted(version_dir.glob("RC/*/result.json")):
            report = json.loads(result_path.read_text())
            stages = report.get("stages", {})
            verdict = report.get("verdict")
            if verdict and all(verdict.values()):
                status, included = "PASS", "yes"
                outage = stages["booking_during_outage"]
                join = stages["new_join_during_outage"]
                db = stages["database_during_outage"]
                after = stages["recovered_booking"]
                redis_ready = elapsed(stages.get("redis_restart_requested_at"),
                                      stages.get("redis_ready_after_restart", {}).get("observed_at"))
                reservation_id, replay_id = after["reservation_id"], after["replay_id"]
                final_db, map_status = after["database"], after["seat_map_status"]
                pending = after["projection_drain"]["pending"]
            else:
                status, included = "INCONCLUSIVE_INITIAL_QUEUE_GATE_SETUP", "no"
                outage = join = db = after = {}
                redis_ready = reservation_id = replay_id = map_status = pending = ""
                final_db = {}
            rows.append({"version": version_dir.name, "mode": report.get("mode"),
                "isolation": report.get("isolation", "RC"), "run_id": result_path.parent.name,
                "status": status, "included_in_three_run_matrix": included,
                "booking_http_during_outage": outage.get("http_status", ""),
                "new_join_http_during_outage": join.get("http_status", ""),
                "no_db_change_during_outage": (db.get("idempotency_rows") == 0
                    and db.get("reservation_status") == "MISSING" and db.get("seat_status") == "AVAILABLE")
                    if db else "",
                "old_permit_after_restart": stages.get("admission_after_restart", {}).get("body", {}).get("state", ""),
                "new_entry_after_restart": stages.get("new_entry_after_restart", {}).get("body", {}).get("state", ""),
                "reservation_id": reservation_id, "replay_id": replay_id,
                "reservation_status": final_db.get("reservation_status", ""),
                "seat_status": final_db.get("seat_status", ""), "seat_map_status": map_status,
                "projection_jobs_pending": pending, "redis_restart_to_ping_seconds": redis_ready,
                "raw_result": str(result_path.relative_to(ROOT))})
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} F01-Q evidence rows to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
