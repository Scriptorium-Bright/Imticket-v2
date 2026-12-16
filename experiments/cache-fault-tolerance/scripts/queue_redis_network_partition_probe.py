"""F08: isolate Queue Redis from the lab network while keeping the process alive."""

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
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import result_now, write_json
from fixture_cleanup import clean_fixture
from preparation import PreparationError, token_pool_from_env
from test_accounts import prepare_accounts
from fault_probe import wait_projection_drain
from mysql_outage_probe import booking_state, read_map, reserve
from queue_redis_probe import assert_container, db_state, queue_call, wait_admitted, wait_redis

PROJECT = "imticket-seat-cache"


def run(command, timeout=30):
    return subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout).stdout.strip()


def queue_redis_endpoint(container_id):
    project = run(["docker", "inspect", container_id, "--format",
                   '{{index .Config.Labels "com.docker.compose.project"}}'], 10)
    if project != PROJECT:
        raise RuntimeError(f"Refusing non-lab Queue Redis (project={project!r})")
    networks = json.loads(run(["docker", "inspect", container_id, "--format",
                               "{{json .NetworkSettings.Networks}}"], 10))
    if len(networks) != 1:
        raise RuntimeError(f"Expected one Queue Redis network, got {list(networks)}")
    network, details = next(iter(networks.items()))
    aliases = details.get("Aliases", [])
    if not network.startswith(PROJECT + "_") or "redis" not in aliases:
        raise RuntimeError(f"Unexpected Queue Redis endpoint: {network}, {aliases}")
    return network, aliases


def network_connected(container_id, network):
    networks = json.loads(run(["docker", "inspect", container_id, "--format",
                               "{{json .NetworkSettings.Networks}}"], 10))
    return network in networks


def ensure_connected(container_id, network, aliases):
    if network_connected(container_id, network):
        return
    command = ["docker", "network", "connect"]
    for alias in dict.fromkeys(aliases):
        command.extend(["--alias", alias])
    command.extend([network, container_id])
    run(command, 20)


def error_info(error):
    details = getattr(error, "details", {}) or {}
    return {"type": type(error).__name__, "http_status": getattr(error, "http_status", None),
            "exception_class": details.get("exception_class"), "reason_class": details.get("reason_class")}


def probe(output, repeat, redis_container, partition_target_seconds):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite F08 evidence in {output}")
    os.chmod(output, 0o700)

    assert_container(redis_container)
    network, aliases = queue_redis_endpoint(redis_container)
    base, mode = os.environ["BASE_URL"], os.environ["SEAT_CACHE_MODE"]
    report = {"schema_version": 1, "protocol_version": 1,
              "fault": "F08_Queue_Redis_network_partition",
              "project": PROJECT, "mode": mode,
              "isolation": os.environ.get("SEAT_CACHE_ISOLATION"), "repeat": repeat,
              "queue_redis_container": redis_container, "network": network,
              "network_aliases_before": aliases,
              "partition_target_seconds": partition_target_seconds, "stages": {}}
    account_file = output / "f08-queue-accounts.local.json"
    token_file = fixture_path = None
    try:
        _, token_file = prepare_accounts(base, 2, 1, account_file)
        os.environ["TEST_TOKENS_FILE"] = str(token_file)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        accounts = token_pool_from_env()
        account, new_entry = accounts[0], accounts[1]
        token, member_id = account["accessToken"], int(account["memberId"])
        fixture = importlib.import_module("prepare-fixture")
        fixture_path = fixture.prepare(
            "seat-cache-fault", ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json",
            30, output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = int(manifest["performance_time_id"])
        seat_ids = [int(row["id"]) for row in json.loads(
            (Path(fixture_path).parent / "initial-seats.json").read_text())[:2]]
        existing_key, outage_key = f"f08-queue-before-{uuid4().hex}", f"f08-queue-during-{uuid4().hex}"
        existing = reserve(base, token, time_id, seat_ids[0], existing_key)
        report["identity"] = {"fixture_manifest": str(fixture_path), "member_id": member_id,
                              "new_entry_member_id": int(new_entry["memberId"]),
                              "performance_time_id": time_id, "seat_ids": seat_ids,
                              "existing_reservation_id": int(existing["id"]),
                              "existing_idempotency_key": existing_key,
                              "outage_idempotency_key": outage_key}
        report["stages"]["queue_redis_before"] = wait_redis(redis_container)
        report["stages"]["existing_booking_before"] = booking_state(member_id, existing_key, seat_ids[0])
        report["stages"]["map_before"] = read_map(base, token, time_id, set(seat_ids))
        report["stages"]["admitted_before_partition"] = wait_admitted(base, token, time_id)
        report["stages"]["database_before_partition"] = db_state(member_id, outage_key, seat_ids[1])
        if report["stages"]["existing_booking_before"]["reservation_status"] != "PENDING_PAYMENT":
            raise RuntimeError("Could not establish the pre-existing committed reservation")
        if report["stages"]["map_before"] != {seat_ids[0]: "LOCKED", seat_ids[1]: "AVAILABLE"}:
            raise RuntimeError("Pre-fault map does not match the expected fixture state")
        if report["stages"]["database_before_partition"]["idempotency_rows"] != 0:
            raise RuntimeError("Outage idempotency key was already present before fault injection")
        write_json(output / "result.json", report)

        fault_started = time.monotonic()
        report["stages"]["network_disconnect_requested_at"] = result_now()
        run(["docker", "network", "disconnect", network, redis_container], 20)
        report["stages"]["network_detached"] = True
        report["stages"]["redis_process_ping_during_partition"] = run(
            ["docker", "exec", redis_container, "redis-cli", "PING"], 10)
        report["stages"]["redis_endpoint_detached"] = not network_connected(redis_container, network)

        try:
            started = time.monotonic()
            try:
                result = reserve(base, token, time_id, seat_ids[1], outage_key)
                report["stages"]["booking_during_partition"] = {
                    "success": True, "reservation_id": int(result["id"])}
            except PreparationError as error:
                report["stages"]["booking_during_partition"] = {
                    "success": False, "error": error_info(error),
                    "request_reached_reservation_handler": False}
            report["stages"]["booking_during_partition"]["elapsed_seconds"] = time.monotonic() - started

            join_status, join_body = queue_call(base, "POST", f"/queue/{time_id}/join",
                                                new_entry["accessToken"], time_id)
            report["stages"]["new_join_during_partition"] = {
                "http_status": join_status, "body": join_body}
            during_status_code, status_body = queue_call(base, "GET", f"/queue/{time_id}/status", token, time_id)
            report["stages"]["existing_status_during_partition"] = {
                "http_status": during_status_code, "body": status_body}
            report["stages"]["database_during_partition"] = db_state(member_id, outage_key, seat_ids[1])
            report["stages"]["existing_booking_during_partition"] = booking_state(
                member_id, existing_key, seat_ids[0])
            probe_seconds = time.monotonic() - fault_started
            remaining = partition_target_seconds - probe_seconds
            if remaining > 0:
                time.sleep(remaining)
            report["stages"]["partition_window_before_reconnect_seconds"] = time.monotonic() - fault_started
            report["stages"]["partition_target_met"] = (
                report["stages"]["partition_window_before_reconnect_seconds"] >= partition_target_seconds)
        finally:
            report["stages"]["network_reconnect_requested_at"] = result_now()
            ensure_connected(redis_container, network, aliases)

        report["stages"]["network_connected_after_partition"] = network_connected(redis_container, network)
        report["stages"]["queue_redis_after"] = wait_redis(redis_container)
        recovered_status_code, queue_status = queue_call(base, "GET", f"/queue/{time_id}/status", token, time_id)
        report["stages"]["existing_admission_after_reconnect"] = {
            "http_status": recovered_status_code, "body": queue_status}
        report["stages"]["new_entry_after_reconnect"] = wait_admitted(base, new_entry["accessToken"], time_id)

        first_retry = reserve(base, token, time_id, seat_ids[1], outage_key)
        second_retry = reserve(base, token, time_id, seat_ids[1], outage_key)
        report["stages"]["recovered_booking"] = {
            "first_id": int(first_retry["id"]), "second_id": int(second_retry["id"]),
            "database": booking_state(member_id, outage_key, seat_ids[1]),
            "existing_database": booking_state(member_id, existing_key, seat_ids[0]),
            "final_map": read_map(base, token, time_id, set(seat_ids)),
            "projection_drain": wait_projection_drain(),
        }
        report["verdict"] = {
            "queue_redis_process_stayed_up": report["stages"]["redis_process_ping_during_partition"] == "PONG",
            "queue_redis_network_endpoint_was_detached": report["stages"]["redis_endpoint_detached"] is True,
            "partition_duration_target_met": report["stages"]["partition_target_met"] is True,
            "booking_failed_closed_during_partition": report["stages"]["booking_during_partition"]["success"] is False
                and (report["stages"]["booking_during_partition"]["error"]["http_status"] is None
                     or report["stages"]["booking_during_partition"]["error"]["http_status"] >= 500),
            "queue_join_failed_closed_during_partition": join_status is None or join_status >= 500,
            "queue_status_unavailable_during_partition": during_status_code is None or during_status_code >= 500,
            "no_booking_or_seat_write_during_partition": (
                report["stages"]["database_during_partition"]["idempotency_rows"] == 0
                and report["stages"]["database_during_partition"]["reservation_status"] == "MISSING"
                and report["stages"]["database_during_partition"]["seat_status"] == "AVAILABLE"
                and report["stages"]["database_during_partition"]["seat_links"] == 0),
            "preexisting_booking_survived": (
                report["stages"]["existing_booking_during_partition"]["reservation_status"] == "PENDING_PAYMENT"),
            "network_reconnected_and_redis_healthy": report["stages"]["network_connected_after_partition"]
                and report["stages"]["queue_redis_after"]["ping"] == "PONG",
            "preexisting_queue_permit_survived": recovered_status_code == 200
                and queue_status.get("state") == "admitted",
            "new_queue_entry_recovers": report["stages"]["new_entry_after_reconnect"]["body"].get("state") == "admitted",
            "same_key_retry_is_single_booking": first_retry["id"] == second_retry["id"]
                and report["stages"]["recovered_booking"]["database"]["idempotency_rows"] == 1
                and report["stages"]["recovered_booking"]["database"]["seat_links"] == 1,
            "final_map_matches_ledger": report["stages"]["recovered_booking"]["existing_database"]["reservation_status"]
                == "PENDING_PAYMENT"
                and report["stages"]["recovered_booking"]["existing_database"]["seat_status"] == "LOCKED"
                and report["stages"]["recovered_booking"]["database"]["reservation_status"] == "PENDING_PAYMENT"
                and report["stages"]["recovered_booking"]["database"]["seat_status"] == "LOCKED"
                and report["stages"]["recovered_booking"]["database"]["seat_links"] == 1
                and report["stages"]["recovered_booking"]["final_map"]
                == {seat_ids[0]: "LOCKED", seat_ids[1]: "LOCKED"},
            "projection_jobs_drained": report["stages"]["recovered_booking"]["projection_drain"]["pending"] == 0,
        }
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        if not all(report["verdict"].values()):
            raise RuntimeError(f"F08 Queue Redis partition assertions failed: {report['verdict']}")
        clean_fixture(fixture_path, "delete")
        report["fixture_cleanup"] = "deleted-after-verified-recovery"
        report["finished_at"] = result_now()
        write_json(output / "result.json", report)
        return 0
    except Exception as error:
        report["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
        report["fixture_cleanup"] = "retained-for-investigation"
        report["finished_at"] = result_now()
        write_json(output / "result.json", report)
        raise
    finally:
        try:
            ensure_connected(redis_container, network, aliases)
        except Exception as error:
            (output / "network-reconnect-error.txt").write_text(f"{type(error).__name__}: {error}\n")
        for path in (token_file, account_file, account_file.with_suffix(account_file.suffix + ".lock")):
            if path:
                Path(path).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", required=True, type=int)
    parser.add_argument("--redis-container", required=True)
    parser.add_argument("--partition-target-seconds", type=int, default=40)
    args = parser.parse_args()
    if args.partition_target_seconds < 1:
        parser.error("--partition-target-seconds must be positive")
    probe(args.output, args.repeat, args.redis_container, args.partition_target_seconds)


if __name__ == "__main__":
    main()
