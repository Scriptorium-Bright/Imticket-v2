"""Run the existing single-attempt workload after the outage tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

from test_accounts import prepare_accounts


def run_slo(lab):
    root = Path(__file__).resolve().parent.parents[5]
    k6 = root / "k6"
    output = lab.output / "slo"
    output.mkdir()
    _, tokens = prepare_accounts(lab.env["BASE_URL"], 64, 4, lab.directory / "slo-accounts.local.json")
    config = json.loads((k6 / "config/baseline.single-attempt.example.json").read_text())
    config["auth"]["tokenPoolSize"] = 64
    for settings, rate, duration in (
            (config["warmup"]["execution"], 3, 8), (config["measurement"], 8, 40)):
        settings.update(startRate=rate, stages=[{"duration": f"{duration}s", "target": rate}],
                        preAllocatedVUs=24, maxVUs=24, gracefulStop="8s")
    path = output / "pilot-config.json"
    path.write_text(json.dumps(config, indent=2))
    for phase in ("warmup", "baseline"):
        manifest, _ = lab.fixture(tokens)
        run = output / phase
        run.mkdir()
        env = dict(os.environ, BASE_URL=lab.env["BASE_URL"], RUN_PHASE=phase, RUN_KIND="baseline",
                   RUN_DIR=str(run), RUN_ID="p3-" + uuid.uuid4().hex[:12], PILOT_CONFIG_FILE=str(path),
                   TEST_TOKENS_FILE=str(tokens), PERFORMANCE_TIME_ID=str(manifest["performance_time_id"]),
                   K6_NO_USAGE_REPORT="true", K6_NEW_MACHINE_READABLE_SUMMARY="false")
        env.pop("TEST_ACCESS_TOKEN", None)
        with (run / "k6.log").open("w") as log:
            subprocess.run(["k6", "run", "--quiet", "--out", f"json={run / 'k6-points.json'}", str(k6 / "pilot.js")],
                           env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=90)

    time_id = int(manifest["performance_time_id"])
    from_probe = sys.modules["__main__"]
    from_probe.until(lambda: lab.mysql(
        f"""SELECT COUNT(DISTINCT o.event_id) FROM notification_outbox o
JOIN reserved_seat rs ON rs.reservation_id=o.reservation_id JOIN seat s ON s.id=rs.seat_id
LEFT JOIN notification_delivery d ON d.event_id=o.event_id AND d.status='ACCEPTED'
WHERE s.performance_time_id={time_id} AND (o.status<>'PUBLISHED' OR d.event_id IS NULL);"""),
        lambda rows: rows == ["0"], seconds=60)
    rows = [line.split("\t") for line in lab.mysql(f"""SELECT DISTINCT r.id,r.reservation_status,
p.status,COALESCE(o.event_id,'-'),COALESCE(o.status,'-'),
COALESCE(TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',o.occurred_at) DIV 1000,0)
FROM reservation r JOIN reserved_seat rs ON rs.reservation_id=r.id
JOIN seat s ON s.id=rs.seat_id JOIN payment_order p ON p.reservation_id=r.id
LEFT JOIN notification_outbox o ON o.reservation_id=r.id AND o.payment_order_id=p.id
WHERE s.performance_time_id={time_id} ORDER BY r.id;""")]
    seat_rows = [line.split("\t") for line in lab.mysql(f"""SELECT s.id,s.seat_status,
COUNT(CASE WHEN r.reservation_status='CONFIRMED' THEN 1 END)
FROM seat s LEFT JOIN reserved_seat rs ON rs.seat_id=s.id LEFT JOIN reservation r ON r.id=rs.reservation_id
WHERE s.performance_time_id={time_id} GROUP BY s.id,s.seat_status;""")]
    metrics = json.loads((run / "k6-summary.json").read_text())["metrics"]

    def count(name):
        return int(metrics[name]["values"]["count"])

    moments = []
    gateway = [json.loads(line) for line in lab.gateway_log.read_text().splitlines()]
    by_id = {}
    for item in gateway:
        by_id.setdefault(item["eventId"], []).append(item)
    for reservation, _, _, event, _, occurred in rows:
        accepted = by_id.get(event, [])
        if len(accepted) == 1 and accepted[0]["reservationId"] == int(reservation) and not accepted[0]["duplicate"]:
            moments.append({"eventId": event, "occurredAtMs": int(occurred), "acceptedAtMs": accepted[0]["atUnixMs"],
                            "latencyMs": accepted[0]["atUnixMs"] - int(occurred)})

    expected = count("payment_applied")
    reserved_seats = sum(row[1] == "RESERVED" for row in seat_rows)
    valid = (expected > 0 and expected == count("booking_completed") == len(rows) == len(moments)
             and reserved_seats == count("seats_confirmed") and len(seat_rows) == 1000
             and all((row[1], row[2]) in {("RESERVED", "1"), ("AVAILABLE", "0")} for row in seat_rows)
             and all(row[1:3] == ["CONFIRMED", "APPLIED"] and row[4] == "PUBLISHED" for row in rows)
             and all(item["latencyMs"] >= 0 for item in moments))
    from_probe.save(run / "p2-confirmation-latency.json", moments)
    from_probe.save(run / "p2-audit.json", {"integrityPassed": valid, "bookingConfirmedApplied": expected,
                                           "gatewayBookingEvents": len(moments), "reservedSeats": reserved_seats,
                                           "journeyStarts": count("iteration_started")})
    from_probe.save(run / "db-reconciliation.json", {"rows": rows, "seats": seat_rows})
    with (output / "slo-result.json").open("w") as report:
        subprocess.run([sys.executable, str(k6 / "scripts/check-slo.py"), "--profile", "normal", str(run)],
                       stdout=report, check=True)
    print(f"SLO passed: {expected} confirmations and {reserved_seats} seats reconciled", flush=True)
