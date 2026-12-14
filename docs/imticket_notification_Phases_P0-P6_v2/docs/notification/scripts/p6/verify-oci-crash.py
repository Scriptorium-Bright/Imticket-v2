#!/usr/bin/env python3
"""Verify the final OCI Outbox lease with a real kill after COMMIT."""
import importlib.util
from pathlib import Path
import re
import secrets
import subprocess
import sys

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("p6_load", HERE / "verify-load.py")
load = importlib.util.module_from_spec(spec)
spec.loader.exec_module(load)
app = "imticket-p6-app"


def container(command):
    guard = "test \"$(docker inspect --format '{{index .Config.Labels \"purpose\"}}' " + app + ")\" = imticket-p6-test"
    return subprocess.check_output([*load.SSH, f"{guard} && docker {command} {app}"],
                                   text=True, timeout=30).strip()


def health():
    from urllib.request import urlopen
    try:
        with urlopen(load.BASE + "/actuator/health", timeout=3) as response:
            return response.status == 200
    except OSError:
        return False


def snapshot(event):
    row = load.mysql(f"""SELECT o.status,o.attempts,r.reservation_status,p.status,
(SELECT COUNT(*) FROM notification_delivery d WHERE d.event_id=o.event_id AND d.status='ACCEPTED'),
(SELECT COUNT(*) FROM notification_inbox n WHERE n.event_id=o.event_id)
FROM notification_outbox o JOIN reservation r ON r.id=o.reservation_id JOIN payment_order p ON p.id=o.payment_order_id
WHERE o.event_id='{event}';""")
    if not row:
        return None
    status, attempts, reservation, payment, gateway, inbox = row[0].split("\t")
    return {"outboxStatus": status, "publishAttempts": int(attempts), "reservationStatus": reservation,
            "paymentStatus": payment, "acceptedChannels": int(gateway), "inbox": int(inbox)}


def verify(root):
    out = root / "oci-crash"
    out.mkdir()
    _, tokens = load.prepare_accounts(load.BASE, 64, 4, root / "accounts.local.json")
    load.mint_contacts(tokens)
    fixture, seats = load.fixture(out / "fixture.env", "musical-low", tokens)
    actor = load.load(tokens)[0]["accessToken"]
    reservation = load.api_data(load.BASE, "POST", "/api/reservations/pre-reserve",
                               {"performanceTimeId": fixture["performance_time_id"], "seatIds": [seats[0]["id"]]},
                               actor, extra_headers={"Idempotency-Key": "p6-crash-" + secrets.token_hex(8)})["id"]
    payment = load.api_data(load.BASE, "POST", "/api/payments/prepare", {"reservationId": reservation}, actor,
                           extra_headers={"Idempotency-Key": "p6-pay-" + secrets.token_hex(8)})
    with (out / "debugger.log").open("w") as log:
        debugger = subprocess.Popen(["java", "--add-modules", "jdk.jdi", str(HERE.parent / "p3/CommitBarrier.java"),
                                    str(out), "org.example.ticket.notification.publisher.NotificationPublisher",
                                    "publish"], stdout=log, stderr=subprocess.STDOUT)
        killed = False
        try:
            load.wait_for(lambda: (out / "barrier.ready").is_file() or debugger.poll() is not None, bool, 20)
            assert debugger.poll() is None
            result = load.api_data(load.BASE, "POST", f"/api/payments/{payment['paymentOrderId']}/verify",
                                   {"providerPaymentId": payment["providerPaymentId"]}, actor)
            assert [result["reservationStatus"], result["paymentStatus"]] == ["CONFIRMED", "APPLIED"]
            load.wait_for((out / "barrier.json").is_file, bool, 15)
            marker = load.load(out / "barrier.json")
            event = marker["eventId"]
            assert marker["reservationId"] == reservation and re.fullmatch("[0-9a-f-]{36}", event)
            before = snapshot(event)
            assert before == {"outboxStatus": "PROCESSING", "publishAttempts": 1, "reservationStatus": "CONFIRMED",
                              "paymentStatus": "APPLIED", "acceptedChannels": 0, "inbox": 0}, before
            killed_at = load.now_ms()
            assert container("kill --signal KILL") == app
            killed = True
            assert container("inspect --format '{{.State.ExitCode}}'") == "137"
        finally:
            if debugger.poll() is None:
                debugger.terminate()
                debugger.wait(timeout=5)
            if killed:
                assert container("start") == app
    load.wait_for(health, bool, 90)
    after = load.wait_for(lambda: snapshot(event), lambda row: (
        row and row["outboxStatus"] == "PUBLISHED" and row["acceptedChannels"] == 2 and row["inbox"] == 1), 100)
    assert after["publishAttempts"] == 2 and after["reservationStatus"] == "CONFIRMED"
    load.save(out / "result.json", {"eventId": event, "reservationId": reservation, "killSignal": 9,
                                   "before": before, "after": after,
                                   "killToRecoveryObservedMs": load.now_ms() - killed_at})


if __name__ == "__main__":
    path = Path(sys.argv[1]).resolve(strict=True)
    if not re.fullmatch(r"imticket-p6-run\.[A-Za-z0-9]{8}", path.name):
        raise SystemExit("Use the dedicated P6 scratch directory.")
    verify(path)
