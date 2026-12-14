#!/usr/bin/env python3
"""Exercise the isolated final OCI stack from the local load generator."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from threading import Event, Thread
import time
from urllib.request import urlopen
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[5]
K6 = ROOT / "k6"
sys.path.insert(0, str(K6 / "scripts"))
from preparation import api_data, PreparationError
from pilot_config import token_window
from test_accounts import prepare_accounts
import preflight as peak_preflight

BASE = "http://127.0.0.1:38080"
DIRECT_PEAK = os.environ.get("P6_PEAK_BASE_URL")
PEAK = DIRECT_PEAK or "http://127.0.0.1:38081"
BROKER_METRICS = "http://127.0.0.1:35692"
BULK_ROUTING_KEY = os.environ.get("P6_BULK_ROUTING_KEY", "notification.bulk")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "imticket"]
DB = "imticket-p6-mysql"
APP = "imticket-p6-app"
SLO = json.loads((K6 / "config/slo.json").read_text())


def load(path):
    return json.loads(path.read_text())


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def now_ms():
    return time.time_ns() // 1_000_000


def wait_for(observe, predicate, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = observe()
        if predicate(value):
            return value
        time.sleep(0.25)
    raise RuntimeError(f"Timed out after {seconds} seconds")


def mysql(sql):
    command = "docker exec -i " + DB + """ sh -c 'export MYSQL_PWD="$MYSQL_PASSWORD"; exec mysql -N -B -u "$MYSQL_USER" "$MYSQL_DATABASE"'"""
    return subprocess.check_output([*SSH, command], input="SET time_zone='+00:00';\n" + sql,
                                   text=True, timeout=30).splitlines()


def broker_snapshot():
    families = "family=queue_coarse_metrics&family=queue_metrics"
    with urlopen(BROKER_METRICS + "/metrics/detailed?" + families, timeout=3) as response:
        scrape = response.read().decode()
    metrics = {
        "messages_ready": ("ready", int),
        "messages_unacked": ("unacked", int),
        "consumers": ("consumers", int),
        "consumer_capacity": ("consumerCapacity", float),
    }
    row = {key: {} for key, _ in metrics.values()}
    pattern = r'^rabbitmq_detailed_queue_(\w+)\{[^}]*queue="([^"]+)"[^}]*\} ([0-9.eE+-]+)$'
    for metric, name, value in re.findall(pattern, scrape, re.MULTILINE):
        if metric in metrics:
            key, convert = metrics[metric]
            row[key][name] = convert(float(value))
    return row


class BrokerSamples:
    def __init__(self, path, time_id=None):
        self.path = path
        self.time_id = time_id
        self.done = Event()
        self.thread = Thread(target=self.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.done.set()
        self.thread.join(timeout=8)

    def run(self):
        with self.path.open("w") as output:
            while not self.done.is_set():
                row = {"atMs": now_ms()}
                try:
                    row.update(broker_snapshot())
                    if self.time_id is not None:
                        row["permits"] = queue_snapshot(self.time_id)
                except (OSError, subprocess.SubprocessError) as error:
                    row["unavailable"] = type(error).__name__
                output.write(json.dumps(row) + "\n")
                output.flush()
                self.done.wait(1.0)


def queue_snapshot(time_id):
    key = f"imticket:queue:{{{time_id}}}"
    command = "docker exec -i imticket-p6-redis redis-cli --raw"
    result = subprocess.check_output([*SSH, command],
                                     input="\n".join(f"ZCARD {key}:{name}" for name in ("waiting", "active", "admitted")) + "\n",
                                     text=True, timeout=4)
    waiting, active, admitted_recently = [int(line) for line in result.splitlines()]
    return {"waiting": waiting, "active": active, "admittedRecently": admitted_recently}


def fixture(path, profile, token_path):
    spec = importlib.util.spec_from_file_location("fixture_builder", K6 / "scripts/prepare-fixture.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    os.environ["BASE_URL"] = BASE
    os.environ["TEST_TOKENS_FILE"] = str(token_path)
    os.environ.pop("TEST_ACCESS_TOKEN", None)
    manifest = builder.prepare(profile, K6 / "config/fixture-template.json", 40, path)
    return load(manifest), load(manifest.parent / "initial-seats.json")


def mint_contacts(tokens):
    ids = ",".join(str(int(item["memberId"])) for item in load(tokens))
    mysql(f"""INSERT INTO member_contact
(member_id,email,phonee164,email_verified_at,phone_verified_at,email_consent,sms_consent,email_revision,sms_revision)
SELECT id, CONCAT('p6-',id,'@example.test'), '+12025550123', UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,1,1,1
FROM members WHERE id IN ({ids}) ON DUPLICATE KEY UPDATE member_id=member_contact.member_id;""")


def pilot_config(peak, smoke):
    if peak and os.environ.get("P6_PEAK_CONFIG"):
        config = load(Path(os.environ["P6_PEAK_CONFIG"]))
    else:
        config = load(K6 / "config" / ("admission-queue.example.json" if peak else "baseline.single-attempt.example.json"))
    if peak:
        config["auth"]["tokenPoolSize"] = 3000
        return config
    config["auth"]["tokenPoolSize"] = 64
    for execution, rate, duration in ((config["warmup"]["execution"], 3, 8),
                                      (config["measurement"], 8, 8 if smoke else 40)):
        execution.update(startRate=rate, stages=[{"duration": f"{duration}s", "target": rate}],
                         preAllocatedVUs=24, maxVUs=24, gracefulStop="8s")
    return config


def k6_start(out, config, phase, time_id, tokens, peak, ports=()):
    out.mkdir(exist_ok=True)
    env = dict(os.environ, BASE_URL=PEAK if peak else BASE, RUN_PHASE=phase, RUN_KIND="baseline",
               RUN_DIR=str(out), RUN_ID="p6-" + secrets.token_hex(6), PILOT_CONFIG_FILE=str(config),
               TEST_TOKENS_FILE=str(tokens), PERFORMANCE_TIME_ID=str(time_id),
               K6_NO_USAGE_REPORT="true", K6_NEW_MACHINE_READABLE_SUMMARY="false")
    env.pop("TEST_ACCESS_TOKEN", None)
    if ports:
        env["P6_PEAK_LOOPBACK_PORTS"] = ",".join(map(str, ports))
    else:
        env.pop("P6_PEAK_LOOPBACK_PORTS", None)
    with (out / "k6.log").open("w") as log:
        return subprocess.Popen(["k6", "run", "--quiet", "--out", f"json={out / 'k6-points.json'}",
                                 str(K6 / "pilot.js")], stdout=log, stderr=subprocess.STDOUT, env=env)


@contextmanager
def peak_tunnels(out, peak):
    if not peak or DIRECT_PEAK:
        yield ()
        return
    ports = tuple(range(38100, 38112))
    tunnels = []
    with (out / "ssh-peak.log").open("w") as log:
        try:
            for port in ports:
                command = [*SSH[:-1], "-o", "ControlMaster=no", "-o", "ControlPath=none",
                           "-o", "ExitOnForwardFailure=yes", "-N", "-L", f"{port}:127.0.0.1:38081", SSH[-1]]
                tunnel = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
                tunnels.append(tunnel)
                def ready():
                    if tunnel.poll() is not None:
                        raise RuntimeError(f"Peak forwarder on port {port} exited")
                    try:
                        with urlopen(f"http://127.0.0.1:{port}/actuator/health", timeout=2) as health:
                            return health.status == 200
                    except OSError:
                        return False
                wait_for(ready, bool, 15)
            yield ports
        finally:
            for tunnel in tunnels:
                if tunnel.poll() is None:
                    tunnel.terminate()
            for tunnel in tunnels:
                tunnel.wait(timeout=8)


def start_bulk(root, out, rate, duration):
    base = mysql("SELECT id,member_id FROM reservation WHERE reservation_status='CONFIRMED' ORDER BY id LIMIT 1;")
    booking, member = base[0].split("\t")
    prefix = "p2-" + secrets.token_hex(6) + "-"
    release = out / "injector.release"
    password = subprocess.check_output([*SSH, """docker exec imticket-p6-rabbitmq sh -c 'printf %s "$RABBITMQ_DEFAULT_PASS"'"""],
                                       text=True, timeout=10)
    if not re.fullmatch(r"[a-f0-9]{40}", password):
        raise ValueError("Missing isolated broker credentials.")
    lib = root / "lib"
    lib.mkdir(exist_ok=True)
    with ZipFile(next((ROOT / "build/libs").glob("*-SNAPSHOT.jar"))) as jar:
        for name in jar.namelist():
            if name.startswith(("BOOT-INF/lib/amqp-client-", "BOOT-INF/lib/slf4j-api-")):
                path = lib / Path(name).name
                if not path.exists():
                    path.write_bytes(jar.read(name))
    with (out / "injector.json").open("w") as log:
        process = subprocess.Popen(["java", "-cp", str(lib / "*"),
                                    str(HERE.parent / "p2/PublishEmails.java"), str(rate), str(duration),
                                    prefix, booking, member, str(release), BULK_ROUTING_KEY],
                                   stdout=log, stderr=subprocess.DEVNULL,
                                   env=dict(os.environ, P2_RABBIT_PASSWORD=password))
    wait_for(lambda: ((out / "injector.release.ready").exists(), process.poll()),
             lambda state: state[0] or state[1] is not None, 15)
    assert process.poll() is None
    return process, release, prefix


def create_fanout(out, tokens):
    manifest, seats = fixture(out / "fanout-fixture.env", "musical-low", tokens)
    time_id = int(manifest["performance_time_id"])
    token = load(tokens)[0]["accessToken"]
    reservation = api_data(BASE, "POST", "/api/reservations/pre-reserve",
                           {"performanceTimeId": time_id, "seatIds": [seats[0]["id"]]}, token,
                           extra_headers={"Idempotency-Key": "p6r-" + secrets.token_hex(8)})["id"]
    payment = api_data(BASE, "POST", "/api/payments/prepare", {"reservationId": reservation}, token,
                       extra_headers={"Idempotency-Key": "p6p-" + secrets.token_hex(8)})
    cohort = "p6-fanout-" + secrets.token_hex(6) + "-"
    for first in range(0, 10000, 1000):
        values = ",".join(f"('{cohort}{i}','fixture-disabled','MEMBER')" for i in range(first, first + 1000))
        mysql("INSERT INTO members(username,password_hash,role) VALUES " + values + ";")
    mysql(f"""INSERT INTO notification_subscription(member_id,performance_time_id,type,lead_minutes,
active,generation,activated_at) SELECT id,{time_id},'SEATS_RELEASED',0,1,1,UTC_TIMESTAMP(6)
FROM members WHERE username LIKE '{cohort}%';""")
    return reservation, payment, token


def release_fanout(info):
    reservation, payment, token = info
    mysql(f"UPDATE reservation SET expired_at=DATE_SUB(UTC_TIMESTAMP(6),INTERVAL 1 SECOND) WHERE id={reservation};")
    result = api_data(BASE, "POST", f"/api/payments/{payment['paymentOrderId']}/verify",
                      {"providerPaymentId": payment["providerPaymentId"]}, token)
    assert [result["reservationStatus"], result["paymentStatus"]] == ["EXPIRED", "REFUND_PENDING"]
    return now_ms()


def status_counts(time_id):
    return mysql(f"""SELECT COUNT(DISTINCT o.event_id),
COUNT(DISTINCT CASE WHEN d.channel='EMAIL' AND d.status IN ('ACCEPTED','FAILED','UNKNOWN') THEN o.event_id END),
COUNT(DISTINCT CASE WHEN d.channel='SMS' AND d.status IN ('ACCEPTED','FAILED','UNKNOWN') THEN o.event_id END)
FROM notification_outbox o JOIN reserved_seat rs ON rs.reservation_id=o.reservation_id JOIN seat s ON s.id=rs.seat_id
LEFT JOIN notification_delivery d ON d.event_id=o.event_id
WHERE s.performance_time_id={time_id} AND o.event_type='RESERVATION_CONFIRMED';""")[0].split("\t")


def drain(time_id, prefix, sent, seconds, fanout_info=None):
    deadline = time.monotonic() + seconds
    while True:
        wanted, email, sms = map(int, status_counts(time_id))
        bulk = int(mysql(f"SELECT COUNT(*) FROM notification_delivery WHERE event_id LIKE '{prefix}%' "
                         "AND channel='EMAIL' AND status IN ('ACCEPTED','FAILED','UNKNOWN');")[0]) if prefix else 0
        fanout_done = True
        if fanout_info:
            count = mysql(f"""SELECT COUNT(*) FROM notification_inbox WHERE event_id IN
(SELECT event_id FROM notification_outbox WHERE reservation_id={fanout_info[0]} AND event_type='SEATS_RELEASED');""")
            fanout_done = count == ["10000"]
        if wanted == email == sms and bulk >= sent and fanout_done:
            return {"finished": True, "atMs": now_ms()}
        if time.monotonic() >= deadline:
            return {"finished": False, "atMs": now_ms(), "confirmations": wanted, "terminalEmail": email,
                    "terminalSms": sms, "bulkTerminal": bulk, "bulkExpected": sent}
        time.sleep(2)


def aggregate(out, time_id, expected_seats, prefix, sent):
    summary = load(out / "k6-summary.json")["metrics"]
    val = lambda name, key="count": summary.get(name, {}).get("values", {}).get(key, 0)
    booking_start = int(val("scenario_start_epoch_ms", "value"))
    booking_end = int(val("workload_end_epoch_ms", "value"))
    rows = mysql(f"""SELECT DISTINCT o.event_id,o.reservation_id,o.status,
TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',o.occurred_at) DIV 1000,
d.channel,d.status, TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',d.updated_at) DIV 1000
FROM notification_outbox o JOIN reserved_seat rs ON rs.reservation_id=o.reservation_id
JOIN seat s ON s.id=rs.seat_id LEFT JOIN notification_delivery d ON d.event_id=o.event_id
WHERE s.performance_time_id={time_id} AND o.event_type='RESERVATION_CONFIRMED' ORDER BY o.event_id,d.channel;""")
    by_channel = defaultdict(dict)
    violations = []
    seen_events = set()
    for line in rows:
        event, reservation, publish_state, occurred, channel, state, accepted = line.split("\t")
        seen_events.add(event)
        if publish_state != "PUBLISHED" or state != "ACCEPTED" or event in by_channel[channel]:
            violations.append((event, channel, publish_state, state))
            continue
        timestamp = int(accepted)
        milliseconds = timestamp - int(occurred)
        if milliseconds < 0:
            violations.append((event, channel, "negative latency"))
        by_channel[channel][event] = {"eventId": event, "reservationId": int(reservation),
                                      "occurredAtMs": int(occurred), "acceptedAtMs": timestamp, "latencyMs": milliseconds}

    booked = mysql(f"""SELECT COUNT(DISTINCT r.id),
COUNT(DISTINCT CASE WHEN NOT EXISTS (SELECT 1 FROM payment_order p WHERE p.reservation_id = r.id AND p.status='APPLIED') THEN r.id END)
FROM reservation r JOIN reserved_seat rs ON rs.reservation_id=r.id JOIN seat s ON rs.seat_id=s.id
WHERE r.reservation_status='CONFIRMED' AND s.performance_time_id={time_id};""")[0].split("\t")
    applied, missing_payment = map(int, booked)
    bad_seats = mysql(f"""SELECT COUNT(*) FROM
(SELECT s.id,s.seat_status,COUNT(DISTINCT CASE WHEN r.reservation_status='CONFIRMED' THEN r.id END) as sold
FROM seat s LEFT JOIN reserved_seat rs ON rs.seat_id=s.id LEFT JOIN reservation r ON r.id=rs.reservation_id
WHERE s.performance_time_id={time_id} GROUP BY s.id,s.seat_status) inventory
WHERE sold>1 OR (seat_status='RESERVED' AND sold<>1) OR (seat_status<>'RESERVED' AND sold>0);""")[0]
    reserved, total = map(int, mysql(f"""SELECT SUM(seat_status='RESERVED'),COUNT(*) FROM seat
WHERE performance_time_id={time_id};""")[0].split("\t"))
    inbox_events = set(mysql(f"""SELECT DISTINCT n.event_id FROM notification_inbox n
JOIN notification_outbox o ON o.event_id=n.event_id AND o.member_id=n.member_id
JOIN reserved_seat rs ON rs.reservation_id=o.reservation_id JOIN seat s ON rs.seat_id=s.id
WHERE s.performance_time_id={time_id} AND n.type='RESERVATION_CONFIRMED';"""))

    bulk_rows = []
    if prefix:
        bulk_rows = mysql(f"""SELECT event_id,status,attempts,
TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',updated_at) DIV 1000,
JSON_UNQUOTE(JSON_EXTRACT(event_payload,'$.occurredAt'))
FROM notification_delivery WHERE event_id LIKE '{prefix}%' AND channel='EMAIL' ORDER BY id;""")
    bulk_time = {}
    from datetime import datetime
    for line in bulk_rows:
        event, state, attempts, finished, started = line.split("\t")
        if state != "ACCEPTED" or event in bulk_time:
            violations.append((event, "bulk", state))
            continue
        try:
            begin_ms = int(float(started) * 1000)
        except ValueError:
            begin_ms = int(datetime.fromisoformat(started.replace("Z", "+00:00")).timestamp() * 1000)
        bulk_time[event] = int(finished) - begin_ms
    if prefix and set(bulk_time) != {f"{prefix}{index}" for index in range(sent)}:
        violations.append(("bulk counts", len(bulk_time), sent))

    valid = (applied > 0 and len(seen_events) == applied == int(val("payment_applied"))
             == int(val("booking_completed"))
             and seen_events == by_channel["EMAIL"].keys() == by_channel["SMS"].keys() == inbox_events
             and total == expected_seats and reserved == int(val("seats_confirmed"))
             and missing_payment == 0 and bad_seats == "0" and not violations)
    audit = {"integrityPassed": valid, "bookingConfirmedApplied": applied,
             "gatewayBookingEvents": len(by_channel["EMAIL"]), "smsAccepted": len(by_channel["SMS"]),
             "inboxConfirmations": len(inbox_events), "reservedSeats": reserved, "capacity": total,
             "k6ConfirmedSeats": int(val("seats_confirmed")), "journeyStarts": int(val("journey_started")),
             "journeyFinished": int(val("journey_finished")), "violations": violations,
             "missingAppliedPayment": missing_payment, "seatViolations": int(bad_seats),
             "bulkAccepted": len(bulk_time), "bulkSent": sent, "k6SystemFailures": val("system_failures"),
             "queueAdmissions": int(val("queue_admissions")),
             "queueSystemFailures": int(val("queue_system_failures")),
             "bookingTps": applied / ((booking_end - booking_start) / 1000) if booking_end > booking_start else None,
             "bookingStartMs": booking_start, "bookingEndMs": booking_end}
    save(out / "p2-audit.json", audit)
    for channel in ("EMAIL", "SMS"):
        name = "p2-confirmation-latency.json" if channel == "EMAIL" else "sms-confirmation-latency.json"
        save(out / name, list(by_channel[channel].values()))
    save(out / "bulk-latency.json", bulk_time)
    return audit


def quantiles(values):
    values = sorted(values)
    return {label: round(values[math.ceil(len(values) * fraction) - 1], 3) if values else None
            for label, fraction in (("p50", .50), ("p95", .95), ("p99", .99))}


def timing(out, peak):
    times = defaultdict(list)
    with (out / "k6-points.json").open() as points:
        for row in map(json.loads, points):
            if row.get("type") != "Point":
                continue
            data = row["data"]
            if row["metric"] == "http_req_duration":
                tags = data.get("tags", {})
                if tags.get("api") and tags.get("status") != "0":
                    times[tags["api"]].append(data["value"])
            if peak and row["metric"] == "queue_wait_duration":
                times["queue-wait"].append(data["value"])
    return {api: dict(quantiles(values), count=len(values)) for api, values in times.items()}


def finish_report(out, peak, audit, drain_info, prerequisite):
    result = subprocess.run([sys.executable, str(K6 / "scripts/check-slo.py"),
                             "--profile", "peak" if peak else "normal", str(out)], capture_output=True,
                            text=True, check=False, timeout=60)
    booking_slo = json.loads(result.stdout) if result.stdout else {"error": result.stderr[-1000:]}
    save(out / "slo-original-checker.json", booking_slo)
    all_timings = timing(out, peak)
    summary = {"audit": audit, "durationsMs": all_timings, "drain": drain_info, "prerequisites": prerequisite,
               "bookingSlo": booking_slo.get("runs", [{}])[0]}
    for title, path, policy, expected in (
        ("email", "p2-confirmation-latency.json", "confirmation", audit["bookingConfirmedApplied"]),
        ("sms", "sms-confirmation-latency.json", "confirmation", audit["bookingConfirmedApplied"]),
        ("bulk", "bulk-latency.json", "bulk", audit["bulkSent"]),
    ):
        if title == "bulk" and not expected:
            continue
        data = load(out / path)
        values = list(data.values()) if isinstance(data, dict) else [item["latencyMs"] for item in data]
        goals = SLO["notification"][policy]
        counts = {name: sum(0 <= value <= duration * 1000 for value in values)
                  for name, duration in goals["acceptanceSeconds"].items()}
        status = (expected > 0 and len(values) / expected >= goals["finalAcceptanceMinimum"]
                  and all(counts[name] / expected >= int(name[1:]) / 100 for name in counts))
        summary[title] = {"status": "pass" if status else "fail", "quantilesMs": quantiles(values),
                          "withinTarget": counts, "accepted": len(values), "expected": expected,
                          "boundary": "delivery ACCEPTED commit, following test gateway return"}
    broker = [json.loads(line) for line in (out / "broker-samples.jsonl").open()]
    summary["brokerSampleCount"] = len(broker)
    summary["queuePeak"] = {key: {queue: max(row.get(key, {}).get(queue, 0) for row in broker)
                                 for queue in {queue for row in broker for queue in row.get(key, {})}}
                            for key in ("ready", "unacked")}
    if peak:
        samples = [row["permits"] for row in broker if "permits" in row]
        maximum = {key: max((row[key] for row in samples), default=0)
                   for key in ("active", "waiting", "admittedRecently")}
        wait = all_timings.get("queue-wait", {})
        limits = prerequisite["queueLimits"]
        issue = (max(0, maximum["active"] - limits["maxActive"])
                 + max(0, maximum["admittedRecently"] - limits["admissionsPerSecond"]))
        journey = all_timings.get("queue-join", {})
        poll = all_timings.get("queue-status", {})
        objectives = SLO["admission"]
        planned_starts = SLO["booking"]["peak"]["concurrentJourneyStarts"]
        summary["admission"] = {"queueSnapshotMax": maximum, "sampleCount": len(samples), "limits": limits,
                                "sampledInvariantExcess": issue, "bypassAccepted": prerequisite["bypassAccepted"],
                                "status": "pass" if samples and not issue and not prerequisite["bypassAccepted"]
                                and wait.get("p95", math.inf) <= objectives["admitOrSoldOutSeconds"]["p95"] * 1000
                                and journey.get("p95", math.inf) <= objectives["joinLatencyMs"]["p95"]
                                and poll.get("p95", math.inf) <= objectives["statusLatencyMs"]["p95"]
                                and poll.get("p99", math.inf) <= objectives["statusLatencyMs"]["p99"]
                                and not audit["queueSystemFailures"]
                                and audit["journeyStarts"] == audit["journeyFinished"] == audit["queueAdmissions"]
                                == planned_starts else "fail"}
    save(out / "decision.json", summary)
    print(json.dumps({"run": str(out.parent.name), "booking": summary["bookingSlo"].get("bookingStatus"),
                      "email": summary["email"]["status"], "sms": summary["sms"]["status"],
                      "bulk": summary.get("bulk", {}).get("status"),
                      "admission": summary.get("admission", {}).get("status"),
                      "integrity": audit["integrityPassed"], "journeys": audit["journeyStarts"],
                      "finished": audit["journeyFinished"]}), flush=True)


def stage_snapshot(out, name):
    prefixes = ("notification_outbox_", "notification_publisher_", "notification_consumer_",
                "hikaricp_connections_", "process_cpu_usage", "tomcat_threads_busy_threads")
    with urlopen(BASE + "/actuator/prometheus", timeout=15) as response:
        samples = response.read().decode().splitlines()
    selected = [line for line in samples if line.startswith(prefixes)]
    if not any(line.startswith("notification_outbox_claim_") for line in selected):
        raise RuntimeError("No notification stage metrics in the application scrape")
    (out / f"stages-{name}.prom").write_text("\n".join(selected) + "\n")


def run(root, name, stage_metrics=False):
    peak = name == "peak"
    smoke = name == "smoke"
    bulk_rate = {"bulk-300": 300, "bulk-1000": 1000}.get(name, 0)
    output = root / name
    if output.exists():
        partial_files = {path.name for path in output.iterdir()}
        if partial_files - {"pilot-config.json", "preflight.json"}:
            raise SystemExit(f"Scenario output already contains run data; use a new scratch directory: {output}")
    else:
        output.mkdir()
    config = pilot_config(peak, smoke)
    config_path = output / "pilot-config.json"
    save(config_path, config)
    if peak:
        manifest_path = Path(os.environ.get("P6_PREFLIGHT_MANIFEST", peak_preflight.DEFAULT_MANIFEST))
        report_path = output / "preflight.json"
        report = peak_preflight.run_preflight(manifest_path, config_path, report_path, SSH, DIRECT_PEAK)
        print(f"peak preflight: {report['status']} ({report_path})", flush=True)
        if report["status"] != "PASS":
            raise SystemExit(f"Peak workload blocked by preflight; see {report_path}")
    pool = root / ("peak-accounts.local.json" if peak else "accounts.local.json")
    preissued = root / "peak-preissued.local.json"
    tokens = None
    if peak and preissued.is_file():
        try:
            token_window(load(preissued), config, "baseline")
            tokens = preissued
        except ValueError:
            pass
    if tokens is None:
        _, tokens = prepare_accounts(BASE, 3000 if peak else 64, 4, pool)
    mint_contacts(tokens)
    fanout_info = create_fanout(output, tokens) if name == "fanout" else None
    precursor = {}
    if not peak:
        warm, _ = fixture(output / "warmup.env", "musical-low", tokens)
        prep = k6_start(output / "warmup", config_path, "warmup", warm["performance_time_id"], tokens, False)
        assert prep.wait(timeout=60) == 0
    manifest, _ = fixture(output / "fixture.env", "musical-high" if peak else "musical-low", tokens)
    time_id = int(manifest["performance_time_id"])
    if stage_metrics:
        precursor["performanceTimeId"] = time_id
    expected_seats = 1500 if peak else 1000
    if peak:
        precursor["queueLimits"] = {key: config["queue"][key] for key in ("maxActive", "admissionsPerSecond")}
        precursor["peakTransport"] = "direct" if DIRECT_PEAK else "sharded-ssh"
        token = load(tokens)[0]["accessToken"]
        try:
            api_data(PEAK, "GET", f"/api/seats/{time_id}", token=token,
                     extra_headers={"X-Queue-Performance-Time": str(time_id)}, timeout=5)
            precursor["bypassAccepted"] = True
        except PreparationError as error:
            precursor.update(bypassAccepted=False, unauthenticatedPermitStatus=error.http_status)
            assert error.http_status == 403

    measured = output / "baseline"
    with peak_tunnels(output, peak) as ports, BrokerSamples(output / "broker-samples.jsonl", time_id if peak else None):
        workload, injector, prefix, ready = None, None, None, None
        sent = 0
        try:
            if bulk_rate:
                measured.mkdir()
                injector, ready, prefix = start_bulk(root, measured, bulk_rate, 40)
            if stage_metrics:
                measured.mkdir(exist_ok=True)
                stage_snapshot(measured, "before")
            if ports:
                precursor["sshTunnelCount"] = len(ports)
            workload = k6_start(measured, config_path, "baseline", time_id, tokens, peak, ports)
            if ready:
                ready.touch()
            if fanout_info:
                time.sleep(5)
                precursor["fanoutPaymentVerifiedAtMs"] = release_fanout(fanout_info)
            precursor["k6ExitCode"] = workload.wait(timeout=940 if peak else 90)
            if stage_metrics:
                stage_snapshot(measured, "workload-end")
            if injector:
                assert injector.wait(timeout=70) == 0
                injection = load(measured / "injector.json")
                sent = injection["sent"]
                assert sent == bulk_rate * 40 and injection["confirmed"] and injection["returned"] == 0
                precursor["bulkRoutingKey"] = BULK_ROUTING_KEY
            drain_info = drain(time_id, prefix, sent, 650 if bulk_rate else 90, fanout_info)
            if stage_metrics:
                stage_snapshot(measured, "drained")
        finally:
            for process in (workload, injector):
                if process and process.poll() is None:
                    process.terminate()
                    process.wait(timeout=8)
    audit = aggregate(measured, time_id, expected_seats, prefix, sent)
    if bulk_rate:
        injection = load(measured / "injector.json")
        workload_start = audit["bookingStartMs"]
        injection_overlap = max(0, min(workload_start + 40_000, injection["endedMs"])
                                - max(workload_start, injection["startedMs"])) / 40000
        precursor["bulkOverlapFraction"] = injection_overlap
    if fanout_info:
        result = mysql(f"""SELECT o.event_id,COUNT(n.id),COUNT(DISTINCT n.member_id),
TIMESTAMPDIFF(MICROSECOND,o.occurred_at,MAX(n.created_at)) DIV 1000,COUNT(*)-COUNT(sub.id)
FROM notification_outbox o JOIN notification_inbox n ON n.event_id=o.event_id
LEFT JOIN notification_subscription sub ON sub.member_id=n.member_id AND sub.performance_time_id=n.performance_time_id
AND sub.type='SEATS_RELEASED' AND sub.active=1 AND sub.activated_at<=o.occurred_at
WHERE o.reservation_id={fanout_info[0]} AND o.event_type='SEATS_RELEASED' GROUP BY o.event_id,o.occurred_at;""")
        event, count, unique, duration, unexpected = result[0].split("\t") if result else ("-", "0", "0", "0", "0")
        precursor["fanout"] = {"eventId": event, "inbox": int(count), "unique": int(unique),
                               "lastInsertMs": int(duration), "unexpected": int(unexpected)}
        audit["integrityPassed"] &= count == unique == "10000" and unexpected == "0"
        save(measured / "p2-audit.json", audit)
    (output / "broker-samples.jsonl").rename(measured / "broker-samples.jsonl")
    finish_report(measured, peak, audit, drain_info, precursor)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-metrics", action="store_true")
    parser.add_argument("directory", type=Path)
    parser.add_argument("scenarios", nargs="+",
                        choices=("smoke", "normal-1", "normal-2", "normal-3", "bulk-300",
                                 "bulk-1000", "fanout", "peak"))
    args = parser.parse_args()
    if not re.fullmatch(r"imticket-p6-run\.[A-Za-z0-9]{8}", args.directory.name):
        raise SystemExit("Use a dedicated P6 scratch directory")
    for scenario in args.scenarios:
        print(f"{scenario}: started", flush=True)
        run(args.directory, scenario, args.stage_metrics)
