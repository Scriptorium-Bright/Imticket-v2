"""F08: detach only dedicated MySQL from its lab network and verify recovery."""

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
from fault_probe import container, metric_snapshot, wait_projection_drain
from mysql_outage_probe import (booking_state, claim_state, error_info, read_map,
                                reserve, run, wait_claim_expiry, wait_mysql)

PROJECT = "imticket-seat-cache"


def mysql_network(mysql_id):
    networks = json.loads(run(["docker", "inspect", mysql_id, "--format",
                               "{{json .NetworkSettings.Networks}}"], 10))
    if len(networks) != 1:
        raise RuntimeError(f"Expected one dedicated MySQL network, got {list(networks)}")
    name, details = next(iter(networks.items()))
    aliases = details.get("Aliases", [])
    if not name.startswith(PROJECT + "_") or "mysql" not in aliases:
        raise RuntimeError(f"Unexpected MySQL network/aliases: {name}, {aliases}")
    return name, aliases


def db_process_ping(mysql_id):
    return run(["docker", "exec", mysql_id, "sh", "-ec",
                'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysqladmin -uroot '
                "--protocol=tcp -h127.0.0.1 ping"], 10)


def wait_app_database(base, token, time_id, reservation_id, timeout=90):
    """Measure when a DB-backed application read works again after reconnect."""
    started = time.monotonic()
    deadline = started + timeout
    attempts = 0
    last_error = None
    while time.monotonic() < deadline:
        attempts += 1
        try:
            def read_reservation():
                api_data(base, "GET", f"/api/reservations/{int(reservation_id)}", token=token,
                         extra_headers={"X-Queue-Performance-Time": str(time_id)}, timeout=5)
            queue_preflight(base, time_id, token, timeout=5, verify_admitted=read_reservation)
            return {"recovered": True, "ready_at": result_now(),
                    "elapsed_seconds": time.monotonic() - started,
                    "attempts": attempts, "last_error": last_error}
        except PreparationError as error:
            last_error = error_info(error)
            time.sleep(1)
    return {"recovered": False, "elapsed_seconds": time.monotonic() - started,
            "attempts": attempts, "last_error": last_error}


def probe(output, repeat):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite F08 evidence in {output}")
    os.chmod(output, 0o700)
    mode = os.environ["SEAT_CACHE_MODE"]
    base = os.environ["BASE_URL"]
    app_id, mysql_id = container("app"), container("mysql")
    project = run(["docker", "inspect", mysql_id, "--format",
                   '{{index .Config.Labels "com.docker.compose.project"}}'], 10)
    if project != PROJECT:
        raise RuntimeError("Refusing to detach a non-lab MySQL container")
    network, aliases = mysql_network(mysql_id)
    pending = int(execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'F08_DB_EMPTY';",
                              "F08_DB_EMPTY", timeout=10).splitlines()[0])
    if pending:
        raise RuntimeError(f"Refusing F08 DB partition with {pending} pending projection jobs")

    partition_target_seconds = int(os.environ.get("F08_PARTITION_HOLD_SECONDS", "40"))
    if partition_target_seconds < 1:
        raise ValueError("F08_PARTITION_HOLD_SECONDS must be positive")
    report = {"schema_version": 1, "protocol_version": 4,
              "fault": "F08_MySQL_network_partition",
              "project": PROJECT, "mode": mode, "isolation": os.environ.get("SEAT_CACHE_ISOLATION"),
              "repeat": repeat, "app_container": app_id, "mysql_container": mysql_id,
              "partition_target_seconds": partition_target_seconds,
              "automatic_recovery_timeout_seconds": 90,
              "mysql_network": network, "mysql_aliases_before": aliases,
              "started_at": result_now()}
    account_file = output / "f08-account.local.json"
    token_file = fixture_path = None
    disconnected = False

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
            (Path(fixture_path).parent / "initial-seats.json").read_text())[:2]]
        existing_key, outage_key = f"f08-db-before-{uuid4().hex}", f"f08-db-during-{uuid4().hex}"
        existing = reserve(base, token, time_id, seat_ids[0], existing_key)
        report["identity"] = {"fixture_manifest": str(fixture_path), "member_id": member_id,
                              "performance_time_id": time_id, "seats": seat_ids,
                              "existing_reservation_id": int(existing["id"]),
                              "outage_idempotency_key": outage_key}
        report["before_partition"] = {
            "existing_booking": booking_state(member_id, existing_key, seat_ids[0]),
            "seat_map": read_map(base, token, time_id, set(seat_ids)),
            "mysql_process_ping": db_process_ping(mysql_id),
        }
        if report["before_partition"]["seat_map"] != {seat_ids[0]: "LOCKED", seat_ids[1]: "AVAILABLE"}:
            raise RuntimeError("Could not warm expected map before MySQL partition")

        report["partition_requested_at"] = result_now()
        fault_started = time.monotonic()
        run(["docker", "network", "disconnect", network, mysql_id], 20)
        disconnected = True
        report["network_detached"] = True
        report["mysql_process_ping_during_partition"] = db_process_ping(mysql_id)

        try:
            try:
                report["map_during_partition"] = {
                    "success": True,
                    "seats": read_map(base, token, time_id, set(seat_ids))}
            except PreparationError as error:
                report["map_during_partition"] = {"success": False, "error": error_info(error)}

            sent = {"reached_endpoint": False}

            def send_outage_reservation():
                sent["reached_endpoint"] = True
                sent["response"] = reserve(base, token, time_id, seat_ids[1], outage_key)

            try:
                send_outage_reservation()
                report["reservation_during_partition"] = {
                    "success": True, "reservation_id": int(sent["response"]["id"])}
            except PreparationError as error:
                report["reservation_during_partition"] = {
                    "success": False, "reached_endpoint": sent["reached_endpoint"],
                    "error": error_info(error)}
            report["partition_probe_seconds"] = time.monotonic() - fault_started
            remaining = partition_target_seconds - (time.monotonic() - fault_started)
            report["partition_hold_wait_seconds"] = max(0.0, remaining)
            if remaining > 0:
                time.sleep(remaining)
            report["partition_actual_seconds"] = time.monotonic() - fault_started
            report["partition_target_met"] = report["partition_actual_seconds"] >= partition_target_seconds
        finally:
            report["network_reconnect_requested_at"] = result_now()
            run(["docker", "network", "connect", "--alias", "mysql",
                 "--alias", "imticket-seat-cache-mysql-1", network, mysql_id], 20)
            disconnected = False

        report["mysql_query_ready_at"] = wait_mysql()
        report["mysql_process_ping_after_reconnect"] = db_process_ping(mysql_id)
        report["app_database_recovery"] = wait_app_database(
            base, token, time_id, report["identity"]["existing_reservation_id"])
        report["existing_booking_after_reconnect"] = booking_state(member_id, existing_key, seat_ids[0])
        report["outage_claim_after_reconnect"] = claim_state(member_id, outage_key)
        save()

        if not report["app_database_recovery"]["recovered"]:
            restart_started = time.monotonic()
            report["manual_restart_recovery"] = {"required": True,
                "restart_requested_at": result_now()}
            save()
            run(["docker", "restart", app_id], 60)
            report["manual_restart_recovery"]["container_restart_completed_at"] = result_now()
            report["manual_restart_recovery"]["database_read"] = wait_app_database(
                base, token, time_id, report["identity"]["existing_reservation_id"], timeout=120)
            report["manual_restart_recovery"]["elapsed_seconds"] = time.monotonic() - restart_started
            save()
            if not report["manual_restart_recovery"]["database_read"]["recovered"]:
                raise TimeoutError("Application DB-backed read did not recover after app restart")
        else:
            report["manual_restart_recovery"] = {"required": False}

        report["claim_before_retry"] = wait_claim_expiry(member_id, outage_key, timeout=65)
        first_retry = reserve(base, token, time_id, seat_ids[1], outage_key)
        second_retry = reserve(base, token, time_id, seat_ids[1], outage_key)
        report["recovered_booking"] = {
            "first_id": int(first_retry["id"]), "second_id": int(second_retry["id"]),
            "database": booking_state(member_id, outage_key, seat_ids[1]),
        }
        drain = wait_projection_drain()
        report["projection_drain"] = drain
        report["final_map"] = read_map(base, token, time_id, set(seat_ids))
        report["final_metrics"] = metric_snapshot(base)
        report["verdict"] = {
            "mysql_process_stayed_up": "alive" in report["mysql_process_ping_during_partition"].lower(),
            "app_database_read_recovered": report["manual_restart_recovery"].get("database_read",
                report["app_database_recovery"])["recovered"],
            "request_rejected_during_partition": report["reservation_during_partition"].get("success") is False
                and report["reservation_during_partition"].get("reached_endpoint", False)
                and (report["reservation_during_partition"]["error"]["http_status"] is None
                     or report["reservation_during_partition"]["error"]["http_status"] >= 500),
            "preexisting_booking_survived": report["existing_booking_after_reconnect"]["reservation_status"] == "PENDING_PAYMENT",
            "same_key_retry_is_single_booking": first_retry["id"] == second_retry["id"]
                and report["recovered_booking"]["database"]["idempotency_rows"] == 1
                and report["recovered_booking"]["database"]["seat_links"] == 1,
            "final_map_matches_db": report["final_map"] == {seat_ids[0]: "LOCKED", seat_ids[1]: "LOCKED"},
            "projection_jobs_drained": drain["pending"] == 0,
        }
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        save()
        if not all(report["verdict"].values()):
            raise RuntimeError(f"F08 database partition assertions failed: {report['verdict']}")
        clean_fixture(fixture_path, "delete")
        report["fixture_cleanup"] = "deleted-after-verified-recovery"
        report["finished_at"] = result_now()
        save()
        return 0
    except Exception as error:
        report["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        save()
        raise
    finally:
        if disconnected:
            try:
                run(["docker", "network", "connect", "--alias", "mysql",
                     "--alias", "imticket-seat-cache-mysql-1", network, mysql_id], 20)
            except Exception as error:
                (output / "network-reconnect-error.txt").write_text(f"{type(error).__name__}: {error}\n")
        if token_file and Path(token_file).exists():
            Path(token_file).unlink()
        for path in (account_file, account_file.with_suffix(account_file.suffix + ".lock")):
            path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", type=int, required=True)
    args = parser.parse_args()
    raise SystemExit(probe(args.output, args.repeat))


if __name__ == "__main__":
    main()

