"""Stage duplicate projection jobs with reversed timestamps and reconcile current ledger state."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
sys.path.insert(0, str(ROOT / "docs/seat-cache/lab"))

from fixture_cleanup import execute_sql
from common import result_now, write_json
import recovery_probe


def query_jobs():
    output = execute_sql(
        "SELECT JSON_OBJECT('id', id, 'seat_ids', seat_ids, 'created_at', created_at) "
        "FROM seat_projection_job ORDER BY id; SELECT 'F05_JOBS';", "F05_JOBS", 10)
    return [json.loads(line) for line in output.splitlines() if line and line != "F05_JOBS"]


def stage(output_dir):
    output_dir = Path(output_dir).resolve()
    recovery_path = output_dir / "recovery.json"
    recovery_probe.stage(recovery_path)
    identity = json.loads(recovery_path.read_text())["identity"]
    rows = query_jobs()
    expected_seat = str(identity["seat_id"])
    if len(rows) != 2 or any(row["seat_ids"] != expected_seat for row in rows):
        raise RuntimeError(f"Expected two ordered single-seat jobs for {expected_seat}, got {rows}")
    first_id, second_id = (int(rows[0]["id"]), int(rows[1]["id"]))
    # Make created_at order opposite to the worker's explicit id ASC order.
    sql = f"""UPDATE seat_projection_job SET created_at=UTC_TIMESTAMP(6)+INTERVAL 1 DAY WHERE id={first_id};
UPDATE seat_projection_job SET created_at=UTC_TIMESTAMP(6)-INTERVAL 1 DAY WHERE id={second_id};
INSERT INTO seat_projection_job (seat_ids, created_at) VALUES
('{expected_seat}', UTC_TIMESTAMP(6)+INTERVAL 2 DAY),
('{expected_seat}', UTC_TIMESTAMP(6)-INTERVAL 2 DAY);
SELECT 'F05_INJECTED';
"""
    execute_sql(sql, "F05_INJECTED", 10)
    after = query_jobs()
    if len(after) != 4 or [int(row["id"]) for row in after] != sorted(int(row["id"]) for row in after):
        raise RuntimeError(f"Duplicate job injection did not produce four ordered rows: {after}")
    created = [str(row["created_at"]) for row in after]
    report = {
        "scenario": "F05-duplicate-current-ledger-projection-jobs",
        "staged_at": result_now(),
        "identity": identity,
        "initial_jobs": rows,
        "injected_jobs_before_worker_restart": after,
        "jobs_before": len(rows),
        "jobs_after_duplicate_injection": len(after),
        "job_id_order": [int(row["id"]) for row in after],
        "created_at_order_is_not_id_order": created != sorted(created),
        "note": "Jobs contain seat IDs only; they do not carry a desired seat status or a generation/version.",
    }
    if not report["created_at_order_is_not_id_order"]:
        raise RuntimeError("The staged created_at timestamps did not reverse the id ordering")
    write_json(output_dir / "f05-injection.json", report)


def verify(output_dir):
    output_dir = Path(output_dir).resolve()
    injected = json.loads((output_dir / "f05-injection.json").read_text())
    recovery_path = output_dir / "recovery.json"
    recovered = json.loads(recovery_path.read_text())
    identity = recovered["identity"]
    seat_id = int(identity["seat_id"])
    reservation_id = int(identity["reservation_id"])
    order_id = int(identity["order_id"])
    sql = f"""SELECT JSON_OBJECT(
'seat_status', s.seat_status,
'reservation_status', r.reservation_status,
'payment_status', p.status,
'payment_attempts', (SELECT COUNT(*) FROM payment_attempt WHERE payment_order_id=p.id),
'seat_links', (SELECT COUNT(*) FROM reserved_seat WHERE reservation_id=r.id),
'pending_jobs', (SELECT COUNT(*) FROM seat_projection_job))
FROM seat s JOIN reserved_seat rs ON rs.seat_id=s.id
JOIN reservation r ON r.id=rs.reservation_id
JOIN payment_order p ON p.reservation_id=r.id
WHERE s.id={seat_id} AND r.id={reservation_id} AND p.id={order_id};
SELECT 'F05_VERIFY';
"""
    row = json.loads(execute_sql(sql, "F05_VERIFY", 10).splitlines()[0])
    result = {
        "scenario": injected["scenario"],
        "injected_jobs": injected["jobs_after_duplicate_injection"],
        "injection_created_at_order_reversed": injected["created_at_order_is_not_id_order"],
        "worker_repository_order": "id ASC",
        "database_after_drain": row,
        "map_after_drain": recovered.get("rebuilt_map_status"),
        "all_invariants_match": row == {
            "seat_status": "RESERVED", "reservation_status": "CONFIRMED", "payment_status": "APPLIED",
            "payment_attempts": 1, "seat_links": 1, "pending_jobs": 0,
        } and recovered.get("rebuilt_map_status") == "RESERVED",
        "observed_at": result_now(),
        "interpretation_limit": "Duplicate replay and current-ledger projection were exercised. This does not reverse semantic old/new status events because the job schema stores seat IDs only.",
    }
    write_json(output_dir / "f05-verification.json", result)
    if not result["all_invariants_match"]:
        raise RuntimeError(f"F05 reconciliation failed: {result}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in {"stage", "verify"}:
        raise SystemExit("Usage: writeback_job_order_probe.py <stage|verify> <artifact-directory>")
    if sys.argv[1] == "stage":
        stage(sys.argv[2])
    else:
        verify(sys.argv[2])
