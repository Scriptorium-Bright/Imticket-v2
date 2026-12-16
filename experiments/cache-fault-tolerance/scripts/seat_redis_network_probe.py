"""Disconnect only the dedicated seat Redis from its Compose network and reconcile."""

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
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import api_data, queue_preflight, token_pool_from_env
from test_accounts import prepare_accounts
from fault_probe import container, db_snapshot, metric_snapshot, read_map, redis_command, stage_booking, wait_projection_drain

PROJECT = "imticket-seat-cache"
COMPOSE = ["docker", "compose", "-p", PROJECT, "-f", "docker-compose.yml",
           "-f", "docs/seat-cache/lab/compose.override.yml", "-f",
           "docs/seat-cache/lab/compose.cache.yml"]


def run(command, timeout=30):
    return subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout).stdout.strip()


def redis_network(redis_id):
    value = json.loads(run(["docker", "inspect", redis_id, "--format", "{{json .NetworkSettings.Networks}}"], 10))
    if len(value) != 1:
        raise RuntimeError(f"Expected exactly one dedicated Redis network, got {list(value)}")
    network, settings = next(iter(value.items()))
    aliases = settings.get("Aliases", [])
    if "seat-redis" not in aliases or not network.startswith(PROJECT + "_"):
        raise RuntimeError(f"Unexpected seat Redis endpoint: network={network}, aliases={aliases}")
    return network, aliases


def run_probe(output, repeat):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite evidence in {output}")
    os.chmod(output, 0o700)
    base = os.environ["BASE_URL"]
    app_id, redis_id, queue_id = container("app"), container("seat-redis"), container("redis")
    network, aliases = redis_network(redis_id)
    pending = int(execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'F08_EMPTY';", "F08_EMPTY", 10).splitlines()[0])
    if pending:
        raise RuntimeError(f"Refusing F08 with {pending} pending projection jobs")

    token_path = None
    fixture_path = None
    disconnected = False
    report = {"schema_version": 1, "scenario": "F08-seat-redis-network-disconnect", "project": PROJECT,
              "repeat": repeat, "mode": os.environ.get("SEAT_CACHE_MODE"), "app_container": app_id,
              "seat_redis_container": redis_id, "queue_redis_container": queue_id,
              "network": network, "network_aliases": aliases, "results": {}}
    try:
        _, token_path = prepare_accounts(base, 1, 1)
        os.environ["TEST_TOKENS_FILE"] = str(token_path)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        os.environ["K6_QUEUE_ENABLED"] = "true"
        token = token_pool_from_env()[0]["accessToken"]
        fixture = importlib.import_module("prepare-fixture")
        fixture_path = fixture.prepare("seat-cache-fault", ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json",
                                       30, output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = manifest["performance_time_id"]
        seat_id = json.loads((Path(fixture_path).parent / "initial-seats.json").read_text())[0]["id"]
        booking = stage_booking(base, token, time_id, seat_id)
        reservation_id = booking["id"]
        report["identity"] = {"performance_time_id": time_id, "seat_id": seat_id, "reservation_id": reservation_id}
        report["database_before_fault"] = db_snapshot(seat_id, reservation_id)
        report["redis_process_ping_before"] = redis_command(redis_id, "PING")
        report["queue_redis_ping_before"] = redis_command(queue_id, "PING")
        report["map_before_fault"] = read_map(base, token, time_id, seat_id)
        report["prometheus_before_fault"] = metric_snapshot(base)
        if report["map_before_fault"].get("seat_status") != "LOCKED":
            raise RuntimeError("Pre-fault map does not show the committed LOCKED hold")

        report["fault_injected_at"] = result_now()
        outage_start = time.monotonic()
        run(["docker", "network", "disconnect", network, redis_id], 20)
        disconnected = True
        report["network_disconnected"] = True
        try:
            report["redis_process_ping_during_partition"] = redis_command(redis_id, "PING")
            report["queue_redis_ping_during_partition"] = redis_command(queue_id, "PING")
            report["map_during_partition"] = read_map(base, token, time_id, seat_id)
            report["partition_probe_seconds"] = time.monotonic() - outage_start
            report["database_during_partition"] = db_snapshot(seat_id, reservation_id)
            report["prometheus_during_partition"] = metric_snapshot(base)
        finally:
            report["network_reconnected_at"] = result_now()
            run(["docker", "network", "connect", "--alias", "seat-redis", "--alias", aliases[0], network, redis_id], 20)
            disconnected = False

        report["map_after_reconnect"] = read_map(base, token, time_id, seat_id)
        report["queue_redis_ping_after"] = redis_command(queue_id, "PING")
        report["database_after_recovery"] = db_snapshot(seat_id, reservation_id)
        report["projection_drain"] = wait_projection_drain()
        report["prometheus_after_recovery"] = metric_snapshot(base)
        report["verdict"] = {
            "redis_process_stayed_up": report["redis_process_ping_during_partition"] == "PONG",
            "queue_redis_unaffected": report["queue_redis_ping_during_partition"] == "PONG" and report["queue_redis_ping_after"] == "PONG",
            "partition_map_succeeded": report["map_during_partition"].get("success") is True,
            "partition_map_matches_ledger": report["map_during_partition"].get("seat_status") == "LOCKED",
            "reconnected_map_matches_ledger": report["map_after_reconnect"].get("success") is True and report["map_after_reconnect"].get("seat_status") == "LOCKED",
            "reservation_survived": report["database_after_recovery"]["reservation_status"] == "PENDING_PAYMENT",
            "projection_queue_drained": report["projection_drain"]["pending"] == 0,
        }
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        if all(report["verdict"].values()):
            clean_fixture(fixture_path, "delete")
            report["fixture_cleanup"] = "deleted-after-verified-recovery"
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
        if disconnected:
            try:
                run(["docker", "network", "connect", "--alias", "seat-redis", "--alias", aliases[0], network, redis_id], 20)
            except Exception as error:
                (output / "network-reconnect-error.txt").write_text(f"{type(error).__name__}: {error}\n")
        if token_path and Path(token_path).exists():
            Path(token_path).unlink()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", required=True, type=int)
    args = parser.parse_args()
    raise SystemExit(run_probe(args.output, args.repeat))
