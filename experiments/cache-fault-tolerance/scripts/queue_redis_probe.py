"""F01-Q: verify queue fail-closed behavior and admission recovery after Redis restart."""

import argparse
import importlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import PreparationError, api_data, token_pool_from_env
from test_accounts import prepare_accounts

PROJECT = "imticket-seat-cache"


def run(command, timeout=20):
    return subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout).stdout.strip()


def assert_container(container):
    project = run(["docker", "inspect", container, "--format",
                   '{{index .Config.Labels "com.docker.compose.project"}}'])
    if project != PROJECT:
        raise RuntimeError(f"Refusing non-lab container (project={project!r})")


def db_state(member_id, key, seat_id):
    sql = f"""
SELECT JSON_OBJECT(
 'idempotency_rows', (SELECT COUNT(*) FROM reservation_idempotency WHERE member_id={int(member_id)} AND idempotency_key='{key}'),
 'idempotency_status', COALESCE((SELECT status FROM reservation_idempotency WHERE member_id={int(member_id)} AND idempotency_key='{key}' LIMIT 1), 'MISSING'),
 'reservation_id', (SELECT reservation_id FROM reservation_idempotency WHERE member_id={int(member_id)} AND idempotency_key='{key}' LIMIT 1),
 'reservation_status', COALESCE((SELECT r.reservation_status FROM reservation_idempotency ri JOIN reservation r ON r.id=ri.reservation_id WHERE ri.member_id={int(member_id)} AND ri.idempotency_key='{key}' LIMIT 1), 'MISSING'),
 'seat_status', COALESCE((SELECT seat_status FROM seat WHERE id={int(seat_id)}), 'MISSING'),
 'seat_links', (SELECT COUNT(*) FROM reserved_seat WHERE seat_id={int(seat_id)} AND reservation_id=(SELECT reservation_id FROM reservation_idempotency WHERE member_id={int(member_id)} AND idempotency_key='{key}' LIMIT 1)));
SELECT 'F01Q_DB';
"""
    output = execute_sql(sql, "F01Q_DB", timeout=15)
    return json.loads(output.splitlines()[0])


def queue_call(base, method, path, token, time_id):
    headers = {"Accept": "application/json", "Authorization": "Bearer " + token,
               "X-Queue-Performance-Time": str(time_id)}
    body = b"" if method == "POST" else None
    request = Request(base.rstrip("/") + path, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raw = error.read()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeError):
            payload = {}
        return error.code, payload
    except (URLError, TimeoutError, OSError) as error:
        return None, {"transport_error": type(error).__name__, "message": str(error)}


def wait_admitted(base, token, time_id, timeout=30):
    status, body = queue_call(base, "POST", f"/queue/{time_id}/join", token, time_id)
    if status != 200:
        raise RuntimeError(f"Queue join failed before fault: HTTP {status}")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, body = queue_call(base, "GET", f"/queue/{time_id}/status", token, time_id)
        if status != 200:
            raise RuntimeError(f"Queue status failed before fault: HTTP {status}")
        if body.get("state") == "admitted":
            return {"status": status, "body": body, "observed_at": result_now()}
        time.sleep(0.25)
    raise TimeoutError("Queue did not admit the single probe member")


def wait_redis(container, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if run(["docker", "exec", container, "redis-cli", "PING"], timeout=5) == "PONG":
                return {"ping": "PONG", "observed_at": result_now()}
        except (subprocess.SubprocessError, RuntimeError):
            pass
        time.sleep(0.25)
    raise TimeoutError("Queue Redis failed to return PONG after restart")


def wait_projection_drain(seat_id, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pending = int(execute_sql(f"SELECT COUNT(*) FROM seat_projection_job "
            f"WHERE FIND_IN_SET('{int(seat_id)}', seat_ids)>0; SELECT 'F01Q_DRAIN';",
            "F01Q_DRAIN", timeout=10).splitlines()[0])
        if pending == 0:
            return {"pending": 0, "observed_at": result_now()}
        time.sleep(0.25)
    raise TimeoutError("Projection job did not drain after queue Redis recovery")


def probe(output, repeat, redis_container):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite evidence: {output}")
    os.chmod(output, 0o700)
    assert_container(redis_container)
    base, mode = os.environ["BASE_URL"], os.environ["SEAT_CACHE_MODE"]
    account_file = output / "f01q-accounts.local.json"
    token_file = fixture_path = None
    redis_stopped = False
    report = {"schema_version": 1, "fault": "F01Q_queue_redis_stop_restart",
        "project": PROJECT, "mode": mode, "isolation": os.environ.get("SEAT_CACHE_ISOLATION"),
        "repeat": repeat, "queue_redis_container": redis_container,
        "started_at": result_now(), "stages": {}}

    def save():
        write_json(output / "result.json", report)

    try:
        _, token_file = prepare_accounts(base, 2, 1, account_file)
        os.environ["TEST_TOKENS_FILE"] = str(token_file)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        accounts = token_pool_from_env()
        account, new_entry = accounts[0], accounts[1]
        token, member_id = account["accessToken"], int(account["memberId"])
        fixture = importlib.import_module("prepare-fixture")
        fixture_path = fixture.prepare("seat-cache-fault",
            ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json", 30,
            output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = int(manifest["performance_time_id"])
        seat_ids = [int(row["id"]) for row in json.loads(
            (Path(fixture_path).parent / "initial-seats.json").read_text())[:2]]
        key = f"reserve-f01q-{uuid4().hex[:18]}"
        report["identity"] = {"fixture_manifest": str(fixture_path), "member_id": member_id,
            "new_entry_member_id": int(new_entry["memberId"]),
            "performance_time_id": time_id, "seat_id": seat_ids[0], "idempotency_key": key}
        report["stages"]["queue_redis_before"] = wait_redis(redis_container)
        report["stages"]["admitted_before_fault"] = wait_admitted(base, token, time_id)
        before = db_state(member_id, key, seat_ids[0])
        if before["seat_status"] != "AVAILABLE" or before["idempotency_rows"] != 0:
            raise RuntimeError(f"Fixture did not start clean: {before}")
        report["stages"]["database_before_fault"] = before
        save()

        report["stages"]["redis_stop_requested_at"] = result_now()
        run(["docker", "stop", "--time", "1", redis_container], timeout=20)
        redis_stopped = True
        report["stages"]["redis_stopped_at"] = result_now()
        outage_start = time.monotonic()
        try:
            try:
                api_data(base, "POST", "/api/reservations/pre-reserve",
                    {"performanceTimeId": time_id, "seatIds": [seat_ids[0]]}, token,
                    extra_headers={"X-Queue-Performance-Time": str(time_id), "Idempotency-Key": key}, timeout=12)
                outage_response = {"returned_success": True, "http_status": 200}
            except PreparationError as error:
                outage_response = {"returned_success": False, "http_status": error.http_status,
                    "error_type": type(error).__name__, "message": str(error)}
            outage_response["elapsed_seconds"] = time.monotonic() - outage_start
            outage_response["observed_at"] = result_now()
            report["stages"]["booking_during_outage"] = outage_response
            entry_status, entry_body = queue_call(base, "POST", f"/queue/{time_id}/join",
                new_entry["accessToken"], time_id)
            report["stages"]["new_join_during_outage"] = {"http_status": entry_status,
                "body": entry_body, "observed_at": result_now()}
            report["stages"]["database_during_outage"] = db_state(member_id, key, seat_ids[0])
            save()
        finally:
            report["stages"]["redis_restart_requested_at"] = result_now()
            run(["docker", "start", redis_container], timeout=20)
            redis_stopped = False
        report["stages"]["redis_ready_after_restart"] = wait_redis(redis_container)
        status, queue_status = queue_call(base, "GET", f"/queue/{time_id}/status", token, time_id)
        report["stages"]["admission_after_restart"] = {"http_status": status, "body": queue_status}
        new_admission = wait_admitted(base, new_entry["accessToken"], time_id)
        report["stages"]["new_entry_after_restart"] = new_admission

        retry = api_data(base, "POST", "/api/reservations/pre-reserve",
            {"performanceTimeId": time_id, "seatIds": [seat_ids[0]]}, token,
            extra_headers={"X-Queue-Performance-Time": str(time_id), "Idempotency-Key": key}, timeout=15)
        duplicate = api_data(base, "POST", "/api/reservations/pre-reserve",
            {"performanceTimeId": time_id, "seatIds": [seat_ids[0]]}, token,
            extra_headers={"X-Queue-Performance-Time": str(time_id), "Idempotency-Key": key}, timeout=15)
        final = db_state(member_id, key, seat_ids[0])
        if mode in {"WRITE_BACK", "COALESCING"}:
            drain = wait_projection_drain(seat_ids[0])
        else:
            drain = {"pending": 0, "observed_at": result_now()}
        map_rows = api_data(base, "GET", f"/api/seats/{time_id}", token=token,
            extra_headers={"X-Queue-Performance-Time": str(time_id)}, timeout=20)
        seat_map_status = next(row["status"] for row in map_rows if int(row["id"]) == seat_ids[0])
        queue_call(base, "POST", f"/queue/{time_id}/leave", token, time_id)
        queue_call(base, "POST", f"/queue/{time_id}/leave", new_entry["accessToken"], time_id)
        report["stages"]["recovered_booking"] = {"reservation_id": int(retry["id"]),
            "replay_id": int(duplicate["id"]), "database": final,
            "seat_map_status": seat_map_status, "projection_drain": drain}
        outage_db = report["stages"]["database_during_outage"]
        outage = report["stages"]["booking_during_outage"]
        report["verdict"] = {
            "booking_fails_closed_while_queue_redis_is_down": outage["returned_success"] is False
                and outage["http_status"] is not None and outage["http_status"] >= 500,
            "new_queue_entry_fails_closed": report["stages"]["new_join_during_outage"]["http_status"] is not None
                and report["stages"]["new_join_during_outage"]["http_status"] >= 500,
            "no_booking_or_seat_write_during_outage": outage_db["idempotency_rows"] == 0
                and outage_db["reservation_status"] == "MISSING"
                and outage_db["seat_status"] == "AVAILABLE" and outage_db["seat_links"] == 0,
            "queue_redis_recovered": report["stages"]["redis_ready_after_restart"]["ping"] == "PONG",
            "admitted_permit_survived_process_restart": status == 200 and queue_status.get("state") == "admitted",
            "new_entry_recovers_after_redis_restart": new_admission["status"] == 200
                and new_admission["body"].get("state") == "admitted",
            "same_key_retry_and_replay_converged": int(retry["id"]) == int(duplicate["id"])
                and final["idempotency_rows"] == 1 and final["seat_links"] == 1,
            "seat_map_matches_ledger": final["reservation_status"] == "PENDING_PAYMENT"
                and final["seat_status"] == "LOCKED" and seat_map_status == "LOCKED",
            "projection_job_drained": drain["pending"] == 0,
        }
        save()
        if not all(report["verdict"].values()):
            raise RuntimeError(f"F01-Q assertions failed: {report['verdict']}")
        clean_fixture(fixture_path, "delete")
        report["fixture_cleanup"] = "deleted-after-reconciliation"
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
        if redis_stopped:
            try:
                run(["docker", "start", redis_container], timeout=20)
            except Exception:
                pass
        for path in (token_file, account_file, account_file.with_suffix(account_file.suffix + ".lock")):
            if path:
                Path(path).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", required=True, type=int)
    parser.add_argument("--redis-container", required=True)
    args = parser.parse_args()
    probe(args.output, args.repeat, args.redis_container)


if __name__ == "__main__":
    main()
