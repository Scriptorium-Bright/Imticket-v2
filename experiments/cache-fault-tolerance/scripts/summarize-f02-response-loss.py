"""Create a CSV index from immutable F02 raw run records."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "experiments/cache-fault-tolerance/raw-results/f02-response-loss"
OUTPUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f02-response-loss-summary.csv"
FIELDS = ["version", "mode", "isolation", "run_id", "status", "included_in_three_run_matrix",
          "client_response_read", "upstream_status", "upstream_response_bytes", "idempotency_rows",
          "reservation_status", "seat_status", "seat_map_status", "first_replay_id",
          "second_replay_id", "projection_jobs_pending", "raw_result"]


def main():
    rows = []
    for version_dir in sorted(RAW.glob("v*")):
        for result_path in sorted(version_dir.glob("RC/*/result.json")):
            report = json.loads(result_path.read_text())
            attempts = report.get("attempts", [])
            verdict = report.get("verdict")
            if verdict and all(verdict.values()):
                status, included = "PASS", "yes"
                committed = report["stages"]["response_lost_commit"]
                replay = report["stages"]["same_key_replay"]
                proxy = committed["proxy"]
                db = replay["database"]
                client_read = False
                seat_map = replay["seat_map_status"]
                first_id, second_id = replay["first_reservation_id"], replay["second_reservation_id"]
                pending = replay["projection_drain"]["pending"]
            else:
                # The first harness sent the disconnect directly to Nginx. Nginx
                # returned 499 and cancelled work upstream; preserve it but exclude it.
                status, included = "INCONCLUSIVE_INITIAL_HARNESS", "no"
                attempt = attempts[0] if attempts else {}
                proxy = attempt.get("proxy", {})
                db = attempt.get("database_after_wait", {})
                client_read = attempt.get("client", {}).get("client_response_read")
                seat_map = first_id = second_id = pending = ""
            rows.append({"version": version_dir.name, "mode": report.get("mode"),
                "isolation": report.get("isolation", "RC"),
                "run_id": result_path.parent.name, "status": status,
                "included_in_three_run_matrix": included, "client_response_read": client_read,
                "upstream_status": proxy.get("upstream_status", ""),
                "upstream_response_bytes": proxy.get("upstream_response_bytes", ""),
                "idempotency_rows": db.get("idempotency_rows", ""),
                "reservation_status": db.get("reservation_status", ""),
                "seat_status": db.get("seat_status", ""), "seat_map_status": seat_map,
                "first_replay_id": first_id, "second_replay_id": second_id,
                "projection_jobs_pending": pending,
                "raw_result": str(result_path.relative_to(ROOT))})
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} F02 evidence rows to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
