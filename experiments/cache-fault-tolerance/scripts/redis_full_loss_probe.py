"""F09: flush the entire seat Redis keyspace and verify DB-based map recovery."""

import argparse
import importlib
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import token_pool_from_env
from test_accounts import prepare_accounts
from fault_probe import (container, db_snapshot, metric_snapshot, read_map,
                         redis_command, stage_booking, wait_projection_drain)


def probe(output, repeat):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite F09 result: {output}")
    os.chmod(output, 0o700)
    base, mode = os.environ["BASE_URL"], os.environ["SEAT_CACHE_MODE"]
    app_id, redis_id = container("app"), container("seat-redis")
    report = {"schema_version": 1, "fault": "F09_seat_redis_full_keyspace_loss",
              "project": "imticket-seat-cache", "mode": mode,
              "isolation": os.environ.get("SEAT_CACHE_ISOLATION"), "repeat": repeat,
              "started_at": result_now()}
    account_path = output / "f09-account.local.json"
    token_path = fixture_path = None
    passed = False
    try:
        if mode in {"WRITE_BACK", "COALESCING"}:
            pending = int(execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'F09_EMPTY';",
                                      "F09_EMPTY", timeout=10).splitlines()[0])
            if pending:
                raise RuntimeError(f"Refusing F09 with {pending} pending projection jobs")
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
        seat_id = int(json.loads((Path(fixture_path).parent / "initial-seats.json").read_text())[0]["id"])
        booking = stage_booking(base, token, time_id, seat_id)
        reservation_id = int(booking["id"])
        report["identity"] = {"fixture_manifest": str(fixture_path), "performance_time_id": time_id,
                               "seat_id": seat_id, "reservation_id": reservation_id}
        report["database_before_loss"] = db_snapshot(seat_id, reservation_id)
        report["map_before_loss"] = read_map(base, token, time_id, seat_id)
        report["redis_keys_before_loss"] = int(redis_command(redis_id, "DBSIZE"))
        report["metrics_before_loss"] = metric_snapshot(base)
        report["flush_requested_at"] = result_now()
        report["flushdb_reply"] = redis_command(redis_id, "FLUSHDB")
        report["redis_keys_immediately_after_flush"] = int(redis_command(redis_id, "DBSIZE"))
        report["database_after_loss"] = db_snapshot(seat_id, reservation_id)
        report["map_after_loss"] = read_map(base, token, time_id, seat_id)
        report["redis_keys_immediately_after_rebuild"] = int(redis_command(redis_id, "DBSIZE"))
        report["projection_drain"] = wait_projection_drain()
        report["redis_keys_after_rebuild"] = int(redis_command(redis_id, "DBSIZE"))
        report["database_after_rebuild"] = db_snapshot(seat_id, reservation_id)
        report["metrics_after_rebuild"] = metric_snapshot(base)
        state = report["database_after_rebuild"]
        report["verdict"] = {
            "cache_had_keys_before_loss": report["redis_keys_before_loss"] > 0,
            "entire_keyspace_empty_after_flush": report["flushdb_reply"] == "OK"
                and report["redis_keys_immediately_after_flush"] == 0,
            "booking_ledger_survived": state["reservation_status"] == "PENDING_PAYMENT",
            "map_recovered_from_database": report["map_after_loss"].get("success") is True
                and report["map_after_loss"].get("seat_status") == "LOCKED",
            "physical_projection_reconciled": state["seat_status"] == "LOCKED",
            "projection_queue_drained": report["projection_drain"]["pending"] == 0,
            "cache_repopulated": report["redis_keys_immediately_after_rebuild"] > 0,
        }
        passed = all(report["verdict"].values())
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        if passed:
            clean_fixture(fixture_path, "delete")
            report["fixture_cleanup"] = "deleted-after-verified-recovery"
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
        if token_path and Path(token_path).exists():
            Path(token_path).unlink()
        for private_path in (account_path, account_path.with_name(account_path.name + ".lock")):
            if private_path.exists():
                private_path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", type=int, required=True)
    args = parser.parse_args()
    raise SystemExit(probe(args.output, args.repeat))


if __name__ == "__main__":
    main()
