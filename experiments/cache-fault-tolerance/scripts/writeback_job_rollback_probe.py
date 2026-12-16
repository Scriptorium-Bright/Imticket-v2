"""F05 controlled transaction failure at the projection job delete boundary."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
sys.path.insert(0, str(ROOT / "docs/seat-cache/lab"))

from common import result_now, write_json
from fixture_cleanup import execute_sql

TRIGGER = "f05_force_projection_job_delete_failure"


def execute_root_sql(sql, marker):
    container = os.environ.get("K6_DB_CONTAINER", "")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", container):
        raise RuntimeError("K6_DB_CONTAINER must identify the isolated MySQL container")
    command = [
        "docker", "exec", "-i", container, "sh", "-c",
        'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; '
        'exec mysql --batch --skip-column-names --user=root "$MYSQL_DATABASE"',
    ]
    process = subprocess.run(command, input=sql, capture_output=True, text=True, timeout=15)
    if process.returncode or marker not in process.stdout.splitlines():
        raise RuntimeError(f"Scoped MySQL DDL failed: {process.stderr.strip() or 'missing completion marker'}")
    return process.stdout


def snapshot(identity):
    seat_id = int(identity["seat_id"])
    reservation_id = int(identity["reservation_id"])
    order_id = int(identity["order_id"])
    sql = f"""SELECT JSON_OBJECT(
'physical_seat', s.seat_status,
'reservation', r.reservation_status,
'payment', p.status,
'attempts', (SELECT COUNT(*) FROM payment_attempt WHERE payment_order_id=p.id),
'seat_links', (SELECT COUNT(*) FROM reserved_seat WHERE reservation_id=r.id),
'pending_jobs', (SELECT COUNT(*) FROM seat_projection_job))
FROM seat s JOIN reserved_seat rs ON rs.seat_id=s.id
JOIN reservation r ON r.id=rs.reservation_id
JOIN payment_order p ON p.reservation_id=r.id
WHERE s.id={seat_id} AND r.id={reservation_id} AND p.id={order_id};
SELECT 'F05_ROLLBACK_SNAPSHOT';
"""
    return json.loads(execute_sql(sql, "F05_ROLLBACK_SNAPSHOT", timeout=10).splitlines()[0])


def trigger_exists():
    sql = f"""SELECT COUNT(*) FROM information_schema.triggers
WHERE trigger_schema=DATABASE() AND trigger_name='{TRIGGER}';
SELECT 'F05_TRIGGER_EXISTS';
"""
    return int(execute_sql(sql, "F05_TRIGGER_EXISTS", timeout=10).splitlines()[0]) == 1


def inject(output):
    output = Path(output).resolve()
    identity = json.loads((output / "recovery.json").read_text())["identity"]
    if snapshot(identity) != {
        "physical_seat": "AVAILABLE", "reservation": "CONFIRMED", "payment": "APPLIED",
        "attempts": 1, "seat_links": 1, "pending_jobs": 2,
    }:
        raise RuntimeError("Unexpected pre-fault fixture state")
    execute_root_sql(f"DROP TRIGGER IF EXISTS {TRIGGER};\nSELECT 'F05_DROP_OLD_TRIGGER';\n",
                     "F05_DROP_OLD_TRIGGER")
    # The trigger fails after the worker's seat UPDATE but before job DELETE commits.
    execute_root_sql(
        f"CREATE TRIGGER {TRIGGER} BEFORE DELETE ON seat_projection_job "
        "FOR EACH ROW SIGNAL SQLSTATE '45000' "
        "SET MESSAGE_TEXT = 'F05 injected projection transaction rollback';\n"
        "SELECT 'F05_TRIGGER_CREATED';\n",
        "F05_TRIGGER_CREATED",
    )
    report = {
        "scenario": "F05-controlled-projection-transaction-rollback",
        "trigger": TRIGGER,
        "injected_at": result_now(),
        "fault_boundary": "worker seat projection UPDATE completed in transaction; BEFORE DELETE trigger signals SQLSTATE 45000",
        "pre_fault_database": snapshot(identity),
        "trigger_exists": trigger_exists(),
    }
    if not report["trigger_exists"]:
        raise RuntimeError("The F05 failure trigger was not installed")
    write_json(output / "f05-rollback-injection.json", report)


def assert_rollback(output):
    output = Path(output).resolve()
    identity = json.loads((output / "recovery.json").read_text())["identity"]
    database = snapshot(identity)
    report = {
        "scenario": "F05-controlled-projection-transaction-rollback",
        "observed_at": result_now(),
        "trigger_exists": trigger_exists(),
        "database_during_injected_failure": database,
        "atomic_rollback_observed": trigger_exists() and database == {
            "physical_seat": "AVAILABLE", "reservation": "CONFIRMED", "payment": "APPLIED",
            "attempts": 1, "seat_links": 1, "pending_jobs": 2,
        },
        "interpretation_limit": "The test forces a deterministic SQL failure at job deletion after projection UPDATE in one worker transaction; it does not model process kill or uncertain COMMIT acknowledgement.",
    }
    write_json(output / "f05-rollback-assertion.json", report)
    if not report["atomic_rollback_observed"]:
        raise RuntimeError(f"The expected rollback state was not observed: {report}")


def release(output):
    output = Path(output).resolve()
    execute_root_sql(f"DROP TRIGGER IF EXISTS {TRIGGER};\nSELECT 'F05_TRIGGER_DROPPED';\n",
                     "F05_TRIGGER_DROPPED")
    write_json(output / "f05-rollback-release.json", {
        "trigger": TRIGGER, "released_at": result_now(), "trigger_exists_after_drop": trigger_exists(),
    })
    if trigger_exists():
        raise RuntimeError("The F05 failure trigger remains installed")


def verify(output):
    output = Path(output).resolve()
    rollback = json.loads((output / "f05-rollback-assertion.json").read_text())
    released = json.loads((output / "f05-rollback-release.json").read_text())
    recovered = json.loads((output / "recovery.json").read_text())
    final = recovered.get("after", {})
    expected = {
        "physical_seat": "RESERVED", "reservation": "CONFIRMED", "payment": "APPLIED",
        "attempts": 1, "pending": 0,
    }
    result = {
        "scenario": "F05-controlled-projection-transaction-rollback",
        "atomic_rollback_observed": rollback["atomic_rollback_observed"],
        "trigger_removed": not released["trigger_exists_after_drop"],
        "final_database": final,
        "final_map": recovered.get("rebuilt_map_status"),
        "recovered_after_fault_removed": final == expected and recovered.get("rebuilt_map_status") == "RESERVED",
        "interpretation_limit": "A SQL failure before transaction commit was injected; SIGKILL, connection loss after COMMIT, and ambiguous commit acknowledgement remain untested.",
    }
    write_json(output / "f05-rollback-verification.json", result)
    if not (result["atomic_rollback_observed"] and result["trigger_removed"] and result["recovered_after_fault_removed"]):
        raise RuntimeError(f"F05 rollback/retry verification failed: {result}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in {"inject", "assert-rollback", "release", "verify"}:
        raise SystemExit("Usage: writeback_job_rollback_probe.py <inject|assert-rollback|release|verify> <artifact-directory>")
    {"inject": inject, "assert-rollback": assert_rollback, "release": release, "verify": verify}[sys.argv[1]](sys.argv[2])
