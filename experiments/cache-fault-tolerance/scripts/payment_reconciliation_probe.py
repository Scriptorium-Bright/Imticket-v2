"""F10: reconcile a durable provider approval after SIGKILL during lookup."""

import argparse
import importlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import PreparationError, api_data, queue_preflight, token_pool_from_env
from test_accounts import prepare_accounts

PROJECT = "imticket-seat-cache"
COMPOSE = ["docker", "compose", "-p", PROJECT, "-f", "docker-compose.yml",
           "-f", "docs/seat-cache/lab/compose.override.yml",
           "-f", "docs/seat-cache/lab/compose.cache.yml",
           "-f", "experiments/cache-fault-tolerance/configs/compose.fake-portone.yml"]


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


def db_snapshot(order_id, reservation_id, seat_id):
    sql = f"""SELECT JSON_OBJECT(
'payment_order_id', po.id,
'payment_order_status', po.status,
'payment_attempt_rows', (SELECT COUNT(*) FROM payment_attempt pa WHERE pa.payment_order_id=po.id),
'payment_attempt_status', (SELECT MAX(pa.status) FROM payment_attempt pa WHERE pa.payment_order_id=po.id),
'provider', (SELECT MAX(pa.provider) FROM payment_attempt pa WHERE pa.payment_order_id=po.id),
'provider_transaction_id', (SELECT MAX(pa.provider_transaction_id) FROM payment_attempt pa WHERE pa.payment_order_id=po.id),
'reservation_status', r.reservation_status,
'seat_status', s.seat_status,
'seat_links', (SELECT COUNT(*) FROM reserved_seat rs WHERE rs.reservation_id=r.id AND rs.seat_id=s.id),
'confirmation_outbox_rows', (SELECT COUNT(*) FROM notification_outbox o
  WHERE o.payment_order_id=po.id AND o.reservation_id=r.id AND o.event_type='RESERVATION_CONFIRMED'),
'pending_projection_jobs', (SELECT COUNT(*) FROM seat_projection_job j
  WHERE FIND_IN_SET(CAST(s.id AS CHAR), j.seat_ids)>0))
FROM payment_order po JOIN reservation r ON r.id=po.reservation_id
JOIN reserved_seat rs ON rs.reservation_id=r.id JOIN seat s ON s.id=rs.seat_id
WHERE po.id={int(order_id)} AND r.id={int(reservation_id)} AND s.id={int(seat_id)};
SELECT 'F10_DB_SNAPSHOT';
"""
    output = execute_sql(sql, "F10_DB_SNAPSHOT", timeout=15)
    rows = [line for line in output.splitlines() if line and line != "F10_DB_SNAPSHOT"]
    if len(rows) != 1:
        raise RuntimeError(f"Expected one F10 DB row, found {len(rows)}")
    return json.loads(rows[0])


def provider_call(method, path, payload=None, admin=True, timeout=5):
    base = os.environ["FAKE_PORTONE_BASE_URL"].rstrip("/")
    headers = {"Accept": "application/json"}
    if admin:
        headers["Authorization"] = "Bearer " + os.environ["FAKE_PORTONE_ADMIN_TOKEN"]
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    request = Request(base + path, data=body, headers=headers, method=method)
    with urlopen(request, timeout=timeout) as response:
        return response.status, json.loads(response.read().decode())


def provider_state(payment_id):
    _, body = provider_call("GET", f"/__lab/state/{payment_id}")
    return body


def provider_audit(payment_id):
    _, body = provider_call("GET", f"/__lab/audit/{payment_id}")
    return body["events"]


def wait_audit(payment_id, event_name, timeout=25):
    deadline = time.monotonic() + timeout
    latest = []
    while time.monotonic() < deadline:
        latest = provider_audit(payment_id)
        if any(event.get("event") == event_name for event in latest):
            return latest
        time.sleep(0.2)
    raise TimeoutError(f"Provider audit event did not arrive: {event_name}")


def queue_call(base, token, time_id, method, path, body=None, extra_headers=None, timeout=60):
    captured = {}

    def request():
        headers = {"X-Queue-Performance-Time": str(time_id)}
        if extra_headers:
            headers.update(extra_headers)
        captured["data"] = api_data(base, method, path, body, token,
                                    extra_headers=headers, timeout=timeout)

    queue_preflight(base, time_id, token, timeout=30, verify_admitted=request)
    return captured["data"]


def read_map(base, token, time_id, seat_id):
    rows = queue_call(base, token, time_id, "GET", f"/api/seats/{time_id}", timeout=30)
    row = next((value for value in rows if int(value["id"]) == int(seat_id)), None)
    if row is None:
        raise RuntimeError("Probe seat is missing from seat map")
    return row["status"]


def wait_app_health(base, timeout=120):
    deadline = time.monotonic() + timeout
    attempts = 0
    last_error = None
    while time.monotonic() < deadline:
        attempts += 1
        try:
            with urlopen(base.rstrip("/") + "/actuator/health", timeout=3) as response:
                payload = json.loads(response.read().decode())
                if response.status == 200 and payload.get("status") == "UP":
                    return {"ready": True, "attempts": attempts, "ready_at": result_now(),
                            "elapsed_seconds": timeout - max(0.0, deadline - time.monotonic()),
                            "health": payload.get("status")}
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
            last_error = type(error).__name__
        time.sleep(1)
    return {"ready": False, "attempts": attempts, "last_error_type": last_error}


def wait_projection_drain(seat_id, timeout=60):
    started = time.monotonic()
    deadline = started + timeout
    pending = None
    while time.monotonic() < deadline:
        value = execute_sql(f"SELECT COUNT(*) FROM seat_projection_job "
                            f"WHERE FIND_IN_SET('{int(seat_id)}', seat_ids)>0; SELECT 'F10_DRAIN';",
                            "F10_DRAIN", timeout=10).splitlines()[0]
        pending = int(value)
        if pending == 0:
            return {"pending": 0, "elapsed_seconds": time.monotonic() - started,
                    "observed_at": result_now()}
        time.sleep(0.25)
    return {"pending": pending, "elapsed_seconds": time.monotonic() - started,
            "observed_at": result_now()}


def first_verify_worker(base, token, time_id, order_id, provider_payment_id, result, completed):
    try:
        result["response"] = queue_call(base, token, time_id, "POST",
            f"/api/payments/{int(order_id)}/verify", {"providerPaymentId": provider_payment_id},
            timeout=90)
        result["outcome"] = "http_200"
    except Exception as error:
        result["outcome"] = "error"
        result["error_type"] = type(error).__name__
        result["http_status"] = getattr(error, "http_status", None)
        result["message"] = str(error)[:300]
    finally:
        result["finished_at"] = result_now()
        completed.set()


def cleanup_notification_rows(reservation_id, order_id):
    sql = f"""START TRANSACTION;
DELETE FROM notification_inbox WHERE reservation_id={int(reservation_id)};
DELETE FROM notification_outbox WHERE payment_order_id={int(order_id)} AND reservation_id={int(reservation_id)};
COMMIT;
SELECT 'F10_NOTIFICATION_CLEANUP';
"""
    execute_sql(sql, "F10_NOTIFICATION_CLEANUP", timeout=15)


def probe(output, repeat):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite F10 evidence: {output}")
    os.chmod(output, 0o700)
    mode = os.environ["SEAT_CACHE_MODE"]
    base = os.environ["BASE_URL"]
    app_id = container("app")
    app_label = run(["docker", "inspect", app_id, "--format",
                     '{{index .Config.Labels "com.docker.compose.project"}}'])
    if app_label != PROJECT:
        raise RuntimeError("Refusing to kill an application outside the seat-cache lab")
    pending_before = int(execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'F10_EMPTY';",
                                     "F10_EMPTY", timeout=10).splitlines()[0])
    if pending_before:
        raise RuntimeError(f"Refusing F10 while {pending_before} projection jobs are pending")

    account_file = output / "f10-account.local.json"
    token_file = fixture_path = None
    first_thread = None
    app_killed = False
    report = {"schema_version": 1, "fault": "F10_durable_provider_paid_app_sigkill_during_lookup",
              "project": PROJECT, "mode": mode, "isolation": os.environ.get("SEAT_CACHE_ISOLATION"),
              "repeat": repeat, "app_container": app_id, "started_at": result_now(),
              "stages": {}}

    def save():
        write_json(output / "result.json", report)

    try:
        _, token_file = prepare_accounts(base, 1, 1, account_file)
        os.environ["TEST_TOKENS_FILE"] = str(token_file)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        os.environ["K6_QUEUE_ENABLED"] = "true"
        account = token_pool_from_env()[0]
        token, member_id = account["accessToken"], int(account["memberId"])
        fixture_path = importlib.import_module("prepare-fixture").prepare(
            "seat-cache-fault", ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json",
            30, output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = int(manifest["performance_time_id"])
        seat_ids = [int(row["id"]) for row in json.loads(
            (Path(fixture_path).parent / "initial-seats.json").read_text())]
        seat_id = seat_ids[0]
        run_tag = os.environ.get("F10_RUN_TAG", uuid4().hex[:12])
        hold_key = f"f10-hold-{run_tag}-{repeat}"
        hold = queue_call(base, token, time_id, "POST", "/api/reservations/pre-reserve",
            {"performanceTimeId": time_id, "seatIds": [seat_id]},
            {"Idempotency-Key": hold_key}, timeout=30)
        reservation_id = int(hold["id"])
        prepare_key = f"f10-payment-{run_tag}-{repeat}"
        prepared = queue_call(base, token, time_id, "POST", "/api/payments/prepare",
            {"reservationId": reservation_id}, {"Idempotency-Key": prepare_key}, timeout=30)
        order_id = int(prepared["paymentOrderId"])
        provider_payment_id = str(prepared["providerPaymentId"])
        if not provider_payment_id or provider_payment_id != prepared["merchantOrderId"]:
            raise RuntimeError("PortOne provider payment ID did not match the merchant order ID")
        transaction_id = f"f10-tx-{uuid4().hex}"
        _, seeded = provider_call("POST", "/__lab/seed", {
            "id": provider_payment_id, "status": "PAID", "transaction_id": transaction_id,
            "amount": int(prepared["amount"]), "currency": prepared["currency"],
            "block_first_lookup": True,
        })
        report["identity"] = {"fixture_manifest": str(fixture_path), "member_id": member_id,
            "performance_time_id": time_id, "seat_id": seat_id, "reservation_id": reservation_id,
            "payment_order_id": order_id, "merchant_order_id": prepared["merchantOrderId"],
            "provider_payment_id": provider_payment_id}
        report["provider_seed"] = {"stored": seeded.get("stored") is True,
            "status": provider_state(provider_payment_id).get("status"),
            "transaction_id": transaction_id, "amount": int(prepared["amount"]),
            "currency": prepared["currency"]}
        report["database_before_fault"] = db_snapshot(order_id, reservation_id, seat_id)
        expected_initial = {"payment_order_status": "READY", "payment_attempt_rows": 1,
            "payment_attempt_status": "READY", "provider": "PORTONE", "provider_transaction_id": None,
            "reservation_status": "PENDING_PAYMENT", "seat_status": "LOCKED", "seat_links": 1,
            "confirmation_outbox_rows": 0, "pending_projection_jobs": 0}
        if any(report["database_before_fault"].get(key) != value for key, value in expected_initial.items()):
            raise RuntimeError(f"Unexpected pre-fault business state: {report['database_before_fault']}")
        if report["provider_seed"]["status"] != "PAID":
            raise RuntimeError("Provider did not durably expose PAID before the app request")

        first_result, first_done = {}, threading.Event()
        first_thread = threading.Thread(target=first_verify_worker,
            args=(base, token, time_id, order_id, provider_payment_id, first_result, first_done), daemon=True)
        report["stages"]["first_verify_started_at"] = result_now()
        first_thread.start()
        events = wait_audit(provider_payment_id, "lookup_blocked", timeout=30)
        report["stages"]["provider_lookup_blocked"] = {
            "observed_at": result_now(), "lookup_count": sum(e.get("event") == "lookup_started" for e in events)}
        before_kill = db_snapshot(order_id, reservation_id, seat_id)
        report["stages"]["database_while_provider_lookup_blocked"] = before_kill
        if before_kill != report["database_before_fault"]:
            raise RuntimeError("Database changed before the provider response was released")

        report["stages"]["sigkill_requested_at"] = result_now()
        run(["docker", "kill", "--signal", "KILL", app_id], timeout=20)
        app_killed = True
        state = json.loads(run(["docker", "inspect", app_id, "--format", "{{json .State}}"], 10))
        report["stages"]["application_after_sigkill"] = {
            "running": state.get("Running"), "status": state.get("Status"),
            "exit_code": state.get("ExitCode"), "observed_at": result_now()}
        if state.get("Running") is not False or state.get("ExitCode") != 137:
            raise RuntimeError(f"Application did not stop through SIGKILL: {report['stages']['application_after_sigkill']}")
        report["stages"]["database_after_sigkill"] = db_snapshot(order_id, reservation_id, seat_id)
        report["stages"]["provider_after_sigkill"] = provider_state(provider_payment_id)
        if report["stages"]["database_after_sigkill"] != report["database_before_fault"]:
            raise RuntimeError("App SIGKILL altered the READY payment/reservation DB state")
        if report["stages"]["provider_after_sigkill"].get("status") != "PAID":
            raise RuntimeError("Provider approval did not survive application SIGKILL")

        provider_call("POST", f"/__lab/release/{provider_payment_id}", {})
        time.sleep(0.4)
        first_done.wait(15)
        if first_done.is_set():
            first_thread.join(timeout=1)
        report["stages"]["first_verify_client_outcome"] = first_result or {"outcome": "still_waiting"}
        report["stages"]["stale_lookup_released_at"] = result_now()
        report["stages"]["provider_audit_after_release"] = provider_audit(provider_payment_id)

        restart_started = time.monotonic()
        run(["docker", "start", app_id], timeout=30)
        app_killed = False
        report["stages"]["application_restart_requested_at"] = result_now()
        report["stages"]["application_health"] = wait_app_health(base, timeout=120)
        report["stages"]["application_restart_elapsed_seconds"] = time.monotonic() - restart_started
        if not report["stages"]["application_health"]["ready"]:
            raise TimeoutError("Application did not become healthy after SIGKILL restart")
        report["stages"]["database_before_reconciliation_retry"] = db_snapshot(order_id, reservation_id, seat_id)
        if report["stages"]["database_before_reconciliation_retry"] != report["database_before_fault"]:
            raise RuntimeError("Database changed before the reconciliation retry")

        retry_response = queue_call(base, token, time_id, "POST",
            f"/api/payments/{order_id}/verify", {"providerPaymentId": provider_payment_id}, timeout=60)
        report["stages"]["reconciliation_retry_response"] = retry_response
        report["stages"]["projection_drain"] = wait_projection_drain(seat_id)
        report["stages"]["database_after_reconciliation"] = db_snapshot(order_id, reservation_id, seat_id)
        final_map = None
        map_errors = []
        map_deadline = time.monotonic() + 30
        while time.monotonic() < map_deadline:
            try:
                final_map = read_map(base, token, time_id, seat_id)
                if final_map == "RESERVED":
                    break
            except (PreparationError, OSError, ValueError, RuntimeError) as error:
                map_errors.append(type(error).__name__)
            time.sleep(0.5)
        report["stages"]["seat_map_after_reconciliation"] = {"status": final_map,
            "attempts": len(map_errors) + 1, "error_types": map_errors[:10]}
        report["provider_audit_final"] = provider_audit(provider_payment_id)
        report["provider_state_final"] = provider_state(provider_payment_id)
        db = report["stages"]["database_after_reconciliation"]
        response = report["stages"]["reconciliation_retry_response"]
        report["verdict"] = {
            "provider_approval_preexisted_and_survived": report["provider_seed"]["status"] == "PAID"
                and report["stages"]["provider_after_sigkill"].get("status") == "PAID",
            "application_sigkill_happened_before_provider_lookup_response":
                report["stages"]["application_after_sigkill"].get("exit_code") == 137
                and report["stages"]["database_after_sigkill"] == report["database_before_fault"],
            "retry_reconciled_provider_transaction_once": db["provider_transaction_id"] == transaction_id
                and db["payment_attempt_rows"] == 1 and db["payment_attempt_status"] == "VERIFIED",
            "payment_reservation_and_seat_committed": db["payment_order_status"] == "APPLIED"
                and db["reservation_status"] == "CONFIRMED" and db["seat_status"] == "RESERVED"
                and db["seat_links"] == 1,
            "confirmation_outbox_committed_once": db["confirmation_outbox_rows"] == 1,
            "projection_queue_drained": report["stages"]["projection_drain"]["pending"] == 0,
            "seat_map_matches_confirmed_database": final_map == "RESERVED",
            "retry_api_reports_applied_confirmation": response.get("paymentStatus") == "APPLIED"
                and response.get("reservationStatus") == "CONFIRMED",
            "provider_lookup_repeated_after_recovery":
                sum(e.get("event") == "lookup_started" for e in report["provider_audit_final"]) >= 2,
        }
        report["interpretation_limit"] = (
            "The provider's durable PAID record existed before verification. The application was killed while its first "
            "provider GET was deliberately blocked, before the approval response reached application code. This verifies "
            "reconciliation after an in-flight lookup crash; it does not inject a crash after the app receives PAID and "
            "before the local DB commit, and the provider is a deterministic test double, not a real PG."
        )
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        save()
        if not all(report["verdict"].values()):
            raise RuntimeError(f"F10 assertions failed: {report['verdict']}")
        cleanup_notification_rows(reservation_id, order_id)
        clean_fixture(fixture_path, "delete", allowed_payment_providers=("FAKE", "PORTONE"))
        report["fixture_cleanup"] = "deleted-after-provider-reconciliation"
        report["finished_at"] = result_now()
        save()
        return 0
    except Exception as error:
        report["fatal_error"] = {"type": type(error).__name__, "message": str(error)[:500]}
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        save()
        raise
    finally:
        if app_killed:
            try:
                run(["docker", "start", app_id], timeout=30)
            except Exception:
                (output / "app-restart-recovery-error.txt").write_text("Failed to restart app after F10 probe\n")
        if first_thread and first_thread.is_alive():
            first_thread.join(timeout=1)
        for path in (token_file, account_file, account_file.with_suffix(account_file.suffix + ".lock")):
            if path:
                Path(path).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", type=int, required=True)
    args = parser.parse_args()
    raise SystemExit(probe(args.output, args.repeat))


if __name__ == "__main__":
    main()
