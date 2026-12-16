"""F06: synchronized seat-map reads against cold and warm cache states."""

import argparse
import concurrent.futures
import importlib
import json
import os
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import api_data, token_pool_from_env
from test_accounts import prepare_accounts

PROJECT = "imticket-seat-cache"
COMPOSE = ["docker", "compose", "-p", PROJECT, "-f", "docker-compose.yml",
           "-f", "docs/seat-cache/lab/compose.override.yml", "-f",
           "docs/seat-cache/lab/compose.cache.yml"]


def run(command, timeout=30):
    return subprocess.run(command, check=True, capture_output=True, text=True,
                          timeout=timeout).stdout.strip()


def container(service, required=True):
    value = run(COMPOSE + ["ps", "-q", service])
    if not value:
        if required:
            raise RuntimeError(f"Missing dedicated service: {service}")
        return None
    label = run(["docker", "inspect", value, "--format",
                 '{{index .Config.Labels "com.docker.compose.project"}}'])
    if label != PROJECT:
        raise RuntimeError(f"Refusing non-lab container: {service}")
    return value


def mysql_status():
    marker = "F06_STATUS"
    sql = "SHOW GLOBAL STATUS WHERE Variable_name IN " \
          "('Com_select','Innodb_rows_read','Innodb_buffer_pool_read_requests','Innodb_buffer_pool_reads');\n" \
          f"SELECT '{marker}';\n"
    result = execute_sql(sql, marker, timeout=15)
    values = {}
    for line in result.splitlines():
        pair = line.split("\t")
        if len(pair) == 2:
            try:
                values[pair[0]] = int(pair[1])
            except ValueError:
                continue
    if len(values) != 4:
        raise RuntimeError(f"Could not read all MySQL counters: {values}")
    return values


def redis_status(redis_id):
    if not redis_id:
        return None
    text = run(["docker", "exec", redis_id, "redis-cli", "INFO", "stats"])
    values = {}
    for line in text.splitlines():
        if ":" not in line or line.startswith("#"):
            continue
        key, raw = line.split(":", 1)
        if key in {"keyspace_hits", "keyspace_misses", "total_commands_processed",
                   "instantaneous_ops_per_sec", "evicted_keys"}:
            values[key] = int(raw) if raw.isdigit() else raw
    values["dbsize"] = int(run(["docker", "exec", redis_id, "redis-cli", "DBSIZE"]))
    return values


def metric_snapshot(base):
    try:
        with urllib.request.urlopen(base + "/actuator/prometheus", timeout=8) as response:
            lines = response.read().decode().splitlines()
        return [line for line in lines if "seat_cache" in line.lower()]
    except (OSError, UnicodeError):
        return None


def hold_queue_permit(base, time_id, token):
    path = f"/queue/{time_id}"
    headers = {"Accept": "application/json", "Authorization": f"Bearer {token}",
               "X-Queue-Performance-Time": str(time_id)}

    def call(method, suffix):
        request = urllib.request.Request(base + path + suffix,
            data=b"" if method == "POST" else None, headers=headers, method=method)
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode())

    call("POST", "/join")
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        status = call("GET", "/status")
        if status.get("state") == "admitted":
            return lambda: call("POST", "/leave")
        if status.get("state") != "waiting":
            raise RuntimeError(f"Unexpected Queue status: {status}")
        time.sleep(.1)
    raise TimeoutError("Queue admission exceeded 60 seconds")


def percentile(values, ratio):
    values = sorted(values)
    if not values:
        return None
    return values[min(len(values) - 1, int((len(values) - 1) * ratio + .5))]


def one_read(base, token, time_id, seat_count, gate):
    started = time.monotonic()
    gate.wait(timeout=15)
    request = urllib.request.Request(base + f"/api/seats/{time_id}", headers={
        "Accept": "application/json", "Authorization": f"Bearer {token}",
        "X-Queue-Performance-Time": str(time_id)})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            status, body = response.status, response.read()
        envelope = json.loads(body.decode())
        seats = envelope.get("data") if isinstance(envelope, dict) else None
        valid = status == 200 and envelope.get("success") is True and isinstance(seats, list) \
                and len(seats) == seat_count and all(row.get("status") == "AVAILABLE" for row in seats)
        return {"ok": valid, "status": status, "ms": (time.monotonic() - started) * 1000,
                "bytes": len(body), "error": None if valid else "invalid response or seat state"}
    except urllib.error.HTTPError as error:
        return {"ok": False, "status": error.code, "ms": (time.monotonic() - started) * 1000,
                "error": f"HTTP {error.code}"}
    except Exception as error:
        return {"ok": False, "status": None, "ms": (time.monotonic() - started) * 1000,
                "error": f"{type(error).__name__}: {error}"}


def burst(base, token, time_id, seat_count, count):
    gate = threading.Barrier(count + 1)
    started = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=count) as pool:
        futures = [pool.submit(one_read, base, token, time_id, seat_count, gate) for _ in range(count)]
        gate.wait(timeout=20)
        rows = [future.result(timeout=75) for future in futures]
    elapsed = time.monotonic() - started
    latencies = [row["ms"] for row in rows]
    return {"request_count": count, "success_count": sum(row["ok"] for row in rows),
        "error_count": sum(not row["ok"] for row in rows),
        "status_counts": {str(code): sum(row["status"] == code for row in rows)
                          for code in sorted({row["status"] for row in rows}, key=str)},
        "elapsed_seconds": elapsed, "throughput_rps": count / elapsed if elapsed else None,
        "latency_ms": {"min": min(latencies), "mean": statistics.fmean(latencies),
            "p50": percentile(latencies, .50), "p95": percentile(latencies, .95),
            "p99": percentile(latencies, .99), "max": max(latencies)},
        "body_bytes": {"min": min((row.get("bytes", 0) for row in rows), default=0),
                       "max": max((row.get("bytes", 0) for row in rows), default=0)},
        "errors": [row for row in rows if not row["ok"]]}


def delta(left, right):
    return {key: right[key] - left[key] for key in left.keys() & right.keys()}


def probe(output, repeat, concurrency):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite F06 evidence in {output}")
    os.chmod(output, 0o700)
    base, mode = os.environ["BASE_URL"], os.environ["SEAT_CACHE_MODE"]
    redis_id = container("seat-redis", required=mode != "OFF")
    report = {"schema_version": 1, "fault": "F06_cold_cache_concurrent_burst",
        "project": PROJECT, "mode": mode, "isolation": os.environ.get("SEAT_CACHE_ISOLATION"),
        "repeat": repeat, "concurrency": concurrency, "seat_map_rps": os.environ.get("SEAT_MAP_RPS"),
        "started_at": result_now(), "stages": {}}
    account_path = output / "f06-account.local.json"
    token_path = fixture_path = None
    leave = None
    passed = False
    try:
        if mode in {"WRITE_BACK", "COALESCING"}:
            jobs = int(execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'F06_EMPTY';",
                                   "F06_EMPTY", timeout=10).splitlines()[0])
            if jobs:
                raise RuntimeError(f"Projection queue is not empty: {jobs}")
        _, token_path = prepare_accounts(base, 1, 1, account_path)
        os.environ["TEST_TOKENS_FILE"] = str(token_path)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        os.environ["K6_QUEUE_ENABLED"] = "true"
        token = token_pool_from_env()[0]["accessToken"]
        fixture_path = importlib.import_module("prepare-fixture").prepare(
            "seat-cache-fault", ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json",
            30, output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = int(manifest["performance_time_id"])
        seat_count = int(manifest["conditions"]["seatCount"])
        leave = hold_queue_permit(base, time_id, token)
        report["identity"] = {"fixture_manifest": str(fixture_path), "performance_time_id": time_id,
                               "seat_count": seat_count}

        if redis_id:
            report["seat_redis_flush"] = run(["docker", "exec", redis_id, "redis-cli", "FLUSHDB"])
            run(["docker", "exec", redis_id, "redis-cli", "CONFIG", "RESETSTAT"])
            report["seat_redis_cold_state"] = redis_status(redis_id)
            if report["seat_redis_cold_state"]["dbsize"] != 0:
                raise RuntimeError("Seat Redis was not empty at the start of the cold burst")
        report["metrics_before"] = metric_snapshot(base)
        report["mysql_before_cold"] = mysql_status()
        report["redis_before_cold"] = redis_status(redis_id)
        report["cold_started_at"] = result_now()
        report["cold_burst"] = burst(base, token, time_id, seat_count, concurrency)
        report["cold_finished_at"] = result_now()
        report["mysql_after_cold"] = mysql_status()
        report["mysql_cold_delta"] = delta(report["mysql_before_cold"], report["mysql_after_cold"])
        report["redis_after_cold"] = redis_status(redis_id)
        report["redis_cold_delta"] = (delta(report["redis_before_cold"], report["redis_after_cold"])
                                       if redis_id else None)
        report["metrics_after_cold"] = metric_snapshot(base)

        report["warm_started_at"] = result_now()
        report["warm_burst"] = burst(base, token, time_id, seat_count, concurrency)
        report["warm_finished_at"] = result_now()
        report["mysql_after_warm"] = mysql_status()
        report["mysql_warm_delta"] = delta(report["mysql_after_cold"], report["mysql_after_warm"])
        report["redis_after_warm"] = redis_status(redis_id)
        report["redis_warm_delta"] = (delta(report["redis_after_cold"], report["redis_after_warm"])
                                       if redis_id else None)
        report["metrics_after_warm"] = metric_snapshot(base)
        if mode in {"WRITE_BACK", "COALESCING"}:
            report["projection_jobs_after"] = int(execute_sql(
                "SELECT COUNT(*) FROM seat_projection_job; SELECT 'F06_JOBS';",
                "F06_JOBS", timeout=10).splitlines()[0])
        state = json.loads(execute_sql(
            f"SELECT JSON_OBJECT('total',COUNT(*),'available',SUM(seat_status='AVAILABLE'),"
            f"'locked',SUM(seat_status='LOCKED'),'reserved',SUM(seat_status='RESERVED')) "
            f"FROM seat WHERE performance_time_id={time_id}; SELECT 'F06_STATE';",
            "F06_STATE", timeout=10).splitlines()[0])
        report["database_seat_state"] = state
        report["verdict"] = {"cold_burst_all_reads_valid": report["cold_burst"]["success_count"] == concurrency,
            "warm_burst_all_reads_valid": report["warm_burst"]["success_count"] == concurrency,
            "seat_redis_empty_before_burst": report.get("seat_redis_cold_state", {}).get("dbsize", 0) == 0,
            "database_seats_unchanged": state == {"total": seat_count, "available": seat_count,
                "locked": 0, "reserved": 0},
            "projection_queue_empty": report.get("projection_jobs_after", 0) == 0}
        passed = all(report["verdict"].values())
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        if passed:
            clean_fixture(fixture_path, "delete")
            report["fixture_cleanup"] = "deleted-after-reconciliation"
            report["finished_at"] = result_now()
            write_json(output / "result.json", report)
        return 0 if passed else 1
    except Exception as error:
        report["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        raise
    finally:
        if leave:
            try:
                leave()
            except Exception as error:
                report["queue_leave_error"] = f"{type(error).__name__}: {error}"
                if (output / "result.json").exists():
                    write_json(output / "result.json", report)
        if token_path and Path(token_path).exists():
            Path(token_path).unlink()
        for private_path in (account_path, account_path.with_name(account_path.name + ".lock")):
            if private_path.exists():
                private_path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", type=int, required=True)
    parser.add_argument("--concurrency", type=int, default=64)
    args = parser.parse_args()
    if not 2 <= args.concurrency <= 200:
        raise SystemExit("Concurrency must be in the range 2..200")
    raise SystemExit(probe(args.output, args.repeat, args.concurrency))


if __name__ == "__main__":
    main()
