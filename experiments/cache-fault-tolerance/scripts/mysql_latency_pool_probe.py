"""F08: inject egress latency on the dedicated MySQL veth and observe Hikari pressure."""

import argparse
import importlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import token_pool_from_env
from test_accounts import prepare_accounts
from cold_cache_probe import (COMPOSE, burst, container, delta, hold_queue_permit,
                              mysql_status, redis_status)

PROJECT = "imticket-seat-cache"
HIKARI_METRICS = {
    "hikaricp_connections_active", "hikaricp_connections_idle", "hikaricp_connections_max",
    "hikaricp_connections_min", "hikaricp_connections_pending", "hikaricp_connections_timeout_total",
}


def run(command, timeout=20, check=True):
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if check and result.returncode:
        raise subprocess.CalledProcessError(result.returncode, command, result.stdout, result.stderr)
    return result


def project_of(container_id):
    return run(["docker", "inspect", container_id, "--format",
                '{{index .Config.Labels "com.docker.compose.project"}}']).stdout.strip()


def mysql_endpoint_veth(mysql_id):
    if project_of(mysql_id) != PROJECT:
        raise RuntimeError("Refusing to inspect a MySQL container outside the dedicated Compose project")
    networks = json.loads(run(["docker", "inspect", mysql_id, "--format",
                               "{{json .NetworkSettings.Networks}}"]).stdout)
    if len(networks) != 1:
        raise RuntimeError(f"Expected one dedicated MySQL network, got {list(networks)}")
    network, details = next(iter(networks.items()))
    if not network.startswith(PROJECT + "_") or "mysql" not in details.get("Aliases", []):
        raise RuntimeError(f"Unexpected MySQL network endpoint: {network}, {details.get('Aliases')}")
    network_data = json.loads(run(["docker", "network", "inspect", network]).stdout)[0]
    network_id = network_data["Id"]
    bridge = network_data.get("Options", {}).get("com.docker.network.bridge.name") or f"br-{network_id[:12]}"

    iflink = int(run(["docker", "exec", mysql_id, "cat", "/sys/class/net/eth0/iflink"]).stdout.strip())
    links = run(["sudo", "-n", "ip", "-o", "link", "show"]).stdout.splitlines()
    matches = []
    for line in links:
        match = re.match(r"^(\d+):\s+([^:]+):\s+(.*)$", line)
        if match and int(match.group(1)) == iflink:
            name = match.group(2).split("@", 1)[0]
            matches.append((name, match.group(3)))
    if len(matches) != 1:
        raise RuntimeError(f"Could not uniquely map MySQL iflink {iflink} to a host interface")
    interface, attributes = matches[0]
    if not interface.startswith("veth") or f"master {bridge}" not in attributes:
        raise RuntimeError(f"Mapped interface does not belong to the dedicated MySQL bridge: {interface} {attributes}")
    return {"network": network, "network_id": network_id, "bridge": bridge,
            "container_iflink": iflink, "host_veth": interface, "host_link": attributes}


def tc_qdisc(interface):
    return run(["sudo", "-n", "tc", "qdisc", "show", "dev", interface]).stdout.strip()


def qdisc_delay_ms(value):
    match = re.search(r"\bdelay\s+(\d+(?:\.\d+)?)(us|ms|s)\b", value)
    if not match:
        return None
    amount, unit = float(match.group(1)), match.group(2)
    scale = {"us": 0.001, "ms": 1.0, "s": 1000.0}[unit]
    return amount * scale


def apply_delay(interface, delay_ms):
    before = tc_qdisc(interface)
    if "root" not in before or "noqueue" not in before or "netem" in before:
        raise RuntimeError(f"Refusing to replace unexpected pre-existing qdisc: {before}")
    run(["sudo", "-n", "tc", "qdisc", "add", "dev", interface,
         "root", "netem", "delay", f"{delay_ms}ms"])
    current = tc_qdisc(interface)
    observed_delay_ms = qdisc_delay_ms(current)
    if "netem" not in current or observed_delay_ms is None or abs(observed_delay_ms - delay_ms) > 0.001:
        raise RuntimeError(f"MySQL veth delay qdisc did not verify: {current}")
    return {"before": before, "during": current, "requested_delay_ms": delay_ms,
            "observed_delay_ms": observed_delay_ms}


def remove_delay(interface, expected_delay_ms):
    current = tc_qdisc(interface)
    observed_delay_ms = qdisc_delay_ms(current)
    if "netem" in current and observed_delay_ms is not None \
            and abs(observed_delay_ms - expected_delay_ms) <= 0.001:
        run(["sudo", "-n", "tc", "qdisc", "del", "dev", interface, "root"])
    elif "netem" in current:
        raise RuntimeError(f"Refusing to remove an unexpected qdisc during cleanup: {current}")
    restored = tc_qdisc(interface)
    return {"qdisc_after_cleanup": restored, "restored_to_noqueue": "noqueue" in restored and "netem" not in restored}


def hikari_snapshot(base):
    import urllib.request

    with urllib.request.urlopen(base.rstrip("/") + "/actuator/prometheus", timeout=5) as response:
        lines = response.read().decode("utf-8").splitlines()
    values = {}
    for line in lines:
        if not line or line.startswith("#"):
            continue
        metric, _, raw = line.partition(" ")
        name = metric.split("{", 1)[0]
        if name in HIKARI_METRICS:
            try:
                values[name] = float(raw)
            except ValueError:
                continue
    if not HIKARI_METRICS.issubset(values):
        raise RuntimeError(f"Hikari metrics are incomplete: {sorted(HIKARI_METRICS - values.keys())}")
    return values


def sample_hikari(base, stop, values, interval=0.15):
    while not stop.is_set():
        try:
            values.append({"at": result_now(), "metrics": hikari_snapshot(base)})
        except Exception as error:
            values.append({"at": result_now(), "error": f"{type(error).__name__}: {error}"})
        stop.wait(interval)


def monitor_burst(base, token, time_id, seat_count, concurrency):
    samples, stop = [], threading.Event()
    sampler = threading.Thread(target=sample_hikari, args=(base, stop, samples), daemon=True)
    sampler.start()
    try:
        outcome = burst(base, token, time_id, seat_count, concurrency)
    finally:
        stop.set()
        sampler.join(timeout=2)
    good = [sample["metrics"] for sample in samples if "metrics" in sample]
    maxima = {metric: max((row[metric] for row in good), default=None) for metric in HIKARI_METRICS}
    return {"burst": outcome, "hikari_samples": samples,
            "hikari_before": good[0] if good else None,
            "hikari_after": good[-1] if good else None,
            "hikari_max_during_burst": maxima,
            "pool_wait_observed": maxima["hikaricp_connections_pending"] not in (None, 0.0),
            "connection_timeout_delta": (good[-1]["hikaricp_connections_timeout_total"] -
                good[0]["hikaricp_connections_timeout_total"]) if len(good) > 1 else None}


def seat_map_cache_state(redis_id):
    if not redis_id:
        return None
    return redis_status(redis_id)


def flush_seat_cache(redis_id):
    if redis_id:
        run(["docker", "exec", redis_id, "redis-cli", "FLUSHDB"])
        run(["docker", "exec", redis_id, "redis-cli", "CONFIG", "RESETSTAT"])


def probe(output, repeat, concurrency, delay_ms):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite F08 MySQL latency/pool evidence: {output}")
    os.chmod(output, 0o700)
    base, mode = os.environ["BASE_URL"], os.environ["SEAT_CACHE_MODE"]
    app_id, mysql_id = container("app"), container("mysql")
    redis_id = container("seat-redis", required=mode != "OFF")
    endpoint = mysql_endpoint_veth(mysql_id)
    initial_qdisc = tc_qdisc(endpoint["host_veth"])
    if "noqueue" not in initial_qdisc or "netem" in initial_qdisc:
        raise RuntimeError(f"MySQL veth must start at default noqueue, got {initial_qdisc}")

    report = {"schema_version": 1, "protocol_version": 1,
              "fault": "F08_MySQL_egress_latency_and_Hikari_pool_pressure",
              "project": PROJECT, "mode": mode,
              "isolation": os.environ.get("SEAT_CACHE_ISOLATION"), "repeat": repeat,
              "concurrency": concurrency, "injected_egress_delay_ms": delay_ms,
              "app_container": app_id, "mysql_container": mysql_id,
              "mysql_network_endpoint": endpoint, "qdisc_before": initial_qdisc,
              "stages": {}}
    account_file = output / "f08-db-account.local.json"
    token_path = fixture_path = None
    leave = qdisc_active = False
    qdisc_cleanup = None
    interrupted = lambda signum, frame: (_ for _ in ()).throw(RuntimeError(f"Interrupted by signal {signum}"))
    signal.signal(signal.SIGINT, interrupted)
    signal.signal(signal.SIGTERM, interrupted)

    try:
        if mode in {"WRITE_BACK", "COALESCING"}:
            pending = int(execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'F08_POOL_EMPTY';",
                                      "F08_POOL_EMPTY", timeout=10).splitlines()[0])
            if pending:
                raise RuntimeError(f"Projection queue is not empty: {pending}")
        _, token_path = prepare_accounts(base, 1, 1, account_file)
        os.environ["TEST_TOKENS_FILE"] = str(token_path)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        os.environ["K6_QUEUE_ENABLED"] = "true"
        token = token_pool_from_env()[0]["accessToken"]
        fixture = importlib.import_module("prepare-fixture")
        fixture_path = fixture.prepare(
            "seat-cache-fault", ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json",
            30, output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = int(manifest["performance_time_id"])
        seat_count = int(manifest["conditions"]["seatCount"])
        leave = hold_queue_permit(base, time_id, token)
        report["identity"] = {"fixture_manifest": str(fixture_path),
                              "performance_time_id": time_id, "seat_count": seat_count}
        report["stages"]["mysql_process_ping_before"] = run(
            ["docker", "exec", mysql_id, "sh", "-ec",
             'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysqladmin -uroot --protocol=tcp -h127.0.0.1 ping'], 10).stdout.strip()
        report["stages"]["hikari_before"] = hikari_snapshot(base)
        if (report["stages"]["hikari_before"]["hikaricp_connections_max"] != 30
                or report["stages"]["hikari_before"]["hikaricp_connections_min"] != 5):
            raise RuntimeError(f"Unexpected Hikari pool sizing: {report['stages']['hikari_before']}")
        report["pool_configuration"] = {
            "maximum_pool_size": report["stages"]["hikari_before"]["hikaricp_connections_max"],
            "minimum_idle": report["stages"]["hikari_before"]["hikaricp_connections_min"],
            "connection_timeout_ms": int(os.environ.get("DB_CONNECTION_TIMEOUT_MS", "3000")),
        }
        report["stages"]["mysql_status_before"] = mysql_status()

        flush_seat_cache(redis_id)
        report["stages"]["baseline_cold"] = monitor_burst(base, token, time_id, seat_count, concurrency)
        report["stages"]["mysql_status_after_baseline"] = mysql_status()
        report["stages"]["seat_redis_after_baseline"] = seat_map_cache_state(redis_id)
        report["stages"]["mysql_baseline_delta"] = delta(
            report["stages"]["mysql_status_before"], report["stages"]["mysql_status_after_baseline"])

        report["stages"]["latency_qdisc_apply_started_at"] = result_now()
        qdisc_active = True
        applied = apply_delay(endpoint["host_veth"], delay_ms)
        report["stages"]["latency_qdisc"] = applied
        flush_seat_cache(redis_id)
        report["stages"]["delayed_started_at"] = result_now()
        report["stages"]["delayed_cold"] = monitor_burst(base, token, time_id, seat_count, concurrency)
        report["stages"]["delayed_finished_at"] = result_now()
        report["stages"]["mysql_status_after_delay"] = mysql_status()
        report["stages"]["mysql_delayed_delta"] = delta(
            report["stages"]["mysql_status_after_baseline"], report["stages"]["mysql_status_after_delay"])
        report["stages"]["seat_redis_after_delay"] = seat_map_cache_state(redis_id)

        report["stages"]["latency_qdisc_remove_requested_at"] = result_now()
        qdisc_cleanup = remove_delay(endpoint["host_veth"], delay_ms)
        qdisc_active = False
        report["stages"]["latency_qdisc_cleanup"] = qdisc_cleanup

        flush_seat_cache(redis_id)
        report["stages"]["recovered_cold"] = monitor_burst(base, token, time_id, seat_count, concurrency)
        report["stages"]["hikari_after_recovery"] = hikari_snapshot(base)
        report["stages"]["mysql_status_after_recovery"] = mysql_status()
        report["stages"]["database_seat_state"] = json.loads(execute_sql(
            f"SELECT JSON_OBJECT('total',COUNT(*),'available',SUM(seat_status='AVAILABLE'),"
            f"'locked',SUM(seat_status='LOCKED'),'reserved',SUM(seat_status='RESERVED')) "
            f"FROM seat WHERE performance_time_id={time_id}; SELECT 'F08_POOL_STATE';",
            "F08_POOL_STATE", timeout=10).splitlines()[0])
        if mode in {"WRITE_BACK", "COALESCING"}:
            report["stages"]["projection_queue_after"] = int(execute_sql(
                "SELECT COUNT(*) FROM seat_projection_job; SELECT 'F08_POOL_JOBS';",
                "F08_POOL_JOBS", timeout=10).splitlines()[0])
        report["stages"]["mysql_process_ping_after"] = run(
            ["docker", "exec", mysql_id, "sh", "-ec",
             'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysqladmin -uroot --protocol=tcp -h127.0.0.1 ping'], 10).stdout.strip()
        report["verdict"] = {
            "qdisc_removed_and_default_restored": qdisc_cleanup["restored_to_noqueue"],
            "mysql_process_survived": "alive" in report["stages"]["mysql_process_ping_after"].lower(),
            "baseline_burst_completed": report["stages"]["baseline_cold"]["burst"]["request_count"] == concurrency,
            "delayed_burst_fully_recorded": report["stages"]["delayed_cold"]["burst"]["request_count"] == concurrency,
            "recovery_burst_all_reads_valid": report["stages"]["recovered_cold"]["burst"]["success_count"] == concurrency,
            "database_seats_unchanged": report["stages"]["database_seat_state"] == {
                "total": seat_count, "available": seat_count, "locked": 0, "reserved": 0},
            "projection_queue_empty": report["stages"].get("projection_queue_after", 0) == 0,
        }
        report["pool_observation"] = {
            "baseline_pending_peak": report["stages"]["baseline_cold"]["hikari_max_during_burst"]["hikaricp_connections_pending"],
            "delayed_pending_peak": report["stages"]["delayed_cold"]["hikari_max_during_burst"]["hikaricp_connections_pending"],
            "baseline_timeout_delta": report["stages"]["baseline_cold"]["connection_timeout_delta"],
            "delayed_timeout_delta": report["stages"]["delayed_cold"]["connection_timeout_delta"],
            "pool_exhaustion_observed": report["stages"]["delayed_cold"]["pool_wait_observed"]
                or (report["stages"]["delayed_cold"]["connection_timeout_delta"] or 0) > 0,
        }
        report["finished_at"] = result_now()
        report["fixture_cleanup"] = "retained-for-investigation"
        write_json(output / "result.json", report)
        if not all(report["verdict"].values()):
            raise RuntimeError(f"F08 DB latency/pool safety gates failed: {report['verdict']}")
        clean_fixture(fixture_path, "delete")
        report["fixture_cleanup"] = "deleted-after-reconciliation"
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
        if qdisc_active:
            try:
                qdisc_cleanup = remove_delay(endpoint["host_veth"], delay_ms)
                report["stages"]["latency_qdisc_cleanup"] = qdisc_cleanup
                write_json(output / "result.json", report)
            except Exception as error:
                (output / "tc-cleanup-error.txt").write_text(f"{type(error).__name__}: {error}\n")
        if leave:
            try:
                leave()
            except Exception as error:
                report["queue_leave_error"] = f"{type(error).__name__}: {error}"
                write_json(output / "result.json", report)
        for path in (token_path, account_file, account_file.with_suffix(account_file.suffix + ".lock")):
            if path:
                Path(path).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", type=int, required=True)
    parser.add_argument("--concurrency", type=int, default=64)
    parser.add_argument("--delay-ms", type=int, default=100)
    args = parser.parse_args()
    if not 2 <= args.concurrency <= 200:
        parser.error("--concurrency must be in the range 2..200")
    if not 1 <= args.delay_ms <= 2000:
        parser.error("--delay-ms must be in the range 1..2000")
    probe(args.output, args.repeat, args.concurrency, args.delay_ms)


if __name__ == "__main__":
    main()
