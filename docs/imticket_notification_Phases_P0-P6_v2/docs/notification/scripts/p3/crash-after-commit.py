#!/usr/bin/env python3
"""Reproduce the F04 gap in the already isolated OCI experiment."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import urllib.request

import run

sys.path.insert(0, str(run.K6 / "scripts"))
from preparation import api_data

OUTPUT = run.OUT / "p3-f04"
COMPOSE = ["docker", "compose", "-f", "compose.yml", "-f", "compose-confirmation-timing.yml", "-f", "compose-crash.yml"]


def until(observe, predicate, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = observe()
        if predicate(value):
            return value
        time.sleep(.25)
    raise RuntimeError("P3 condition timed out")


def health():
    try:
        with urllib.request.urlopen(f"{run.BASE}/actuator/health", timeout=2) as response:
            return json.load(response)["status"]
    except OSError:
        return None


def state(reservation, payment, seat):
    query = f"""SELECT r.reservation_status, p.status, s.seat_status
FROM reservation r JOIN payment_order p ON p.reservation_id=r.id
JOIN reserved_seat rs ON rs.reservation_id=r.id JOIN seat s ON s.id=rs.seat_id
WHERE r.id={int(reservation)} AND p.id={int(payment)} AND s.id={int(seat)};"""
    return run.mysql(query)[0].split("\t")


def gateway_entries(reservation):
    with (run.OUT / "gateway.jsonl").open() as log:
        return [row for line in log if (row := json.loads(line))["reservationId"] == reservation]


def queue_snapshot():
    return subprocess.check_output(
        ["docker", "exec", run.MQ, "rabbitmqctl", "-q", "list_queues",
         "name", "messages_ready", "messages_unacknowledged", "--no-table-headers"],
        text=True, timeout=15,
    ).splitlines()


def prepare_fixture(token):
    spec = importlib.util.spec_from_file_location("prepare_fixture", run.K6 / "scripts/prepare-fixture.py")
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    os.environ.update(BASE_URL=run.BASE, TEST_ACCESS_TOKEN=token)
    os.environ.pop("TEST_TOKENS_FILE", None)
    manifest = fixture.prepare("musical-low", run.K6 / "config/fixture-template.json", 30, OUTPUT / "fixture.env.sh")
    run.save(OUTPUT / "fixture.json", run.load(manifest))
    return run.load(manifest)["performance_time_id"], [row["id"] for row in run.load(manifest.parent / "initial-seats.json")]


def run_probe():
    account = api_data(run.BASE, "POST", "/api/auth/register",
                       {"username": "p3-f04-" + secrets.token_hex(12), "password": secrets.token_urlsafe(30)})
    token = account["accessToken"]
    time_id, seats = prepare_fixture(token)

    def book(seat):
        reservation = api_data(run.BASE, "POST", "/api/reservations/pre-reserve",
                               {"performanceTimeId": time_id, "seatIds": [seat]}, token,
                               extra_headers={"Idempotency-Key": "p3-r-" + secrets.token_hex(12)})["id"]
        payment = api_data(run.BASE, "POST", "/api/payments/prepare", {"reservationId": reservation}, token,
                           extra_headers={"Idempotency-Key": "p3-p-" + secrets.token_hex(12)})
        return reservation, payment["paymentOrderId"], payment["providerPaymentId"]

    def verify(payment, provider):
        value = api_data(run.BASE, "POST", f"/api/payments/{payment}/verify", {"providerPaymentId": provider}, token, timeout=15)
        return [value["reservationStatus"], value["paymentStatus"]]

    control_reservation, control_payment, control_provider = book(seats[0])
    assert verify(control_payment, control_provider) == ["CONFIRMED", "APPLIED"]
    control = until(lambda: gateway_entries(control_reservation), bool)
    reservation, payment, provider = book(seats[1])
    committed = ["CONFIRMED", "APPLIED", "RESERVED"]
    assert state(reservation, payment, seats[1]) == ["PENDING_PAYMENT", "READY", "LOCKED"]

    with (OUTPUT / "barrier.log").open("w") as log:
        barrier = subprocess.Popen(["java", "--add-modules", "jdk.jdi", "CommitBarrier.java", str(OUTPUT)],
                                   stdout=log, stderr=subprocess.STDOUT)
        try:
            until(lambda: (OUTPUT / "barrier.ready").exists() or barrier.poll() is not None, bool)
            assert barrier.poll() is None, "Debugger failed to attach"
            with ThreadPoolExecutor(max_workers=1) as executor:
                verify_call = executor.submit(verify, payment, provider)
                until(lambda: (OUTPUT / "barrier.json").exists(), bool)
                event = run.load(OUTPUT / "barrier.json")
                assert event["reservationId"] == reservation
                before_kill = state(reservation, payment, seats[1])
                assert before_kill == committed
                event_id = event["eventId"]
                before_publish_log = subprocess.check_output(
                    ["docker", "logs", run.APP], stderr=subprocess.STDOUT, text=True, timeout=15)
                assert f"Notification publish requested: eventId={event_id}" not in before_publish_log
                before_queues = queue_snapshot()
                killed_at = run.milliseconds()
                subprocess.run([*COMPOSE, "kill", "-s", "SIGKILL", "app"], check=True)
                exit_code = subprocess.check_output(["docker", "inspect", "--format", "{{.State.ExitCode}}", run.APP],
                                                    text=True).strip()
                assert exit_code == "137"
                try:
                    first_response = verify_call.result()
                except (ValueError, OSError) as error:
                    first_response = type(error).__name__
        finally:
            if barrier.poll() is None:
                barrier.terminate()
            barrier.wait(timeout=15)

    subprocess.run([*COMPOSE, "up", "-d", "--no-deps", "app"], check=True)
    until(health, lambda status: status == "UP", 80)
    replay = [verify(payment, provider) for _ in range(3)]
    assert replay == [["CONFIRMED", "APPLIED"]] * 3
    after_restart = state(reservation, payment, seats[1])
    assert after_restart == committed
    next_reservation, next_payment, next_provider = book(seats[2])
    assert verify(next_payment, next_provider) == ["CONFIRMED", "APPLIED"]
    healthy = until(lambda: gateway_entries(next_reservation), bool)
    no_delivery = run.mysql(f"SELECT COUNT(*) FROM notification_delivery WHERE event_id='{event_id}';") == ["0"]
    missed = gateway_entries(reservation)
    restart_log = subprocess.check_output(["docker", "logs", run.APP], stderr=subprocess.STDOUT, text=True)
    result = {
        "barrier": event, "paymentOrderId": payment, "seatId": seats[1],
        "databaseBeforeKill": before_kill, "queueBeforeKill": before_queues,
        "killedAtMs": killed_at, "exitCode": int(exit_code), "firstVerify": first_response,
        "databaseAfterRestart": after_restart, "reverifyResponses": replay,
        "publishBeforeKill": False,
        "publishAfterRestart": f"Notification publish requested: eventId={event_id}" in restart_log,
        "deliveryRowAfterRestart": not no_delivery, "gatewayEntriesForInterruptedBooking": missed,
        "controlGatewayEntry": control[0], "healthyAfterRestartGatewayEntry": healthy[0],
        "queueAfterRestart": queue_snapshot(), "observedUntilMs": run.milliseconds(),
    }
    run.save(OUTPUT / "f04-result.json", result)
    assert not result["publishAfterRestart"] and no_delivery and not missed
    print("F04 reproduced: committed booking and no email after restart and three verifies", flush=True)


if __name__ == "__main__":
    if not run.ROOT.name.startswith("imticket-notify-p2.") or not (run.ROOT / "compose-crash.yml").is_file():
        raise SystemExit("Use only the isolated experiment directory")
    OUTPUT.mkdir()
    run_probe()
