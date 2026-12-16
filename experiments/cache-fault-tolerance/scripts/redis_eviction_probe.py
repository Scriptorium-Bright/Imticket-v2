"""F13: measure seat-map recovery under Redis LRU eviction and noeviction pressure."""

import argparse
import importlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
from common import result_now, write_json
from fixture_cleanup import clean_fixture
from preparation import token_pool_from_env
from test_accounts import prepare_accounts
from fault_probe import container, db_snapshot, metric_snapshot, read_map, redis_command, stage_booking, wait_projection_drain

MODES = {"CACHE_ASIDE": "v1", "WRITE_THROUGH": "v2", "WRITE_BACK": "v3", "COALESCING": "v4"}
MAXMEMORY = "4194304"
PRESSURE_KEYS = 192
VALUE_BYTES = 65536


def redis_info(redis_id, section):
    values = {}
    for line in redis_command(redis_id, "INFO", section).splitlines():
        if ":" in line and not line.startswith("#"):
            key, value = line.split(":", 1)
            values[key] = value
    return values


def cache_counter(lines, outcome):
    for line in lines or []:
        if f'outcome="{outcome}"' in line:
            try:
                return float(line.split()[-1])
            except (ValueError, IndexError):
                return 0.0
    return 0.0


def resp_command(arguments):
    chunks = [f"*{len(arguments)}\r\n".encode()]
    for value in arguments:
        encoded = value if isinstance(value, bytes) else str(value).encode()
        chunks.extend((f"${len(encoded)}\r\n".encode(), encoded, b"\r\n"))
    return b"".join(chunks)


def inject_pressure(redis_id, repeat):
    value = b"x" * VALUE_BYTES
    payload = b"".join(resp_command(("SET", f"f13:{repeat}:{index}", value))
                       for index in range(PRESSURE_KEYS))
    process = subprocess.run(["docker", "exec", "-i", redis_id, "redis-cli", "--pipe"],
                             input=payload, capture_output=True, timeout=120, check=False)
    stdout = process.stdout.decode("utf-8", "replace")
    stderr = process.stderr.decode("utf-8", "replace")
    match = re.search(r"errors:\s*(\d+),\s*replies:\s*(\d+)", stdout + "\n" + stderr)
    if not match:
        raise RuntimeError(f"Could not parse redis-cli --pipe summary (exit={process.returncode})")
    return {"exit_code": process.returncode, "commands": PRESSURE_KEYS,
            "payload_bytes": len(payload), "errors": int(match.group(1)),
            "replies": int(match.group(2)), "summary": (stdout + stderr)[-1200:]}


def probe(output, repeat):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite F13 evidence in {output}")
    os.chmod(output, 0o700)
    mode = os.environ["SEAT_CACHE_MODE"]
    policy = os.environ["F13_POLICY"]
    if mode not in MODES or policy not in {"allkeys-lru", "noeviction"}:
        raise ValueError(f"Unsupported F13 mode/policy: {mode}/{policy}")

    base = os.environ["BASE_URL"]
    app_id, redis_id = container("app"), container("seat-redis")
    report = {"schema_version": 1, "fault": "F13_seat_redis_memory_pressure",
              "project": "imticket-seat-cache", "version": MODES[mode], "mode": mode,
              "isolation": os.environ.get("SEAT_CACHE_ISOLATION"), "policy": policy,
              "repeat": repeat, "maxmemory_bytes": int(MAXMEMORY),
              "pressure_keys": PRESSURE_KEYS, "value_bytes": VALUE_BYTES,
              "started_at": result_now(), "app_container": app_id,
              "seat_redis_container": redis_id}
    account_path = output / "f13-account.local.json"
    token_path = fixture_path = None
    restored = False
    try:
        # Only the dedicated seat Redis DB is flushed; queue Redis and MySQL are untouched.
        redis_command(redis_id, "FLUSHDB")
        redis_command(redis_id, "CONFIG", "SET", "maxmemory-policy", policy)
        redis_command(redis_id, "CONFIG", "SET", "maxmemory", MAXMEMORY)
        report["redis_config"] = {
            "maxmemory": redis_command(redis_id, "CONFIG", "GET", "maxmemory"),
            "policy": redis_command(redis_id, "CONFIG", "GET", "maxmemory-policy"),
            "memory": redis_info(redis_id, "memory"),
            "stats": redis_info(redis_id, "stats"),
        }
        if redis_command(redis_id, "DBSIZE") != "0":
            raise RuntimeError("Seat Redis was not empty after FLUSHDB")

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
        seat_id = int(json.loads((Path(fixture_path).parent / "initial-seats.json").read_text())[0]["id"] )
        cache_key = f"imticket:seat-map:{MODES[mode]}:{{{time_id}}}:data"

        report["initial_map"] = read_map(base, token, time_id, seat_id)
        report["initial_cache"] = {"exists": redis_command(redis_id, "EXISTS", cache_key) == "1",
                                   "pttl_ms": int(redis_command(redis_id, "PTTL", cache_key))}
        if report["initial_map"].get("seat_status") != "AVAILABLE" or not report["initial_cache"]["exists"]:
            raise RuntimeError("Could not warm AVAILABLE seat-map cache before pressure")
        warm_at = time.monotonic()

        before = redis_info(redis_id, "stats")
        pressure_started = time.monotonic()
        report["pressure"] = inject_pressure(redis_id, repeat)
        pressure_elapsed = time.monotonic() - pressure_started
        after = redis_info(redis_id, "stats")
        evictions_before = int(before.get("evicted_keys", "0"))
        evictions_after = int(after.get("evicted_keys", "0"))
        cache_exists = redis_command(redis_id, "EXISTS", cache_key) == "1"
        cache_pttl = int(redis_command(redis_id, "PTTL", cache_key))
        remaining_before_ttl = report["initial_cache"]["pttl_ms"] - int((time.monotonic() - warm_at) * 1000)
        cache_evicted = (not cache_exists and remaining_before_ttl > 0
                         and evictions_after > evictions_before)
        report["pressure_observation"] = {
            "elapsed_seconds": pressure_elapsed, "errors": report["pressure"]["errors"],
            "replies": report["pressure"]["replies"], "evicted_keys_before": evictions_before,
            "evicted_keys_after": evictions_after, "evictions_delta": evictions_after - evictions_before,
            "cache_data_key": cache_key, "cache_data_exists_after_pressure": cache_exists,
            "cache_data_pttl_ms_after_pressure": cache_pttl,
            "cache_data_evicted_before_ttl": cache_evicted,
            "initial_pttl_remaining_estimate_ms": remaining_before_ttl,
            "memory_after_pressure": redis_info(redis_id, "memory"),
            "dbsize_after_pressure": int(redis_command(redis_id, "DBSIZE")),
        }

        report["booking_fault_boundary_at"] = result_now()
        booking = stage_booking(base, token, time_id, seat_id)
        reservation_id = int(booking["id"])
        report["identity"] = {"fixture_manifest": str(fixture_path), "performance_time_id": time_id,
                              "seat_id": seat_id, "reservation_id": reservation_id}
        report["database_after_booking"] = db_snapshot(seat_id, reservation_id)
        report["projection_drain"] = wait_projection_drain()
        database = db_snapshot(seat_id, reservation_id)
        report["database_after_projection_drain"] = database
        report["metrics_after_booking"] = metric_snapshot(base)

        map_started = time.monotonic()
        report["map_immediately_after_booking"] = read_map(base, token, time_id, seat_id)
        report["cache_after_booking"] = {"exists": redis_command(redis_id, "EXISTS", cache_key) == "1",
                                         "pttl_ms": int(redis_command(redis_id, "PTTL", cache_key))}
        if policy == "noeviction":
            generation_key = f"imticket:seat-map:{MODES[mode]}:{{{time_id}}}:generation"
            redis_command(redis_id, "CONFIG", "SET", "maxmemory", "1")
            report["forced_cache_miss"] = {
                "maxmemory_bytes": 1,
                "deleted_cache_keys": int(redis_command(redis_id, "DEL", cache_key, generation_key)),
            }
            metrics_before = metric_snapshot(base)
            report["map_after_write_rejection"] = read_map(base, token, time_id, seat_id)
            metrics_after = metric_snapshot(base)
            report["metrics_after_write_rejection"] = metrics_after
            report["read_fallback_delta"] = (
                cache_counter(metrics_after, "read_fallback") - cache_counter(metrics_before, "read_fallback"))
        wait_for_ttl = max(0.0, 2.25 - (time.monotonic() - map_started))
        report["ttl_wait_seconds"] = wait_for_ttl
        if wait_for_ttl:
            time.sleep(wait_for_ttl)
        report["map_after_ttl"] = read_map(base, token, time_id, seat_id)
        report["metrics_after_ttl"] = metric_snapshot(base)
        report["redis_after_ttl"] = {"memory": redis_info(redis_id, "memory"),
                                     "stats": redis_info(redis_id, "stats"),
                                     "dbsize": int(redis_command(redis_id, "DBSIZE"))}
        pressure_observed = (report["pressure_observation"]["evictions_delta"] > 0
                             if policy == "allkeys-lru"
                             else report["pressure"]["errors"] > 0
                             and report["pressure_observation"]["evictions_delta"] == 0)
        report["verdict"] = {
            "policy_pressure_observed": pressure_observed,
            "cache_loss_or_write_rejection_observed": (
                report["pressure_observation"]["cache_data_evicted_before_ttl"]
                if policy == "allkeys-lru" else report["pressure"]["errors"] > 0
                and report.get("read_fallback_delta", 0) > 0
                and report.get("map_after_write_rejection", {}).get("seat_status") == "LOCKED"),
            "booking_ledger_survived": database["reservation_status"] == "PENDING_PAYMENT",
            "physical_projection_locked": database["seat_status"] == "LOCKED",
            "projection_jobs_drained": database["pending_projection_jobs"] == 0,
            "map_converged_after_ttl": report["map_after_ttl"].get("success") is True
                and report["map_after_ttl"].get("seat_status") == "LOCKED",
        }
        report["stale_map_observed"] = report["map_immediately_after_booking"].get("seat_status") != "LOCKED"
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        if all(report["verdict"].values()):
            clean_fixture(fixture_path, "delete")
            redis_command(redis_id, "FLUSHDB")
            redis_command(redis_id, "CONFIG", "SET", "maxmemory-policy", "allkeys-lru")
            redis_command(redis_id, "CONFIG", "SET", "maxmemory", "134217728")
            restored = True
            report["fixture_cleanup"] = "deleted-after-ledger-map-reconciliation"
            report["seat_redis_cleanup"] = "FLUSHDB; maxmemory=128MiB; policy=allkeys-lru"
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
        if token_path and Path(token_path).exists():
            Path(token_path).unlink()
        for private in (account_path, account_path.with_name(account_path.name + ".lock")):
            if private.exists():
                private.unlink()
        if restored:
            report["seat_redis_cleanup_verified"] = (
                redis_command(redis_id, "DBSIZE") == "0"
                and "134217728" in redis_command(redis_id, "CONFIG", "GET", "maxmemory"))
            write_json(output / "result.json", report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", type=int, required=True)
    args = parser.parse_args()
    raise SystemExit(probe(args.output, args.repeat))


if __name__ == "__main__":
    main()

