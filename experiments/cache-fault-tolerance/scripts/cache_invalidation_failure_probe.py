"""F11: fail seat-cache Lua callbacks after the booking ledger commits."""

import argparse
import importlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))

from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import queue_preflight, token_pool_from_env
from test_accounts import prepare_accounts
from fault_probe import container, metric_snapshot, read_map, redis_command, stage_booking, wait_projection_drain

VERSION = {"CACHE_ASIDE": "v1", "WRITE_THROUGH": "v2", "WRITE_BACK": "v3", "COALESCING": "v4"}
TTL_SECONDS = int(os.environ.get("SEAT_CACHE_TTL", "20s").removesuffix("s"))


def db_snapshot(seat_id):
    seat_id = int(seat_id)
    sql = f"""SELECT JSON_OBJECT(
 'physical_seat', s.seat_status,
 'active_reservations', (SELECT COUNT(DISTINCT r.id) FROM reserved_seat rs
   JOIN reservation r ON r.id=rs.reservation_id
   WHERE rs.seat_id=s.id AND r.reservation_status IN ('PENDING_PAYMENT','CONFIRMED')),
 'active_seat_links', (SELECT COUNT(*) FROM reserved_seat rs
   JOIN reservation r ON r.id=rs.reservation_id
   WHERE rs.seat_id=s.id AND r.reservation_status IN ('PENDING_PAYMENT','CONFIRMED')),
 'pending_jobs', (SELECT COUNT(*) FROM seat_projection_job))
FROM seat s WHERE s.id={seat_id};
SELECT 'F11_DB';
"""
    output = execute_sql(sql, "F11_DB", timeout=10)
    return json.loads(output.splitlines()[0])


def cache_failure_counter(lines, mode):
    expected = "write_through_failure" if mode == "WRITE_THROUGH" else "invalidate_failure"
    for line in lines or []:
        if f'outcome="{expected}"' in line:
            try:
                return float(line.split()[-1])
            except (ValueError, IndexError):
                return 0.0
    return 0.0


def redis_script_permission(redis_id, command):
    arguments = ("return 1", "0") if command == "EVAL" else ("0" * 40, "0")
    return redis_command(redis_id, "ACL", "DRYRUN", "default", command, *arguments)


def set_script_permission(redis_id, enabled):
    if enabled:
        redis_command(redis_id, "ACL", "SETUSER", "default", "reset", "on", "nopass",
                      "sanitize-payload", "~*", "&*", "+@all")
    else:
        redis_command(redis_id, "ACL", "SETUSER", "default", "-eval", "-evalsha")


def reserve_once(base, token, time_id, seat_id):
    result = {}
    key = "f11-contended-" + uuid4().hex

    def request_reservation():
        request = Request(
            f"{base}/api/reservations/pre-reserve",
            data=json.dumps({"performanceTimeId": time_id, "seatIds": [seat_id]}).encode(),
            headers={
                "Accept": "application/json",
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json",
                "Idempotency-Key": key,
                "X-Queue-Performance-Time": str(time_id),
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=30) as response:
                status, raw = response.status, response.read()
        except HTTPError as error:
            status, raw = error.code, error.read()
        try:
            envelope = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError):
            envelope = {"raw_body": raw.decode("utf-8", "replace")[:1000]}
        result.update({"http_status": status, "body": envelope, "idempotency_key": key})

    queue_preflight(base, time_id, token, timeout=30, verify_admitted=request_reservation)
    return result


def probe(output, repeat):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite F11 evidence in {output}")
    os.chmod(output, 0o700)
    mode = os.environ["SEAT_CACHE_MODE"]
    if mode not in VERSION:
        raise ValueError(f"F11 applies to cache modes {sorted(VERSION)}, got {mode}")

    base = os.environ["BASE_URL"]
    app_id = container("app")
    redis_id = container("seat-redis")
    report = {
        "schema_version": 1,
        "fault": "F11_post_commit_seat_cache_script_failure",
        "version": VERSION[mode],
        "mode": mode,
        "isolation": os.environ.get("SEAT_CACHE_ISOLATION"),
        "repeat": repeat,
        "cache_ttl_seconds": TTL_SECONDS,
        "app_container": app_id,
        "seat_redis_container": redis_id,
        "started_at": result_now(),
    }
    redis_fault_active = False
    fixture_path = None
    token_path = None
    account_path = output / "f11-accounts.local.json"
    completed = False
    try:
        # F11 changes only the dedicated seat Redis; Queue Redis and MySQL stay available.
        redis_command(redis_id, "FLUSHDB")
        before_eval = redis_script_permission(redis_id, "EVAL")
        before_evalsha = redis_script_permission(redis_id, "EVALSHA")
        if before_eval != "OK" or before_evalsha != "OK":
            raise RuntimeError("Seat Redis default ACL did not allow EVAL and EVALSHA before F11")
        report["acl_before"] = redis_command(redis_id, "ACL", "LIST")
        if report["acl_before"] != "user default on nopass sanitize-payload ~* &* +@all":
            raise RuntimeError("F11 requires the stock isolated Redis default ACL; refusing to rewrite other ACL state")

        _, token_path = prepare_accounts(base, 2, 2, account_path)
        os.environ["TEST_TOKENS_FILE"] = str(token_path)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        os.environ["K6_QUEUE_ENABLED"] = "true"
        tokens = token_pool_from_env()
        if len(tokens) < 2:
            raise RuntimeError("F11 requires two distinct test-account tokens")
        token_a, token_b = tokens[0]["accessToken"], tokens[1]["accessToken"]
        fixture = importlib.import_module("prepare-fixture")
        fixture_path = fixture.prepare(
            "seat-cache-fault",
            ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json",
            30,
            output / "fixture.env.sh",
        )
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = int(manifest["performance_time_id"])
        seat_id = int(json.loads((Path(fixture_path).parent / "initial-seats.json").read_text())[0]["id"])
        report["identity"] = {"fixture_manifest": str(fixture_path), "performance_time_id": time_id,
                               "seat_id": seat_id}

        report["map_before_booking"] = read_map(base, token_a, time_id, seat_id)
        key = f"imticket:seat-map:{VERSION[mode]}:{{{time_id}}}:data"
        report["cache_before_booking"] = {
            "exists": redis_command(redis_id, "EXISTS", key) == "1",
            "pttl_ms": int(redis_command(redis_id, "PTTL", key)),
        }
        if (not report["map_before_booking"].get("success")
                or report["map_before_booking"].get("seat_status") != "AVAILABLE"
                or not report["cache_before_booking"]["exists"]):
            raise RuntimeError("Could not warm an AVAILABLE seat-map cache before F11")

        before_metrics = metric_snapshot(base)
        started = time.monotonic()
        set_script_permission(redis_id, enabled=False)
        redis_fault_active = True
        report["script_permissions_during_fault"] = {
            "eval": redis_script_permission(redis_id, "EVAL"),
            "evalsha": redis_script_permission(redis_id, "EVALSHA"),
        }
        if any("no permissions" not in str(value).lower()
               for value in report["script_permissions_during_fault"].values()):
            raise RuntimeError("EVAL/EVALSHA ACL denial was not established")
        report["fault_injected_at"] = result_now()

        booking = stage_booking(base, token_a, time_id, seat_id)
        report["first_booking"] = {"reservation_id": int(booking["id"]), "http_success": True}
        report["database_after_commit"] = db_snapshot(seat_id)
        report["cache_failure_counter_before_restore"] = {
            "expected_outcome": "write_through_failure" if mode == "WRITE_THROUGH" else "invalidate_failure",
            "before": cache_failure_counter(before_metrics, mode),
            "after": cache_failure_counter(metric_snapshot(base), mode),
        }
        report["stale_map_during_fault"] = read_map(base, token_a, time_id, seat_id)
        report["cache_after_stale_read"] = {
            "exists": redis_command(redis_id, "EXISTS", key) == "1",
            "pttl_ms": int(redis_command(redis_id, "PTTL", key)),
        }
        report["stale_elapsed_seconds"] = time.monotonic() - started

        report["competing_booking"] = reserve_once(base, token_b, time_id, seat_id)
        report["database_after_competing_booking"] = db_snapshot(seat_id)

        # Restore ACL immediately; TTL expiration is tested with normal Redis commands.
        set_script_permission(redis_id, enabled=True)
        redis_fault_active = False
        report["acl_after_restore"] = redis_command(redis_id, "ACL", "LIST")
        report["script_permissions_after_restore"] = {
            "eval": redis_script_permission(redis_id, "EVAL"),
            "evalsha": redis_script_permission(redis_id, "EVALSHA"),
        }
        report["acl_restored_at"] = result_now()

        expiry_started = time.monotonic()
        while int(redis_command(redis_id, "PTTL", key)) > 0:
            if time.monotonic() - expiry_started > TTL_SECONDS + 10:
                raise TimeoutError("The stale seat-map key did not expire within its configured TTL")
            time.sleep(0.2)
        report["ttl_expired_at"] = result_now()
        report["ttl_expiry_wait_seconds"] = time.monotonic() - expiry_started
        report["map_after_ttl"] = read_map(base, token_a, time_id, seat_id)
        report["projection_drain"] = wait_projection_drain()
        report["database_after_recovery"] = db_snapshot(seat_id)
        if report["database_after_recovery"]["pending_jobs"] != 0:
            raise RuntimeError("Write-back jobs did not drain after F11")
        report["map_after_worker_drain"] = read_map(base, token_a, time_id, seat_id)

        failure = report["cache_failure_counter_before_restore"]
        failed = report["competing_booking"]
        after_failure = report["database_after_competing_booking"]
        stale = report["stale_map_during_fault"]
        recovered = report["map_after_worker_drain"]
        report["verdict"] = {
            "first_booking_committed": report["database_after_commit"]["active_reservations"] == 1,
            "cache_callback_failure_observed": failure["after"] > failure["before"],
            "stale_available_map_observed": stale.get("success") is True and stale.get("seat_status") == "AVAILABLE",
            "cache_key_survived_until_ttl": report["cache_after_stale_read"]["exists"]
                and report["cache_after_stale_read"]["pttl_ms"] > 0,
            "competing_booking_rejected": failed.get("http_status") == 409
                and failed.get("body", {}).get("errorCode") == "SEAT_UNAVAILABLE",
            "no_duplicate_active_booking": after_failure["active_reservations"] == 1
                and after_failure["active_seat_links"] == 1,
            "map_converged_after_ttl": report["map_after_ttl"].get("success") is True
                and report["map_after_ttl"].get("seat_status") == "LOCKED",
            "physical_projection_converged": report["database_after_recovery"]["physical_seat"] == "LOCKED",
            "jobs_drained": report["database_after_recovery"]["pending_jobs"] == 0,
            "map_still_matches_after_drain": recovered.get("success") is True
                and recovered.get("seat_status") == "LOCKED",
            "acl_restored": report["acl_after_restore"] == report["acl_before"]
                and report["script_permissions_after_restore"] == {"eval": "OK", "evalsha": "OK"},
        }
        completed = all(report["verdict"].values())
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        if completed:
            clean_fixture(fixture_path, "delete")
            redis_command(redis_id, "FLUSHDB")
            report["fixture_cleanup"] = "deleted-after-ledger-cache-reconciliation"
            report["seat_redis_cleanup"] = "FLUSHDB; original maxmemory/policy unchanged"
            report["finished_at"] = result_now()
            write_json(output / "result.json", report)
            return 0
        return 1
    except Exception as error:
        report["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        raise
    finally:
        if redis_fault_active:
            try:
                set_script_permission(redis_id, enabled=True)
                report["acl_restored_in_finally"] = True
            except Exception as error:
                report["acl_restore_error"] = {"type": type(error).__name__, "message": str(error)}
            write_json(output / "result.json", report)
        if token_path and Path(token_path).exists():
            Path(token_path).unlink()
        for private in (account_path, account_path.with_name(account_path.name + ".lock")):
            if private.exists():
                private.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", type=int, required=True)
    args = parser.parse_args()
    raise SystemExit(probe(args.output, args.repeat))


if __name__ == "__main__":
    main()
