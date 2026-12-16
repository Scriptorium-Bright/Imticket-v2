"""V2 reservation-write probe under one-way MySQL response latency."""

import argparse
import importlib
import json
import os
import signal
import sys
import threading
import time
import urllib.request
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
sys.path.insert(0, str(SCRIPTS))

from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import PreparationError, api_data, queue_preflight, token_pool_from_env
from test_accounts import prepare_accounts
from cold_cache_probe import container, redis_status
from mysql_latency_pool_probe import (apply_delay, hikari_snapshot, mysql_endpoint_veth,
                                      remove_delay, tc_qdisc)

PROJECT = "imticket-seat-cache"
HIKARI_TIMEOUT = "hikaricp_connections_timeout_total"


def run(command, timeout=30):
    import subprocess
    return subprocess.run(command, check=True, capture_output=True, text=True,
                          timeout=timeout).stdout.strip()


def prometheus_snapshot(base):
    with urllib.request.urlopen(base.rstrip("/") + "/actuator/prometheus", timeout=8) as response:
        lines = response.read().decode("utf-8").splitlines()
    return [line for line in lines if (
        "seat_cache_operations_total" in line
        or "reservation_creation_transaction_seconds_count" in line
        or HIKARI_TIMEOUT in line
    )]


def metric_value(lines, name, outcome=None):
    for line in lines or []:
        metric, _, raw = line.partition(" ")
        if not metric.startswith(name):
            continue
        if outcome is not None and f'outcome="{outcome}"' not in metric:
            continue
        try:
            return float(raw)
        except ValueError:
            return None
    return 0.0


def mysql_status_snapshot():
    marker = "V2_BOOKING_DELAY_STATUS"
    names = ("Com_select", "Com_insert", "Com_update", "Innodb_rows_read",
             "Innodb_rows_updated", "Innodb_os_log_written", "Innodb_data_written")
    quoted = ",".join(f"'{name}'" for name in names)
    sql = f"SHOW GLOBAL STATUS WHERE Variable_name IN ({quoted});\nSELECT '{marker}';\n"
    values = {}
    for line in execute_sql(sql, marker, timeout=20).splitlines():
        pair = line.split("\t")
        if len(pair) == 2:
            try:
                values[pair[0]] = int(pair[1])
            except ValueError:
                continue
    if len(values) != len(names):
        raise RuntimeError(f"Incomplete MySQL status snapshot: {values}")
    return values


def database_booking_snapshot(member_id, key, seat_id):
    marker = "V2_BOOKING_DELAY_BOOKING"
    sql = f"""
SELECT JSON_OBJECT(
  'idempotency_rows',
    (SELECT COUNT(*) FROM reservation_idempotency
     WHERE member_id={int(member_id)} AND idempotency_key='{key}'),
  'idempotency_status',
    COALESCE((SELECT status FROM reservation_idempotency
              WHERE member_id={int(member_id)} AND idempotency_key='{key}' LIMIT 1), 'MISSING'),
  'reservation_id',
    (SELECT reservation_id FROM reservation_idempotency
     WHERE member_id={int(member_id)} AND idempotency_key='{key}' LIMIT 1),
  'reservation_status',
    COALESCE((SELECT r.reservation_status FROM reservation_idempotency ri
              JOIN reservation r ON r.id=ri.reservation_id
              WHERE ri.member_id={int(member_id)} AND ri.idempotency_key='{key}' LIMIT 1), 'MISSING'),
  'seat_status', s.seat_status,
  'seat_links',
    (SELECT COUNT(*) FROM reserved_seat rs
     WHERE rs.seat_id=s.id AND rs.reservation_id=(
       SELECT reservation_id FROM reservation_idempotency
       WHERE member_id={int(member_id)} AND idempotency_key='{key}' LIMIT 1
     ))
)
FROM seat s WHERE s.id={int(seat_id)};
SELECT '{marker}';
"""
    return json.loads(execute_sql(sql, marker, timeout=20).splitlines()[0])


def map_snapshot(base, token, time_id, seat_id):
    result = {}

    def read():
        rows = api_data(base, "GET", f"/api/seats/{time_id}", token=token,
                        extra_headers={"X-Queue-Performance-Time": str(time_id)}, timeout=45)
        row = next((value for value in rows if value.get("id") == seat_id), None)
        if row is None:
            raise RuntimeError(f"Seat {seat_id} is absent from the public map")
        result.update({"status": row["status"], "seat_count": len(rows)})

    queue_preflight(base, time_id, token, timeout=45, verify_admitted=read)
    return result


def book(base, token, time_id, member_id, seat_id, key, timeout=90):
    result = {"idempotency_key": key, "seat_id": seat_id, "started_at": result_now()}
    started = time.monotonic()
    try:
        def reserve():
            result["response"] = api_data(
                base, "POST", "/api/reservations/pre-reserve",
                {"performanceTimeId": time_id, "seatIds": [seat_id]}, token,
                extra_headers={
                    "X-Queue-Performance-Time": str(time_id),
                    "Idempotency-Key": key,
                },
                timeout=timeout,
                request_context=f"v2-booking-delay seat={seat_id}",
            )

        queue_preflight(base, time_id, token, timeout=45, verify_admitted=reserve)
        result["http_success"] = True
        result["reservation_id"] = result["response"].get("id")
    except PreparationError as error:
        result.update({
            "http_success": False,
            "http_status": error.http_status,
            "error_type": type(error).__name__,
            "error": str(error),
            "error_details": error.details,
        })
    except Exception as error:
        result.update({
            "http_success": False,
            "error_type": type(error).__name__,
            "error": str(error),
        })
    result["client_elapsed_ms"] = (time.monotonic() - started) * 1000
    result["finished_at"] = result_now()
    result["database"] = database_booking_snapshot(member_id, key, seat_id)
    return result


def sample_hikari(base, stop, rows, interval=0.1):
    while not stop.is_set():
        try:
            rows.append({"at": result_now(), "values": hikari_snapshot(base)})
        except Exception as error:
            rows.append({"at": result_now(), "error": f"{type(error).__name__}: {error}"})
        stop.wait(interval)


def probe(output, repeat, delay_ms):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite V2 booking-delay evidence: {output}")
    os.chmod(output, 0o700)

    base = os.environ["BASE_URL"]
    mode = os.environ["SEAT_CACHE_MODE"]
    if mode != "WRITE_THROUGH":
        raise RuntimeError(f"V2-only probe refuses mode={mode}")
    if delay_ms < 1 or delay_ms > 2000:
        raise ValueError("Delay must be in range 1..2000 ms")

    app_id, mysql_id = container("app"), container("mysql")
    redis_id = container("seat-redis")
    endpoint = mysql_endpoint_veth(mysql_id)
    interface = endpoint["host_veth"]
    qdisc_before = tc_qdisc(interface)
    if "noqueue" not in qdisc_before or "netem" in qdisc_before:
        raise RuntimeError(f"Refusing unexpected MySQL veth qdisc: {qdisc_before}")
    pending = int(execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'V2_DELAY_EMPTY';",
                              "V2_DELAY_EMPTY", timeout=15).splitlines()[0])
    if pending != 0:
        raise RuntimeError(f"V2 lab must have no write-back jobs, found {pending}")

    report = {
        "schema_version": 1,
        "fault": "V2_booking_write_under_MySQL_one_way_egress_delay",
        "project": PROJECT,
        "mode": mode,
        "isolation": os.environ.get("SEAT_CACHE_ISOLATION"),
        "repeat": repeat,
        "delay_ms": delay_ms,
        "app_container": app_id,
        "mysql_container": mysql_id,
        "seat_redis_container": redis_id,
        "mysql_network_endpoint": endpoint,
        "qdisc_before": qdisc_before,
        "started_at": result_now(),
        "stages": {},
    }
    account_path = output / "v2-account.local.json"
    token_path = fixture_path = None
    fixture_cleaned = False
    delay_attempted = False
    try:
        _, token_path = prepare_accounts(base, 1, 1, account_path)
        os.environ["TEST_TOKENS_FILE"] = str(token_path)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        os.environ["K6_QUEUE_ENABLED"] = "true"
        token_entry = token_pool_from_env()[0]
        token, member_id = token_entry["accessToken"], int(token_entry["memberId"])

        fixture_module = importlib.import_module("prepare-fixture")
        fixture_path = fixture_module.prepare(
            "musical-low", ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json",
            30, output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = int(manifest["performance_time_id"])
        initial = json.loads((Path(fixture_path).parent / "initial-seats.json").read_text())
        if len(initial) < 2:
            raise RuntimeError("V2 delay fixture needs at least two seats")
        baseline_seat, delayed_seat = int(initial[0]["id"]), int(initial[1]["id"])
        report["identity"] = {
            "fixture_manifest": str(fixture_path),
            "performance_time_id": time_id,
            "member_id": member_id,
            "baseline_seat_id": baseline_seat,
            "delayed_seat_id": delayed_seat,
        }

        run(["docker", "exec", redis_id, "redis-cli", "FLUSHDB"])
        report["stages"]["hikari_before"] = hikari_snapshot(base)
        report["stages"]["mysql_before"] = mysql_status_snapshot()
        report["stages"]["redis_before"] = redis_status(redis_id)
        report["stages"]["prometheus_before"] = prometheus_snapshot(base)
        report["stages"]["baseline_map_before_booking"] = map_snapshot(
            base, token, time_id, baseline_seat)
        baseline_key = f"v2-delay-{uuid4().hex}"
        report["stages"]["baseline_booking"] = book(
            base, token, time_id, member_id, baseline_seat, baseline_key)
        report["stages"]["baseline_map_after_booking"] = map_snapshot(
            base, token, time_id, baseline_seat)
        if report["stages"]["baseline_map_after_booking"]["status"] != "LOCKED":
            raise RuntimeError("Baseline V2 write-through did not expose the committed LOCKED seat")

        # Refresh the map immediately before the delayed transaction so the V2 callback
        # exercises the warm-map update path with the production-like two-second TTL.
        report["stages"]["delayed_map_before_booking"] = map_snapshot(
            base, token, time_id, delayed_seat)
        delayed_key = f"v2-delay-{uuid4().hex}"
        report["stages"]["hikari_before_delay"] = hikari_snapshot(base)
        report["stages"]["prometheus_before_delay"] = prometheus_snapshot(base)
        report["stages"]["mysql_before_delay"] = mysql_status_snapshot()
        report["stages"]["qdisc_apply_started_at"] = result_now()
        delay_attempted = True
        report["stages"]["qdisc_applied"] = apply_delay(interface, delay_ms)
        samples, stop = [], threading.Event()
        sampler = threading.Thread(target=sample_hikari, args=(base, stop, samples), daemon=True)
        sampler.start()
        try:
            report["stages"]["delayed_booking"] = book(
                base, token, time_id, member_id, delayed_seat, delayed_key, timeout=120)
        finally:
            stop.set()
            sampler.join(timeout=3)
            report["stages"]["delayed_hikari_samples"] = samples
            cleanup = remove_delay(interface, delay_ms)
            delay_attempted = False
            report["stages"]["qdisc_cleanup"] = cleanup

        report["stages"]["prometheus_after_delay"] = prometheus_snapshot(base)
        report["stages"]["mysql_after_delay"] = mysql_status_snapshot()
        report["stages"]["redis_after_delay"] = redis_status(redis_id)
        delayed = report["stages"]["delayed_booking"]
        report["stages"]["same_key_replay_after_delay"] = book(
            base, token, time_id, member_id, delayed_seat, delayed_key, timeout=45)

        report["stages"]["map_after_delay"] = map_snapshot(
            base, token, time_id, baseline_seat)
        report["stages"]["map_after_delay_delayed_seat"] = map_snapshot(
            base, token, time_id, delayed_seat)
        report["stages"]["mysql_after_reconciliation"] = mysql_status_snapshot()
        report["stages"]["prometheus_after_reconciliation"] = prometheus_snapshot(base)
        report["stages"]["hikari_after_reconciliation"] = hikari_snapshot(base)

        baseline_db = report["stages"]["baseline_booking"]["database"]
        replay = report["stages"].get("same_key_replay_after_delay")
        delayed_db = (replay or delayed).get("database", {})
        delayed_map = report["stages"]["map_after_delay_delayed_seat"]
        timeout_before = report["stages"]["hikari_before_delay"].get(HIKARI_TIMEOUT)
        timeout_after = report["stages"]["hikari_after_reconciliation"].get(HIKARI_TIMEOUT)
        if timeout_before is None or timeout_after is None:
            raise RuntimeError("Hikari acquisition-timeout metric was missing from a scrape")
        updated_before = metric_value(
            report["stages"]["prometheus_before_delay"], "seat_cache_operations_total",
            "write_through_updated")
        updated_after = metric_value(
            report["stages"]["prometheus_after_reconciliation"], "seat_cache_operations_total",
            "write_through_updated")
        report["verdict"] = {
            "baseline_booking_committed": (
                baseline_db.get("idempotency_rows") == 1
                and baseline_db.get("reservation_status") == "PENDING_PAYMENT"
                and baseline_db.get("seat_status") == "LOCKED"
                and baseline_db.get("seat_links") == 1
            ),
            "delayed_booking_response_received": delayed.get("http_success") is True,
            "delayed_booking_reconciled": (
                delayed_db.get("idempotency_rows") == 1
                and delayed_db.get("reservation_status") == "PENDING_PAYMENT"
                and delayed_db.get("seat_status") == "LOCKED"
                and delayed_db.get("seat_links") == 1
            ),
            "no_duplicate_idempotency_or_seat_link": (
                delayed_db.get("idempotency_rows") == 1 and delayed_db.get("seat_links") == 1
            ),
            "same_key_replay_returns_same_reservation": (
                (replay or {}).get("http_success") is True
                and str((replay or {}).get("reservation_id")) == str(delayed_db.get("reservation_id"))
            ),
            "baseline_map_matches_database": report["stages"]["map_after_delay"]["status"] == "LOCKED",
            "delayed_map_matches_database": delayed_map.get("status") == "LOCKED",
            "hikari_timeout_delta": timeout_after - timeout_before,
            "write_through_updated_delta": updated_after - updated_before,
            "qdisc_restored": report["stages"]["qdisc_cleanup"].get("restored_to_noqueue") is True,
        }
        safety_keys = (
            "baseline_booking_committed", "delayed_booking_reconciled",
            "no_duplicate_idempotency_or_seat_link", "same_key_replay_returns_same_reservation",
            "baseline_map_matches_database", "delayed_map_matches_database", "qdisc_restored",
        )
        report["verdict"]["safety_passed"] = all(report["verdict"][key] for key in safety_keys)
        report["verdict"]["request_path_passed"] = (
            report["verdict"]["delayed_booking_response_received"]
            and report["verdict"]["hikari_timeout_delta"] == 0
        )
        report["mysql_delay_delta"] = {
            key: report["stages"]["mysql_after_delay"][key] - report["stages"]["mysql_before_delay"][key]
            for key in report["stages"]["mysql_before_delay"]
        }
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        if report["verdict"]["safety_passed"]:
            clean_fixture(fixture_path, "delete")
            fixture_cleaned = True
            report["fixture_cleanup"] = "deleted-after-reconciliation"
            report["finished_at"] = result_now()
            write_json(output / "result.json", report)
        return 0 if report["verdict"]["safety_passed"] else 1
    except Exception as error:
        report["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "deleted-after-reconciliation" if fixture_cleaned else "retained-for-investigation"
        write_json(output / "result.json", report)
        raise
    finally:
        if delay_attempted:
            try:
                report["stages"]["qdisc_cleanup"] = remove_delay(interface, delay_ms)
                write_json(output / "result.json", report)
            except Exception as error:
                report["qdisc_cleanup_error"] = f"{type(error).__name__}: {error}"
                write_json(output / "result.json", report)
        if token_path and Path(token_path).exists():
            Path(token_path).unlink()
        if account_path.exists():
            account_path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", required=True, type=int)
    parser.add_argument("--delay-ms", required=True, type=int)
    args = parser.parse_args()
    signal.signal(signal.SIGINT, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    raise SystemExit(probe(args.output, args.repeat, args.delay_ms))


if __name__ == "__main__":
    main()
