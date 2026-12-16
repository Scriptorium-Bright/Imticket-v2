"""F07: observe a failed reservation during MySQL outage, then retry its key."""

import argparse
import importlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import PreparationError, api_data, queue_preflight, token_pool_from_env
from test_accounts import prepare_accounts

PROJECT = "imticket-seat-cache"


def run(command, timeout=30):
    return subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout).stdout.strip()


def assert_lab_container(container):
    project = run(["docker", "inspect", container, "--format",
                   '{{index .Config.Labels "com.docker.compose.project"}}'])
    if project != PROJECT:
        raise RuntimeError(f"Refusing non-lab container (project={project!r})")


def query(sql, marker):
    return json.loads(execute_sql(sql + f"\nSELECT '{marker}';\n", marker, timeout=20).splitlines()[0])


def claim_state(member_id, key):
    return query(f"""
SELECT JSON_OBJECT('count', COUNT(*), 'status', COALESCE(MAX(status), 'MISSING'),
 'reservation_id', MAX(reservation_id), 'lease_seconds',
 COALESCE(MAX(GREATEST(0, CEIL(TIMESTAMPDIFF(MICROSECOND, NOW(6), lease_expires_at)/1000000))), 0))
FROM reservation_idempotency WHERE member_id={int(member_id)} AND idempotency_key='{key}';
""", "F07_CLAIM")


def booking_state(member_id, key, seat_id):
    return query(f"""
SELECT JSON_OBJECT('idempotency_rows', COUNT(DISTINCT ri.id),
 'idempotency_status', COALESCE(MAX(ri.status), 'MISSING'),
 'reservation_id', MAX(ri.reservation_id),
 'reservation_status', COALESCE(MAX(r.reservation_status), 'MISSING'),
 'seat_status', COALESCE(MAX(s.seat_status), 'MISSING'),
 'seat_links', COUNT(DISTINCT rs.id))
FROM reservation_idempotency ri
LEFT JOIN reservation r ON r.id=ri.reservation_id
LEFT JOIN reserved_seat rs ON rs.reservation_id=r.id AND rs.seat_id={int(seat_id)}
LEFT JOIN seat s ON s.id=rs.seat_id
WHERE ri.member_id={int(member_id)} AND ri.idempotency_key='{key}';
""", "F07_BOOKING")


def reserve(base, token, time_id, seat_id, key):
    data = {}

    def post():
        data.update(api_data(base, "POST", "/api/reservations/pre-reserve",
            {"performanceTimeId": time_id, "seatIds": [seat_id]}, token,
            extra_headers={"X-Queue-Performance-Time": str(time_id), "Idempotency-Key": key}, timeout=12))

    queue_preflight(base, time_id, token, timeout=20, verify_admitted=post)
    return data


def read_map(base, token, time_id, seat_ids):
    state = {}

    def get():
        rows = api_data(base, "GET", f"/api/seats/{time_id}", token=token,
            extra_headers={"X-Queue-Performance-Time": str(time_id)}, timeout=20)
        state.update({int(row["id"]): row["status"] for row in rows if int(row["id"]) in seat_ids})
        if set(state) != set(seat_ids):
            raise ValueError("Seat map omitted a probe seat")

    queue_preflight(base, time_id, token, timeout=20, verify_admitted=get)
    return state


def error_info(error):
    details = getattr(error, "details", {}) or {}
    return {"type": type(error).__name__, "http_status": getattr(error, "http_status", None),
            "exception_class": details.get("exception_class"), "reason_class": details.get("reason_class")}


def wait_mysql(timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            execute_sql("SELECT 1; SELECT 'F07_MYSQL_READY';", "F07_MYSQL_READY", timeout=5)
            return result_now()
        except (OSError, ValueError, subprocess.SubprocessError):
            time.sleep(1)
    raise TimeoutError("Dedicated MySQL did not become queryable within 60 seconds")


def wait_claim_expiry(member_id, key, timeout=65):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = claim_state(member_id, key)
        if state["count"] == 0 or state["status"] != "PROCESSING" or state["lease_seconds"] == 0:
            return state
        time.sleep(min(1, state["lease_seconds"]))
    raise TimeoutError("Failed claim lease did not expire")


def probe(output, repeat, db):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite evidence: {output}")
    os.chmod(output, 0o700)
    assert_lab_container(db)
    if run(["docker", "inspect", db, "--format", "{{.State.Running}}"] ) != "true":
        raise RuntimeError("Dedicated lab MySQL must be running before F07")

    base = os.environ["BASE_URL"]
    mode = os.environ["SEAT_CACHE_MODE"]
    account_file = output / "recovery-accounts.local.json"
    token_file = None
    fixture_path = None
    stopped = False
    report = {"schema_version": 1, "fault": "F07_MySQL_SIGKILL_restart",
        "project": PROJECT, "mode": mode, "isolation": os.environ.get("SEAT_CACHE_ISOLATION"),
        "repeat": repeat, "mysql_container": db, "started_at": result_now(), "stages": {}}

    def save():
        write_json(output / "result.json", report)

    try:
        if mode in {"WRITE_BACK", "COALESCING"}:
            pending = int(execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'F07_EMPTY';",
                "F07_EMPTY", timeout=10).splitlines()[0])
            if pending:
                raise RuntimeError(f"Refusing probe with {pending} pending projection jobs")
        _, token_file = prepare_accounts(base, 1, 1, account_file)
        os.environ["TEST_TOKENS_FILE"] = str(token_file)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        os.environ["K6_QUEUE_ENABLED"] = "true"
        account = token_pool_from_env()[0]
        token, member = account["accessToken"], int(account["memberId"])
        fixture = importlib.import_module("prepare-fixture")
        fixture_path = fixture.prepare("seat-cache-fault",
            ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json", 30,
            output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = int(manifest["performance_time_id"])
        seat_ids = [int(row["id"]) for row in json.loads(
            (Path(fixture_path).parent / "initial-seats.json").read_text())[:2]]
        nonce = uuid4().hex
        committed_key, outage_key = f"f07-before-{nonce}", f"f07-during-{nonce}"
        report["identity"] = {"fixture_manifest": str(fixture_path), "member_id": member,
            "performance_time_id": time_id, "seats": seat_ids}

        before = reserve(base, token, time_id, seat_ids[0], committed_key)
        report["stages"]["committed_before_fault"] = {
            "reservation_id": int(before["id"]),
            "database": booking_state(member, committed_key, seat_ids[0]),
            "map": read_map(base, token, time_id, {seat_ids[0]})}
        save()

        report["stages"]["mysql_stop_requested_at"] = result_now()
        run(["docker", "kill", "--signal", "SIGKILL", db], timeout=25)
        stopped = True
        report["stages"]["mysql_stopped_at"] = result_now()
        start = time.monotonic()
        try:
            request_sent = {}

            def request_while_database_is_down():
                request_sent["reached_reservation_endpoint"] = True
                request_sent["data"] = api_data(base, "POST", "/api/reservations/pre-reserve",
                    {"performanceTimeId": time_id, "seatIds": [seat_ids[1]]}, token,
                    extra_headers={"X-Queue-Performance-Time": str(time_id),
                                   "Idempotency-Key": outage_key}, timeout=12)

            try:
                queue_preflight(base, time_id, token, timeout=20, verify_admitted=request_while_database_is_down)
                value = request_sent["data"]
                report["stages"]["request_during_outage"] = {"returned_success": True,
                    "reservation_id": value.get("id"), "elapsed_seconds": time.monotonic() - start}
            except PreparationError as error:
                report["stages"]["request_during_outage"] = {"returned_success": False,
                    "request_reached_reservation_endpoint": request_sent.get("reached_reservation_endpoint", False),
                    "error": error_info(error), "elapsed_seconds": time.monotonic() - start}
        finally:
            report["stages"]["mysql_restart_requested_at"] = result_now()
            run(["docker", "start", db], timeout=25)
            stopped = False

        report["stages"]["mysql_ready_at"] = wait_mysql()
        report["stages"]["committed_after_restart"] = booking_state(member, committed_key, seat_ids[0])
        report["stages"]["outage_claim_after_restart"] = claim_state(member, outage_key)
        save()

        report["stages"]["claim_before_replay"] = wait_claim_expiry(member, outage_key)
        replay = reserve(base, token, time_id, seat_ids[1], outage_key)
        duplicate = reserve(base, token, time_id, seat_ids[1], outage_key)
        report["stages"]["recovered_reservation"] = {"reservation_id": int(replay["id"]),
            "same_key_replay_id": int(duplicate["id"]),
            "database": booking_state(member, outage_key, seat_ids[1])}
        map_state = read_map(base, token, time_id, set(seat_ids))

        pending = 0
        if mode in {"WRITE_BACK", "COALESCING"}:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                pending = int(execute_sql(f"SELECT COUNT(*) FROM seat_projection_job "
                    f"WHERE FIND_IN_SET('{seat_ids[0]}', seat_ids)>0 OR FIND_IN_SET('{seat_ids[1]}', seat_ids)>0; SELECT 'F07_DRAIN';",
                    "F07_DRAIN", timeout=10).splitlines()[0])
                if pending == 0:
                    break
                time.sleep(0.25)
            else:
                raise TimeoutError("Recovered booking projection job did not drain")
            final_booking = booking_state(member, outage_key, seat_ids[1])
        else:
            final_booking = report["stages"]["recovered_reservation"]["database"]

        report["stages"]["final"] = {"existing_booking": booking_state(member, committed_key, seat_ids[0]),
            "retried_booking": final_booking, "seat_map": map_state,
            "pending_projection_jobs_for_retried_seat": pending}
        report["verdict"] = {
            "request_rejected_during_mysql_outage": report["stages"]["request_during_outage"]["returned_success"] is False
                and report["stages"]["request_during_outage"].get("request_reached_reservation_endpoint", False)
                and (report["stages"]["request_during_outage"]["error"]["http_status"] is None
                     or report["stages"]["request_during_outage"]["error"]["http_status"] >= 500),
            "mysql_process_recovered": True,
            "preexisting_commit_survived": report["stages"]["final"]["existing_booking"]["reservation_status"] == "PENDING_PAYMENT",
            "same_key_replay_returned_same_reservation": replay["id"] == duplicate["id"]
                and final_booking["idempotency_rows"] == 1 and final_booking["seat_links"] == 1,
            "seat_map_matches_bookings": map_state == {seat_ids[0]: "LOCKED", seat_ids[1]: "LOCKED"},
            "projection_job_drained": pending == 0,
        }
        save()
        if not all(report["verdict"].values()):
            raise RuntimeError(f"F07 assertions failed: {report['verdict']}")
        clean_fixture(fixture_path, "delete")
        report["fixture_cleanup"] = "deleted-after-verified-recovery"
        report["finished_at"] = result_now()
        save()
        return 0
    except Exception as error:
        report["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
        report["fixture_cleanup"] = "retained-for-investigation"
        report["finished_at"] = result_now()
        save()
        raise
    finally:
        if stopped:
            try:
                run(["docker", "start", db], timeout=25)
            except Exception:
                pass
        for path in (token_file, account_file, account_file.with_suffix(account_file.suffix + ".lock")):
            if path:
                Path(path).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", required=True, type=int)
    parser.add_argument("--db-container", required=True)
    args = parser.parse_args()
    probe(args.output, args.repeat, args.db_container)


if __name__ == "__main__":
    main()
