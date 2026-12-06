#!/usr/bin/env python3
"""Pair the existing booking workload with a paced publisher on the P2 OCI stack."""
import collections
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
K6 = ROOT / "k6"
OUT = ROOT / "output"
DB = "imticket-notify-p2-mysql-1"
MQ = "imticket-notify-p2-rabbitmq-1"
APP = "imticket-notify-p2-app-1"
PROM = "http://127.0.0.1:39090"
BASE = "http://127.0.0.1:38080"
DURATION = 40


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def load(path):
    return json.loads(path.read_text())


def milliseconds():
    return time.time_ns() // 1_000_000


def mysql(sql):
    return subprocess.run(
        ["docker", "exec", "-i", DB, "sh", "-c",
         'export MYSQL_PWD="$MYSQL_PASSWORD"; exec mysql -N -B -u "$MYSQL_USER" "$MYSQL_DATABASE"'],
        input=sql, text=True, stdout=subprocess.PIPE, check=True, timeout=20,
    ).stdout.splitlines()


def queue():
    output = subprocess.check_output(
        ["docker", "exec", MQ, "rabbitmqctl", "-q", "list_queues", "name",
         "messages_ready", "messages_unacknowledged", "--no-table-headers"],
        text=True, timeout=15,
    )
    queues = {name: [int(ready), int(unacked)] for line in output.splitlines()
              if len(parts := line.split()) == 3 and parts[1].isdigit() and parts[2].isdigit()
              for name, ready, unacked in [parts]}
    names = ["notification.email", "notification.email.dlq"]
    if os.environ.get("P2_INJECTOR_ROUTING_KEY") == "notification.bulk":
        names.extend(("notification.email.bulk", "notification.email.bulk.dlq"))
    return {name: queues[name] for name in names}


def empty():
    return all(depth == [0, 0] for depth in queue().values())


def wait_empty(timeout):
    deadline = time.monotonic() + timeout
    while not empty():
        if time.monotonic() >= deadline:
            raise RuntimeError("Queue or DLQ did not return to zero")
        time.sleep(1)


def status():
    values = mysql("""SHOW GLOBAL STATUS WHERE Variable_name IN
('Innodb_row_lock_waits','Innodb_row_lock_time','Innodb_row_lock_current_waits',
'Innodb_buffer_pool_reads','Innodb_data_writes','Queries','Threads_running');""")
    return dict((key, int(value)) for key, value in (line.split("\t") for line in values))


def sampler(path):
    containers = [DB, MQ, APP]
    if os.environ.get("P2_SPLIT_JVM") == "1":
        containers.extend(f"imticket-notify-p2-{name}-1" for name in ("worker-confirm", "worker-bulk"))
    with path.open("w") as output:
        while True:
            timestamp = milliseconds()
            stats = subprocess.check_output(
                ["docker", "stats", "--no-stream", "--format", "{{json .}}", *containers],
                text=True, timeout=15,
            )
            output.write(json.dumps({"atMs": timestamp, "mysql": status(),
                                     "containers": [json.loads(line) for line in stats.splitlines()]}) + "\n")
            output.flush()
            time.sleep(1)


def k6_wrapper(args):
    command = [str(ROOT / "bin/k6"), *args]
    if "run" not in args or os.environ.get("RUN_PHASE") != "baseline":
        os.execv(command[0], command)
    out = Path(os.environ["RUN_DIR"])
    rate = int(os.environ["P2_RATE"])
    prefix = f"p2-{uuid.uuid4().hex[:12]}-"
    wait_empty(20)
    first_id = int(mysql("SELECT COALESCE(MAX(id),0) FROM notification_delivery;")[0])
    state = {"rate": rate, "prefix": prefix, "previousDeliveryId": first_id,
             "mysqlBefore": status(), "startQueue": queue()}
    injector = None
    ready = out / "injector.release"
    with (out / "injector.json").open("w") as output:
        if rate:
            reservation, member = mysql("SELECT id, member_id FROM reservation "
                                        "WHERE reservation_status='CONFIRMED' ORDER BY id LIMIT 1;")[0].split("\t")
            injector = subprocess.Popen(
                ["java", "-cp", "lib/*:.", "PublishEmails", str(rate), os.environ["P2_SECONDS"],
                 prefix, reservation, member, str(ready),
                 os.environ.get("P2_INJECTOR_ROUTING_KEY", "reservation.confirmed")], stdout=output,
            )
        observer = subprocess.Popen([sys.executable, str(ROOT / "run.py"), "sample", str(out / "resources.jsonl")])
        try:
            if injector:
                deadline = time.monotonic() + 10
                while not Path(str(ready) + ".ready").exists():
                    if injector.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("AMQP injector failed to initialize")
                    time.sleep(0.02)
            state["k6ProcessStartMs"] = milliseconds()
            save(out / "p2-timeline.json", state)
            workload = subprocess.Popen(command)
            if injector:
                ready.touch()
            result = workload.wait()
            state["k6ProcessEndMs"] = milliseconds()
            if injector and injector.wait(timeout=20):
                result = result or 1
            state["mysqlAfter"] = status()
            state["postWorkloadQueue"] = queue()
            state["postWorkloadQueueObservedMs"] = milliseconds()
            save(out / "p2-timeline.json", state)
            return result
        finally:
            observer.terminate()
            observer.wait(timeout=10)
            if injector and injector.poll() is None:
                injector.terminate()
                injector.wait(timeout=10)


PROM_QUERIES = {
    "app_cpu": "process_cpu_usage",
    "system_cpu": "system_cpu_usage",
    "jvm_gc": "jvm_gc_pause_seconds_count",
    "tomcat_busy": "tomcat_threads_busy_threads",
    "hikari_active": "hikaricp_connections_active",
    "hikari_pending": "hikaricp_connections_pending",
    "hikari_timeout": "hikaricp_connections_timeout_total",
    "executor_queue": "notification_publisher_executor_queued",
    "executor_rejected": "notification_publisher_executor_rejected_total",
    "broker_ack": "rabbitmq_global_messages_acknowledged_total",
    "scrape_up": "up",
    "email_outcomes": "notification_email_delivery_total",
    "gateway_time_sum": "notification_email_gateway_http_duration_seconds_sum",
    "gateway_time_count": "notification_email_gateway_http_duration_seconds_count",
    "queue_ready": 'rabbitmq_detailed_queue_messages_ready{queue=~"notification[.]email.*"}',
    "queue_unacked": 'rabbitmq_detailed_queue_messages_unacked{queue=~"notification[.]email.*"}',
}


def collect(out, start_ms, end_ms):
    for label, expr in PROM_QUERIES.items():
        params = urllib.parse.urlencode(dict(query=expr, start=start_ms / 1000, end=end_ms / 1000, step=2))
        with urllib.request.urlopen(f"{PROM}/api/v1/query_range?{params}", timeout=15) as response:
            save(out / f"{label}.json", json.load(response))


def audit(out):
    t = load(out / "p2-timeline.json")
    meta = load(out / "run-metadata.json")
    time_id = int(meta["performance_time_id"])
    state = queue()
    deadline = time.monotonic() + int(os.environ.get("P2_DRAIN_TIMEOUT_SECS", "420"))
    while any(depth != [0, 0] for name, depth in state.items() if not name.endswith(".dlq")) and time.monotonic() < deadline:
        time.sleep(2)
        state = queue()
    drained_ms = milliseconds()
    if all(depth == [0, 0] for depth in t.get("postWorkloadQueue", {}).values()) and t.get("postWorkloadQueue"):
        drained_ms = t["postWorkloadQueueObservedMs"]
    injector = load(out / "injector.json") if t["rate"] else None
    for_source = mysql(f"""SELECT DISTINCT r.id, r.reservation_status, COALESCE(p.status,'NONE')
FROM reservation r JOIN reserved_seat rs ON rs.reservation_id=r.id
JOIN seat s ON s.id=rs.seat_id LEFT JOIN payment_order p ON p.reservation_id=r.id
WHERE s.performance_time_id={time_id} ORDER BY r.id;
SELECT 'SEATS';
SELECT s.id,s.seat_status,COUNT(DISTINCT CASE WHEN r.reservation_status='CONFIRMED' THEN r.id END)
FROM seat s LEFT JOIN reserved_seat rs ON rs.seat_id=s.id
LEFT JOIN reservation r ON r.id=rs.reservation_id
WHERE s.performance_time_id={time_id} GROUP BY s.id,s.seat_status ORDER BY s.id;""")
    separator = for_source.index("SEATS")
    reservations = [row.split("\t") for row in for_source[:separator]]
    seats = [row.split("\t") for row in for_source[separator + 1:]]
    confirmed = {int(res_id) for res_id, res, payment in reservations if res == "CONFIRMED" and payment == "APPLIED"}
    mismatched = [row for row in reservations if row[1:] != ["CONFIRMED", "APPLIED"]]
    bad_seats = [row for row in seats if (row[1], row[2]) not in {("RESERVED", "1"), ("AVAILABLE", "0")}]
    deliveries = dict(row.split("\t") for row in mysql(
        f"SELECT event_id,status FROM notification_delivery WHERE id>{int(t['previousDeliveryId'])};"))
    booked = collections.Counter()
    booking_times = {}
    synthetic = set()
    gateway_ids = set()
    duplicate = 0
    with (out / "p2-gateway.jsonl").open("w") as artifact:
        for line in (OUT / "gateway.jsonl").open():
            item = json.loads(line)
            event_id = item["eventId"]
            if event_id not in deliveries and not event_id.startswith(t["prefix"]):
                continue
            artifact.write(line)
            duplicate += item["duplicate"] or event_id in gateway_ids
            gateway_ids.add(event_id)
            if event_id.startswith(t["prefix"]):
                synthetic.add(event_id)
            elif item["reservationId"] is not None:
                booked[item["reservationId"]] += 1
                booking_times[event_id] = item["atUnixMs"]
    expected = {f"{t['prefix']}{i}" for i in range(injector["sent"])} if injector else set()
    metrics = load(out / "k6-summary.json")["metrics"]
    def metric(name, value="count"):
        return metrics.get(name, {}).get("values", {}).get(value, 0)

    applied = int(metric("payment_applied"))
    completed = int(metric("booking_completed"))
    k6_seats = int(metric("seats_confirmed"))
    reserved_seats = sum(row[1] == "RESERVED" for row in seats)
    workload_start = metric("scenario_start_epoch_ms", "value")
    workload_end = metric("workload_end_epoch_ms", "value")
    overlap = None
    rate_ok = True
    if injector:
        publish_ms = injector["endedMs"] - injector["startedMs"]
        targeted_ms = injector["targetSeconds"] * 1000
        overlap = max(0, min(workload_start + targeted_ms, injector["endedMs"])
                      - max(workload_start, injector["startedMs"])) / targeted_ms
        rate_ok = (injector["confirmed"] and injector["returned"] == 0
                   and injector["sent"] == t["rate"] * injector["targetSeconds"]
                   and abs(publish_ms - targeted_ms) <= targeted_ms * 0.02
                   and overlap >= 0.95)
    result = {"bookingConfirmedApplied": len(confirmed), "gatewayBookingEvents": sum(booked.values()),
              "reservedSeats": reserved_seats, "k6SeatsConfirmed": k6_seats,
              "reservationMismatch": mismatched, "seatMismatch": bad_seats,
              "bookingMissing": sorted(confirmed - set(booked)), "bookingExtra": sorted(set(booked) - confirmed),
              "bookingDuplicate": sorted(key for key, count in booked.items() if count > 1),
              "syntheticSent": len(expected), "syntheticAccepted": len(synthetic),
              "syntheticMissingCount": len(expected - synthetic), "syntheticExtraCount": len(synthetic - expected),
              "deliveryStatuses": dict(collections.Counter(deliveries.values())),
              "gatewayDuplicate": duplicate, "gatewayOnlyCount": len(gateway_ids - deliveries.keys()),
              "dbOnlyCount": len(deliveries.keys() - gateway_ids), "endQueue": state,
              "queueEmptyObservedAtMs": drained_ms, "k6PaymentApplied": applied,
              "k6BookingCompleted": completed, "k6ScenarioStartMs": workload_start,
              "k6WorkloadEndMs": workload_end, "injectorOverlapFraction": overlap,
              "targetRateAndOverlapPassed": rate_ok}
    result["integrityPassed"] = (
        applied == completed == len(confirmed) == sum(booked.values()) and applied > 0
        and reserved_seats == k6_seats
        and not any((mismatched, bad_seats, result["bookingMissing"], result["bookingExtra"],
                     result["bookingDuplicate"], expected - synthetic, synthetic - expected,
                     result["gatewayOnlyCount"], result["dbOnlyCount"], duplicate))
        and all(value == "ACCEPTED" for value in deliveries.values())
        and all(depth == [0, 0] for depth in state.values())
    )
    if os.environ.get("P2_MEASURE_CONFIRM_LATENCY") == "1":
        logs = subprocess.check_output(["docker", "logs", APP], stderr=subprocess.STDOUT, text=True, timeout=20)
        starts = dict(re.findall(r"Notification publish requested: eventId=([a-f0-9-]+) occurredAtMs=(\d+)", logs))
        rows = [{"eventId": event_id, "occurredAtMs": int(starts[event_id]),
                 "acceptedAtMs": accepted, "latencyMs": accepted - int(starts[event_id])}
                for event_id, accepted in sorted(booking_times.items()) if event_id in starts]
        save(out / "p2-confirmation-latency.json", rows)
        result["confirmationLatencyMeasured"] = len(rows)
        result["integrityPassed"] &= len(rows) == len(confirmed) and all(row["latencyMs"] >= 0 for row in rows)
    save(out / "p2-audit.json", result)
    save(out / "p2-db-state.json", {"reservations": reservations, "seats": seats, "deliveries": deliveries})
    collector = out / "p2-prometheus"
    collector.mkdir()
    time.sleep(3)
    collect(collector, t["k6ProcessStartMs"] - 4000, drained_ms + 2000)
    return result


def series(matrix, smoke, duration=None):
    if not (ROOT / "compose.yml").exists() or not ROOT.name.startswith("imticket-notify-p2."):
        raise RuntimeError("Run only in the dedicated P2 directory")
    sys.path.insert(0, str(K6 / "scripts"))
    from fixture_cleanup import clean_fixture
    path = ROOT / "config.json"
    fixture = K6 / "config/baseline.single-attempt.example.json"
    config = load(fixture)
    duration = duration or (6 if smoke else DURATION)
    config["auth"]["tokenPoolSize"] = 64
    config["validation"]["minimumApiSamples"] = 3 if smoke else 50
    for execution, rate, seconds in ((config["measurement"], 8, duration),
                                     (config["warmup"]["execution"], 3, 8)):
        execution.update(startRate=rate, stages=[{"duration": f"{seconds}s", "target": rate}],
                         preAllocatedVUs=24, maxVUs=24, gracefulStop="8s")
    config["prometheus"].update(scrapeIntervalSeconds=2, stepSeconds=2, rateWindow="8s",
                                contextBeforeSeconds=4, contextAfterSeconds=2, settleTimeoutSeconds=8)
    save(path, config)
    (K6 / "fixtures").mkdir(exist_ok=True, mode=0o700)
    (K6 / "results").mkdir(exist_ok=True, mode=0o700)
    shims = ROOT / "shims"
    shims.mkdir(exist_ok=True)
    if not (shims / "k6").exists():
        (shims / "k6").symlink_to(Path(__file__).resolve())
    environment = dict(os.environ, BASE_URL=BASE, PROMETHEUS_URL=PROM, K6_DB_CONTAINER=DB,
                       PATH=str(shims) + ":" + os.environ["PATH"], P2_SECONDS=str(duration))
    os.environ.update(BASE_URL=BASE, K6_DB_CONTAINER=DB)
    for label, rate in matrix:
        out = OUT / label
        if out.exists():
            out = OUT / f"{label}-retry-{uuid.uuid4().hex[:8]}"
        out.mkdir()
        attempt = dict(environment, P2_RATE=str(rate), K6_RUN_ATTEMPT_DIR=str(out))
        before = set((K6 / "results").iterdir())
        before_fixtures = set((K6 / "fixtures").glob("*/fixture-manifest.json"))
        with (out / "runner.log").open("w") as log:
            print(f"{label}: target {rate}/s started", flush=True)
            process = subprocess.run(
                [sys.executable, str(K6 / "scripts/run-experiment.py"), "baseline", "--config", str(path),
                 "--workload-model", "single-attempt", "--keep-data"], env=attempt,
                stdout=log, stderr=subprocess.STDOUT, timeout=360,
            )
        runs = sorted(set((K6 / "results").iterdir()) - before)
        fixtures = sorted(set((K6 / "fixtures").glob("*/fixture-manifest.json")) - before_fixtures)
        measured = next((run for run in runs if (run / "p2-timeline.json").exists()), None)
        result = audit(measured) if measured and (measured / "p2-timeline.json").exists() else None
        save(out / "attempt.json", {"runExitCode": process.returncode, "rate": rate,
                                    "consumerConcurrency": int(os.environ.get("P2_CONSUMER_CONCURRENCY", "3")),
                                    "runs": [str(run.relative_to(ROOT)) for run in runs],
                                    "measurement": str(measured.relative_to(ROOT)) if measured else None})
        if result:
            print(f"{label}: booking {result['bookingConfirmedApplied']}, synthetic "
                  f"{result['syntheticAccepted']}/{result['syntheticSent']}, queues {result['endQueue']}", flush=True)
        if not result or not all(depth == [0, 0] for depth in result["endQueue"].values()):
            raise RuntimeError(f"{label}: missing audit or queue recovery, inspect artifacts")
        for manifest in reversed(fixtures):
            clean_fixture(manifest, "delete")
        save(out / "cleanup.json", {manifest.parent.name: load(manifest)["status"] for manifest in fixtures})
        if process.returncode or not result["integrityPassed"] or not result["targetRateAndOverlapPassed"]:
            raise RuntimeError(f"{label}: workload, reconciliation or injection gate failed")


if __name__ == "__main__":
    if Path(sys.argv[0]).name == "k6":
        sys.exit(k6_wrapper(sys.argv[1:]))
    if sys.argv[1:] and sys.argv[1] == "sample":
        sampler(Path(sys.argv[2]))
    elif sys.argv[1:] == ["smoke"]:
        series([("smoke-B", 300)], smoke=True)
    elif len(sys.argv) == 3 and sys.argv[1] == "pilot" and sys.argv[2] in {"shared", "jvm", "queues"}:
        series([(f"pilot-{sys.argv[2]}", 300)], smoke=False, duration=16)
    elif sys.argv[1:2] == ["matrix"]:
        full = [(f"{condition}{repeat}", {"A": 0, "B": 300, "C": 1000}[condition])
                for repeat, order in enumerate(("ABC", "BCA", "CAB"), start=1)
                for condition in order]
        selected = sys.argv[2:] or [label for label, _ in full]
        rates = dict(full + [(f"D{repeat}", 1000) for repeat in range(1, 4)])
        if len(set(selected)) != len(selected) or not set(selected) <= rates.keys():
            raise SystemExit("Run labels must be distinct: A1 through D3")
        series([(label, rates[label]) for label in selected], smoke=False)
    else:
        raise SystemExit("Use smoke, matrix, or pilot {shared,jvm,queues}")
