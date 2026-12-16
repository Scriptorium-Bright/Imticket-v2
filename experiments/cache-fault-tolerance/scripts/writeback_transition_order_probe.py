"""F12: replay delayed, duplicated write-back jobs after hold/release/confirm transitions."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))

from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import api_data, queue_preflight, token_pool_from_env
from test_accounts import prepare_accounts

PROJECT = "imticket-seat-cache"
COMPOSE = ["docker", "compose", "-p", PROJECT, "-f", "docker-compose.yml",
           "-f", "docs/seat-cache/lab/compose.override.yml", "-f",
           "docs/seat-cache/lab/compose.cache.yml"]
VERSION = {"WRITE_BACK": "v3", "COALESCING": "v4"}


def run(command, timeout=30):
    return subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout).stdout.strip()


def container(service):
    value = run(COMPOSE + ["ps", "-q", service])
    if not value:
        raise RuntimeError(f"Missing dedicated service container: {service}")
    owner = run(["docker", "inspect", value, "--format",
                 '{{index .Config.Labels "com.docker.compose.project"}}'])
    if owner != PROJECT:
        raise RuntimeError(f"Refusing to operate on non-lab container: {service}")
    return value


def sql_rows(sql, marker):
    output = execute_sql(sql, marker, timeout=15)
    return [json.loads(line) for line in output.splitlines() if line and line != marker]


def jobs_for_seat(seat_id):
    return sql_rows(
        "SELECT JSON_OBJECT('id', id, 'seat_ids', seat_ids, 'created_at', created_at) "
        f"FROM seat_projection_job WHERE FIND_IN_SET('{int(seat_id)}', seat_ids)>0 ORDER BY id; "
        "SELECT 'F12_JOBS';", "F12_JOBS")


def db_snapshot(seat_id, expired_reservation_id=None, confirmed_reservation_id=None, order_id=None):
    seat_id = int(seat_id)
    expired_id = int(expired_reservation_id or 0)
    confirmed_id = int(confirmed_reservation_id or 0)
    payment_id = int(order_id or 0)
    sql = f"""SELECT JSON_OBJECT(
 'physical_seat', (SELECT seat_status FROM seat WHERE id={seat_id}),
 'expired_reservation_status', (SELECT reservation_status FROM reservation WHERE id={expired_id}),
 'confirmed_reservation_status', (SELECT reservation_status FROM reservation WHERE id={confirmed_id}),
 'active_reservations_for_seat', (SELECT COUNT(DISTINCT r.id) FROM reserved_seat rs JOIN reservation r ON r.id=rs.reservation_id
   WHERE rs.seat_id={seat_id} AND r.reservation_status IN ('PENDING_PAYMENT','CONFIRMED')),
 'active_seat_links_for_seat', (SELECT COUNT(*) FROM reserved_seat rs JOIN reservation r ON r.id=rs.reservation_id
   WHERE rs.seat_id={seat_id} AND r.reservation_status IN ('PENDING_PAYMENT','CONFIRMED')),
 'expired_reservations_for_seat', (SELECT COUNT(DISTINCT r.id) FROM reserved_seat rs JOIN reservation r ON r.id=rs.reservation_id
   WHERE rs.seat_id={seat_id} AND r.reservation_status='EXPIRED'),
 'payment_order_status', (SELECT status FROM payment_order WHERE id={payment_id}),
 'payment_attempt_rows', (SELECT COUNT(*) FROM payment_attempt WHERE payment_order_id={payment_id}),
 'verified_attempt_rows', (SELECT COUNT(*) FROM payment_attempt WHERE payment_order_id={payment_id} AND status='VERIFIED'),
 'confirmation_outbox_rows', (SELECT COUNT(*) FROM notification_outbox
   WHERE payment_order_id={payment_id} AND reservation_id={confirmed_id} AND event_type='RESERVATION_CONFIRMED'),
 'pending_jobs_for_seat', (SELECT COUNT(*) FROM seat_projection_job WHERE FIND_IN_SET('{seat_id}', seat_ids)>0)
);
SELECT 'F12_DB';
"""
    rows = sql_rows(sql, "F12_DB")
    if len(rows) != 1:
        raise RuntimeError(f"Expected one F12 DB snapshot, got {rows}")
    return rows[0]


def queued_call(base, token, time_id, method, path, body=None, headers=None, timeout=45):
    captured = {}

    def request():
        request_headers = {"X-Queue-Performance-Time": str(time_id)}
        if headers:
            request_headers.update(headers)
        captured["body"] = api_data(base, method, path, body, token,
                                    extra_headers=request_headers, timeout=timeout)

    queue_preflight(base, time_id, token, timeout=30, verify_admitted=request)
    return captured["body"]


def read_map(base, token, time_id, seat_id):
    rows = queued_call(base, token, time_id, "GET", f"/api/seats/{time_id}", timeout=30)
    row = next((item for item in rows if int(item["id"]) == int(seat_id)), None)
    if row is None:
        raise RuntimeError("F12 target seat was absent from public map")
    return row["status"]


def reserve(base, token, time_id, seat_id, label):
    return queued_call(base, token, time_id, "POST", "/api/reservations/pre-reserve",
        {"performanceTimeId": time_id, "seatIds": [seat_id]},
        {"Idempotency-Key": f"f12-{label}-{uuid4().hex}"})


def set_fixture_expired(reservation_id):
    sql = f"""UPDATE reservation SET expired_at='2000-01-01 00:00:00'
WHERE id={int(reservation_id)} AND reservation_status='PENDING_PAYMENT';
SELECT ROW_COUNT();
SELECT 'F12_EXPIRED_FIXTURE';
"""
    rows = execute_sql(sql, "F12_EXPIRED_FIXTURE", timeout=10).splitlines()
    if not rows or rows[0] != "1":
        raise RuntimeError("Could not set exactly the disposable pending reservation's expiry timestamp")


def cleanup_notifications(reservation_ids):
    ids = ",".join(str(int(value)) for value in reservation_ids)
    execute_sql(
        f"DELETE FROM notification_inbox WHERE reservation_id IN ({ids}); "
        f"DELETE FROM notification_outbox WHERE reservation_id IN ({ids}); "
        "SELECT 'F12_NOTIFICATION_CLEANUP';",
        "F12_NOTIFICATION_CLEANUP", timeout=15)


def wait_expiration(seat_id, reservation_id, timeout=30):
    deadline = time.monotonic() + timeout
    latest = None
    while time.monotonic() < deadline:
        latest = db_snapshot(seat_id, expired_reservation_id=reservation_id)
        if latest["expired_reservation_status"] == "EXPIRED" and latest["pending_jobs_for_seat"] >= 2:
            return latest
        time.sleep(0.2)
    raise TimeoutError(f"Reservation scheduler did not expire the disposable hold: {latest}")


def force_reordered_timestamps(seat_id):
    before = jobs_for_seat(seat_id)
    if len(before) != 4 or any(row["seat_ids"] != str(seat_id) for row in before):
        raise RuntimeError(f"Expected four transition jobs for one seat before injection, got {before}")
    ids = [int(row["id"]) for row in before]
    statements = [
        f"UPDATE seat_projection_job SET created_at=TIMESTAMPADD(SECOND,{len(ids) - index + 10},UTC_TIMESTAMP(6)) WHERE id={job_id};"
        for index, job_id in enumerate(ids)
    ]
    statements.append(
        "INSERT INTO seat_projection_job (seat_ids, created_at) VALUES "
        + ",".join(f"('{seat_id}',UTC_TIMESTAMP(6))" for _ in ids) + ";")
    execute_sql("\n".join(statements) + "\nSELECT 'F12_ORDER_INJECTED';\n",
                "F12_ORDER_INJECTED", timeout=15)
    after = jobs_for_seat(seat_id)
    timestamps = [str(row["created_at"]) for row in after]
    id_order = [int(row["id"]) for row in after]
    reversed_created_at = len(after) == 8 and timestamps == sorted(timestamps, reverse=True)
    if len(after) != 8 or id_order != sorted(id_order) or not reversed_created_at:
        raise RuntimeError(f"F12 did not produce eight jobs in reversed created_at order: {after}")
    return {"original_jobs": before, "jobs_before_worker_restart": after,
            "job_ids_ascending": id_order,
            "created_at_descending_in_id_order": reversed_created_at,
            "duplicate_rows_injected": len(after) - len(before)}


def wait_health(base, timeout=120):
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            with urlopen(base.rstrip("/") + "/actuator/health", timeout=3) as response:
                body = json.loads(response.read().decode())
                if response.status == 200 and body.get("status") == "UP":
                    return {"ready": True, "observed_at": result_now(), "health": body.get("status")}
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
            last_error = type(error).__name__
        time.sleep(0.5)
    return {"ready": False, "last_error_type": last_error}


def enable_worker_and_capture(base, seat_id, expired_id, confirmed_id, order_id, report):
    os.environ["SEAT_CACHE_WRITE_BACK_POLL_DELAY"] = "500ms"
    os.environ["SEAT_CACHE_WRITE_BACK_BATCH_SIZE"] = "1"
    report["worker_restart_requested_at"] = result_now()
    started = time.monotonic()
    deadline = started + 90
    initial = db_snapshot(seat_id, expired_id, confirmed_id, order_id)
    if initial["pending_jobs_for_seat"] != 8:
        raise RuntimeError(f"Expected eight staged jobs immediately before worker restart, got {initial}")
    timeline = [{"observed_at": result_now(), "elapsed_seconds": 0.0,
                 "pending_jobs": 8, "physical_seat": initial["physical_seat"],
                 "next_job_id": int(jobs_for_seat(seat_id)[0]["id"]),
                 "remaining_job_ids": [int(row["id"]) for row in jobs_for_seat(seat_id)],
                 "phase": "before-worker-restart"}]
    previous_pending = 8
    last = None
    restart_result = {}

    def restart_application():
        try:
            restart_result["output"] = run(
                COMPOSE + ["up", "-d", "--no-deps", "--force-recreate", "app", "nginx"], timeout=90)
        except Exception as error:
            restart_result["error"] = f"{type(error).__name__}: {str(error)[:300]}"

    restart_started = time.monotonic()
    restart_thread = threading.Thread(target=restart_application, daemon=True)
    restart_thread.start()
    while time.monotonic() < deadline:
        last = db_snapshot(seat_id, expired_id, confirmed_id, order_id)
        pending = int(last["pending_jobs_for_seat"])
        if pending != previous_pending:
            queue = jobs_for_seat(seat_id)
            timeline.append({"observed_at": result_now(), "elapsed_seconds": time.monotonic() - started,
                             "pending_jobs": pending, "physical_seat": last["physical_seat"],
                             "next_job_id": int(queue[0]["id"]) if queue else None,
                             "remaining_job_ids": [int(row["id"]) for row in queue],
                             "phase": "worker-replay"})
            previous_pending = pending
        if pending == 0 and not restart_thread.is_alive():
            break
        time.sleep(0.1)
    restart_thread.join(timeout=1)
    report["worker_restart_elapsed_seconds"] = time.monotonic() - restart_started
    if restart_thread.is_alive():
        raise TimeoutError("F12 app recreate command did not finish")
    if "error" in restart_result:
        raise RuntimeError(f"Could not restart the F12 worker application: {restart_result['error']}")
    report["worker_application_health"] = wait_health(base)
    if not report["worker_application_health"]["ready"]:
        raise TimeoutError("Application was not healthy after enabling the F12 worker")
    report["worker_enabled_at"] = report["worker_application_health"]["observed_at"]
    report["worker_drain_timeline"] = timeline
    report["worker_drain_elapsed_seconds"] = time.monotonic() - started
    report["database_after_drain"] = last
    if last is None or last["pending_jobs_for_seat"] != 0:
        raise TimeoutError(f"F12 projection jobs did not drain: {last}")


def probe(output, repeat):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite F12 evidence: {output}")
    os.chmod(output, 0o700)
    mode = os.environ["SEAT_CACHE_MODE"]
    if mode not in VERSION:
        raise ValueError(f"F12 applies only to {sorted(VERSION)}")
    base = os.environ["BASE_URL"]
    app_id = container("app")
    mysql_id = container("mysql")
    pending_before = int(execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'F12_EMPTY';",
                                     "F12_EMPTY", timeout=10).splitlines()[0])
    if pending_before:
        raise RuntimeError(f"Refusing F12 while {pending_before} jobs are pending")

    account_file = output / "f12-account.local.json"
    token_file = fixture_path = None
    report = {"schema_version": 1, "fault": "F12_delayed_duplicate_writeback_transition_order",
              "project": PROJECT, "mode": mode, "version": VERSION[mode],
              "isolation": os.environ.get("SEAT_CACHE_ISOLATION"), "repeat": repeat,
              "app_container_before_worker_restart": app_id, "mysql_container": mysql_id,
              "started_at": result_now(), "stages": {}}
    try:
        _, token_file = prepare_accounts(base, 1, 1, account_file)
        os.environ["TEST_TOKENS_FILE"] = str(token_file)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        os.environ["K6_QUEUE_ENABLED"] = "true"
        token = token_pool_from_env()[0]["accessToken"]
        fixture_path = __import__("importlib").import_module("prepare-fixture").prepare(
            "seat-cache-fault", ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json",
            30, output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = int(manifest["performance_time_id"])
        seat_id = int(json.loads((Path(fixture_path).parent / "initial-seats.json").read_text())[0]["id"])
        report["identity"] = {"fixture_manifest": str(fixture_path), "performance_time_id": time_id,
                              "seat_id": seat_id}

        first = reserve(base, token, time_id, seat_id, "hold-before-expiry")
        expired_id = int(first["id"])
        report["identity"]["expired_reservation_id"] = expired_id
        report["stages"]["after_first_hold"] = db_snapshot(seat_id, expired_id)
        if report["stages"]["after_first_hold"]["expired_reservation_status"] != "PENDING_PAYMENT":
            raise RuntimeError("First reservation did not create a pending payment hold")

        # Change only this disposable reservation's deadline. The real scheduler still performs the expiry transition.
        report["stages"]["expiry_fixture_adjustment_at"] = result_now()
        set_fixture_expired(expired_id)
        report["stages"]["after_scheduler_expiration"] = wait_expiration(seat_id, expired_id)

        second = reserve(base, token, time_id, seat_id, "hold-after-expiry")
        confirmed_id = int(second["id"])
        report["identity"]["confirmed_reservation_id"] = confirmed_id
        report["stages"]["after_second_hold"] = db_snapshot(seat_id, expired_id, confirmed_id)
        if report["stages"]["after_second_hold"]["confirmed_reservation_status"] != "PENDING_PAYMENT":
            raise RuntimeError("Seat could not be held again after actual scheduler expiration")

        prepared = queued_call(base, token, time_id, "POST", "/api/payments/prepare",
            {"reservationId": confirmed_id}, {"Idempotency-Key": f"f12-payment-{uuid4().hex}"})
        order_id = int(prepared["paymentOrderId"])
        report["identity"]["payment_order_id"] = order_id
        report["stages"]["payment_prepared"] = {"provider": prepared.get("provider"),
            "payment_order_id": order_id, "provider_payment_id": prepared.get("providerPaymentId")}
        verified = queued_call(base, token, time_id, "POST", f"/api/payments/{order_id}/verify",
            {"providerPaymentId": prepared["providerPaymentId"]})
        report["stages"]["payment_verified"] = verified
        report["stages"]["before_reordered_replay"] = db_snapshot(seat_id, expired_id, confirmed_id, order_id)
        if (report["stages"]["before_reordered_replay"]["expired_reservation_status"] != "EXPIRED"
                or report["stages"]["before_reordered_replay"]["confirmed_reservation_status"] != "CONFIRMED"
                or report["stages"]["before_reordered_replay"]["payment_order_status"] != "APPLIED"
                or report["stages"]["before_reordered_replay"]["pending_jobs_for_seat"] != 4):
            raise RuntimeError("Expected four durable jobs for expire/re-hold/confirm after real payment flow")
        report["stages"]["map_before_worker_replay"] = read_map(base, token, time_id, seat_id)

        report["job_order_injection"] = force_reordered_timestamps(seat_id)
        report["stages"]["after_duplicate_reorder_injection"] = db_snapshot(
            seat_id, expired_id, confirmed_id, order_id)
        report["stages"]["map_before_worker_replay_after_injection"] = read_map(base, token, time_id, seat_id)

        enable_worker_and_capture(base, seat_id, expired_id, confirmed_id, order_id, report)
        report["stages"]["map_after_worker_replay"] = read_map(base, token, time_id, seat_id)
        final = report["database_after_drain"]
        report["verdict"] = {
            "real_expiration_transition_created_release_job":
                report["stages"]["after_scheduler_expiration"]["expired_reservation_status"] == "EXPIRED"
                and report["stages"]["after_scheduler_expiration"]["pending_jobs_for_seat"] == 2,
            "same_seat_reheld_and_paid_once": final["expired_reservation_status"] == "EXPIRED"
                and final["confirmed_reservation_status"] == "CONFIRMED"
                and final["active_reservations_for_seat"] == 1 and final["active_seat_links_for_seat"] == 1
                and final["payment_order_status"] == "APPLIED" and final["payment_attempt_rows"] == 1
                and final["verified_attempt_rows"] == 1 and final["confirmation_outbox_rows"] == 1,
            "transition_jobs_delayed_duplicated_and_timestamps_reversed":
                report["job_order_injection"]["duplicate_rows_injected"] == 4
                and report["job_order_injection"]["created_at_descending_in_id_order"],
            "worker_drain_observed_each_single_job_batch":
                len(report["worker_drain_timeline"]) >= 9
                and report["worker_drain_timeline"][0]["pending_jobs"] == 8
                and report["worker_drain_timeline"][-1]["pending_jobs"] == 0
                and all(report["worker_drain_timeline"][i]["pending_jobs"]
                        - report["worker_drain_timeline"][i + 1]["pending_jobs"] == 1
                        for i in range(len(report["worker_drain_timeline"]) - 1)),
            "projection_and_map_converged_to_latest_ledger": final["physical_seat"] == "RESERVED"
                and final["pending_jobs_for_seat"] == 0
                and report["stages"]["map_after_worker_replay"] == "RESERVED",
        }
        report["interpretation_limit"] = (
            "The current projection job stores seat IDs only, without a requested status, generation, or sequence. "
            "All four original transition jobs were delayed until the latest CONFIRMED/APPLIED ledger existed, then "
            "four duplicate rows were added and created_at was made descending against ascending primary key. The "
            "worker selected one row at a time by ID and derived RESERVED from the current ledger. This verifies "
            "deduplicated current-ledger projection under delayed duplicate jobs; it does not prove safety for a "
            "future payload-bearing event queue or concurrent multi-worker execution. The expiry timestamp of only "
            "the disposable first reservation was moved into the past by SQL to invoke the real scheduled expiry path."
        )
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        if not all(report["verdict"].values()):
            raise RuntimeError(f"F12 assertions failed: {report['verdict']}")
        cleanup_notifications([expired_id, confirmed_id])
        clean_fixture(fixture_path, "delete", allowed_payment_providers=("FAKE",))
        report["fixture_cleanup"] = "deleted-after-reconciliation"
        report["finished_at"] = result_now()
        write_json(output / "result.json", report)
        return 0
    except Exception as error:
        report["fatal_error"] = {"type": type(error).__name__, "message": str(error)[:500]}
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        raise
    finally:
        for path in (token_file, account_file, account_file.with_suffix(account_file.suffix + ".lock")):
            if path:
                Path(path).unlink(missing_ok=True)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: writeback_transition_order_probe.py <artifact-directory> <repeat>")
    raise SystemExit(probe(sys.argv[1], int(sys.argv[2])))
