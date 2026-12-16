"""Repeatable seat-Redis outage probe against one disposable fixture."""

import argparse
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
COMPOSE = ["docker", "compose", "-p", PROJECT, "-f", "docker-compose.yml",
           "-f", "docs/seat-cache/lab/compose.override.yml", "-f",
           "docs/seat-cache/lab/compose.cache.yml"]


def run(command, timeout=30):
    return subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout).stdout.strip()


def container(service):
    value = run(COMPOSE + ["ps", "-q", service])
    if not value:
        raise RuntimeError(f"Missing dedicated service container: {service}")
    project = run(["docker", "inspect", value, "--format",
                   '{{index .Config.Labels "com.docker.compose.project"}}'])
    if project != PROJECT:
        raise RuntimeError(f"Refusing to operate on non-lab container: {service}")
    return value


def db_snapshot(seat_id, reservation_id):
    sql = f"""
SELECT JSON_OBJECT(
  'seat_status', s.seat_status,
  'reservation_status', r.reservation_status,
  'pending_projection_jobs', (SELECT COUNT(*) FROM seat_projection_job))
FROM seat s JOIN reserved_seat rs ON rs.seat_id = s.id
JOIN reservation r ON r.id = rs.reservation_id
WHERE s.id = {int(seat_id)} AND r.id = {int(reservation_id)};
SELECT 'FAULT_PROBE_SNAPSHOT';
"""
    output = execute_sql(sql, "FAULT_PROBE_SNAPSHOT", timeout=15)
    return json.loads(output.splitlines()[0])


def redis_command(redis_id, *arguments):
    return run(["docker", "exec", redis_id, "redis-cli", *arguments])


def wait_redis(redis_id, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if redis_command(redis_id, "PING") == "PONG":
                return time.monotonic()
        except (subprocess.SubprocessError, RuntimeError):
            pass
        time.sleep(0.25)
    raise TimeoutError("seat Redis did not become ready")


def read_map(base, token, time_id, seat_id):
    captured = {}
    headers = {"X-Queue-Performance-Time": str(time_id)}

    def get_map():
        rows = api_data(base, "GET", f"/api/seats/{time_id}", token=token,
                        extra_headers=headers, timeout=30)
        row = next((value for value in rows if value["id"] == seat_id), None)
        if row is None:
            raise ValueError("Target seat absent from seat map")
        captured["status"] = row["status"]
        return row["status"]

    try:
        queue_preflight(base, time_id, token, timeout=30, verify_admitted=get_map)
        return {"success": True, "seat_status": captured.get("status"), "observed_at": result_now()}
    except (PreparationError, OSError, ValueError) as error:
        return {"success": False, "error_type": type(error).__name__,
                "error": str(error), "observed_at": result_now()}


def metric_snapshot(base):
    try:
        from urllib.error import URLError
        from urllib.request import urlopen
        with urlopen(base + "/actuator/prometheus", timeout=5) as response:
            lines = response.read().decode("utf-8").splitlines()
        return [line for line in lines if line.startswith("seat_cache_operations_total")]
    except (OSError, UnicodeError, URLError):
        return None


def wait_projection_drain(timeout_seconds=60):
    started = time.monotonic()
    pending = None
    while time.monotonic() - started < timeout_seconds:
        value = execute_sql(
            "SELECT COUNT(*) FROM seat_projection_job; SELECT 'FAULT_PROBE_DRAIN';",
            "FAULT_PROBE_DRAIN", timeout=10).splitlines()[0]
        pending = int(value)
        if pending == 0:
            break
        time.sleep(0.25)
    return {"pending": pending, "elapsed_seconds": time.monotonic() - started,
            "observed_at": result_now()}


def stage_booking(base, token, time_id, seat_id):
    key = uuid4().hex
    headers = {"X-Queue-Performance-Time": str(time_id), "Idempotency-Key": f"fault-hold-{key}"}
    result = {}

    def reserve():
        result.update(api_data(base, "POST", "/api/reservations/pre-reserve",
                               {"performanceTimeId": time_id, "seatIds": [seat_id]}, token,
                               extra_headers=headers, timeout=30))

    queue_preflight(base, time_id, token, timeout=30, verify_admitted=reserve)
    return result


def run_probe(output, repeat):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite existing fault evidence in {output}")
    os.chmod(output, 0o700)
    started = result_now()
    app_id, redis_id = container("app"), container("seat-redis")
    base = os.environ["BASE_URL"]
    queue_id = container("redis")
    pending_before = int(execute_sql(
        "SELECT COUNT(*) FROM seat_projection_job; SELECT 'FAULT_PROBE_EMPTY';",
        "FAULT_PROBE_EMPTY", timeout=10).splitlines()[0])
    if pending_before:
        raise RuntimeError(f"Refusing to inject while {pending_before} projection jobs are pending")

    token_path = None
    fixture_path = None
    completed = False
    report = {"schema_version": 1, "project": PROJECT, "repeat": repeat,
              "app_container": app_id, "seat_redis_container": redis_id,
              "queue_redis_container": queue_id, "started_at": started,
              "mode": os.environ.get("SEAT_CACHE_MODE"), "results": {}}
    try:
        _, token_path = prepare_accounts(base, 1, 1)
        os.environ["TEST_TOKENS_FILE"] = str(token_path)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        os.environ["K6_QUEUE_ENABLED"] = "true"
        token = token_pool_from_env()[0]["accessToken"]
        fixture = __import__("importlib").import_module("prepare-fixture")
        fixture_path = fixture.prepare(
            "seat-cache-fault", ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json",
            30, output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = manifest["performance_time_id"]
        seat_id = json.loads((Path(fixture_path).parent / "initial-seats.json").read_text())[0]["id"]
        booking = stage_booking(base, token, time_id, seat_id)
        reservation_id = booking["id"]
        report["identity"] = {"fixture_manifest": str(fixture_path), "performance_time_id": time_id,
                               "seat_id": seat_id, "reservation_id": reservation_id}
        report["database_before_fault"] = db_snapshot(seat_id, reservation_id)
        report["redis_keys_before_fault"] = redis_command(redis_id, "DBSIZE")
        report["prometheus_before_fault"] = metric_snapshot(base)

        baseline_map = read_map(base, token, time_id, seat_id)
        report["baseline_map"] = baseline_map
        if not baseline_map.get("success") or baseline_map.get("seat_status") != "LOCKED":
            raise RuntimeError(f"Pre-fault seat map was not LOCKED: {baseline_map}")

        report["fault_injected_at"] = result_now()
        run(["docker", "stop", "--time", "1", redis_id], timeout=20)
        outage_started = time.monotonic()
        try:
            report["queue_redis_ping_during_outage"] = redis_command(queue_id, "PING")
            report["map_during_redis_outage"] = read_map(base, token, time_id, seat_id)
            report["outage_read_elapsed_seconds"] = time.monotonic() - outage_started
            report["database_during_outage"] = db_snapshot(seat_id, reservation_id)
        finally:
            report["redis_restart_requested_at"] = result_now()
            redis_restart_started = time.monotonic()
            run(["docker", "start", redis_id], timeout=20)
        ready_at = wait_redis(redis_id)
        report["redis_ready_at"] = result_now()
        report["redis_startup_seconds"] = ready_at - redis_restart_started
        report["map_after_redis_restart"] = read_map(base, token, time_id, seat_id)
        report["projection_drain"] = wait_projection_drain()
        report["database_after_recovery"] = db_snapshot(seat_id, reservation_id)
        report["redis_keys_after_rebuild"] = redis_command(redis_id, "DBSIZE")
        report["prometheus_after_recovery"] = metric_snapshot(base)

        outage = report["map_during_redis_outage"]
        recovered = report["map_after_redis_restart"]
        database = report["database_after_recovery"]
        report["verdict"] = {
            "database_booking_survived": database["reservation_status"] == "PENDING_PAYMENT",
            "outage_read_succeeded": outage.get("success") is True,
            "outage_map_matches_ledger": outage.get("seat_status") == "LOCKED",
            "recovery_read_succeeded": recovered.get("success") is True,
            "recovery_map_matches_ledger": recovered.get("seat_status") == "LOCKED",
            "projection_queue_drained": report["projection_drain"]["pending"] == 0,
            "queue_redis_remained_available": report["queue_redis_ping_during_outage"] == "PONG",
        }
        completed = all(report["verdict"].values())
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        if completed:
            clean_fixture(fixture_path, "delete")
            report["fixture_cleanup"] = "deleted-after-verified-recovery"
            report["finished_at"] = result_now()
            write_json(output / "result.json", report)
        return 0 if completed else 1
    except Exception as error:
        report["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        raise
    finally:
        if token_path and Path(token_path).exists():
            Path(token_path).unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", required=True, type=int)
    args = parser.parse_args()
    raise SystemExit(run_probe(args.output, args.repeat))


if __name__ == "__main__":
    main()
