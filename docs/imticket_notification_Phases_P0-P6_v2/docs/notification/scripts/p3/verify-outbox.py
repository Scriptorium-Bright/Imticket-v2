#!/usr/bin/env python3
"""Run P3 faults and the normal booking SLO against an isolated MySQL database."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[5]
K6 = ROOT / "k6"
sys.path.insert(0, str(K6 / "scripts"))
from preparation import api_data, PreparationError
from test_accounts import prepare_accounts

BASE = "http://127.0.0.1:38080"
MYSQL = "/opt/homebrew/opt/mysql@8.4/bin/mysql"


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def load(path):
    return json.loads(path.read_text())


def until(observe, predicate=bool, seconds=45):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = observe()
        if predicate(value):
            return value
        time.sleep(.2)
    raise RuntimeError(f"Timed out after {seconds}s")


class Lab:
    def __init__(self, directory):
        self.directory = directory
        self.output = directory / "output"
        self.mode = directory / "amqp-mode"
        self.gateway_log = self.output / "gateway.jsonl"
        self.app = None
        self.starts = 0
        self.gateway = None
        self.proxy = None
        self.prefix = "p3." + secrets.token_hex(5)
        self.env = dict(os.environ, BASE_URL=BASE, SERVER_PORT="38080", SERVER_ADDRESS="127.0.0.1",
                        DB_URL="jdbc:mysql://127.0.0.1:33316/p3_outbox?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true",
                        DB_USERNAME="root", DB_PASSWORD="", RABBITMQ_HOST="127.0.0.1", RABBITMQ_PORT="35673",
                        NOTIFICATION_ENABLED="true", NOTIFICATION_EXCHANGE=self.prefix,
                        NOTIFICATION_EMAIL_QUEUE=self.prefix + ".email", NOTIFICATION_EMAIL_DLQ=self.prefix + ".dlq",
                        NOTIFICATION_DEAD_LETTER_EXCHANGE=self.prefix + ".dlx", NOTIFICATION_EMAIL_GATEWAY="http",
                        NOTIFICATION_HTTP_GATEWAY_URL="http://127.0.0.1:18181/send",
                        NOTIFICATION_EMAIL_TEST_RECIPIENT_ENABLED="true",
                        NOTIFICATION_OUTBOX_LEASE="10s", NOTIFICATION_OUTBOX_CONFIRM_TIMEOUT="1s",
                        RESERVATION_EXPIRATION_SCHEDULER_ENABLED="false", PAYMENT_GATEWAY_PROVIDER="fake",
                        RESERVATION_BULK_SEAT_STATUS="true", RESERVATION_BULK_RESERVED_SEATS="true",
                        MANAGEMENT_HEALTH_MAIL_ENABLED="false",
                        LOGGING_LEVEL_ORG_EXAMPLE_TICKET_NOTIFICATION_PUBLISHER="DEBUG",
                        JWT_SECRET=secrets.token_hex(32))

    def mysql(self, sql, database=True):
        command = [MYSQL, "--no-defaults", "-N", "-B", "-u", "root", "-S", str(self.directory / "mysql.sock")]
        if database:
            command.append("p3_outbox")
        return subprocess.check_output(command, input="SET time_zone='+00:00';\n" + sql,
                                       text=True, timeout=15).splitlines()

    def health(self):
        if self.app and self.app.poll() is not None:
            raise RuntimeError(f"App exited: inspect app-{self.starts}.log")
        try:
            with urlopen(BASE + "/actuator/health", timeout=2) as response:
                return json.load(response)["status"] == "UP"
        except OSError:
            return False

    def change_mode(self, mode):
        staging = self.mode.with_suffix(".next")
        staging.write_text(mode)
        staging.replace(self.mode)

    def start(self, wrong_route=False):
        self.starts += 1
        env = dict(self.env)
        if wrong_route:
            env["NOTIFICATION_OUTBOX_ROUTING_KEY"] = "p3.no-binding"
        override = env.get("P3_APP_JAR")
        jar = Path(override) if override else next((ROOT / "build/libs").glob("*-SNAPSHOT.jar"))
        with (self.output / f"app-{self.starts}.log").open("w") as log:
            self.app = subprocess.Popen(
                ["java", "-Xms256m", "-Xmx768m",
                 "-agentlib:jdwp=transport=dt_socket,server=y,suspend=n,address=127.0.0.1:35005",
                 "-jar", str(jar)], env=env, stdout=log, stderr=subprocess.STDOUT,
            )
        until(self.health, seconds=90)

    def stop(self, force=False):
        if self.app and self.app.poll() is None:
            (self.app.kill if force else self.app.terminate)()
            self.app.wait(timeout=20)

    def fixture(self, token_path=None):
        spec = importlib.util.spec_from_file_location("fixture_builder", K6 / "scripts/prepare-fixture.py")
        fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixture)
        os.environ["BASE_URL"] = BASE
        if token_path:
            os.environ["TEST_TOKENS_FILE"] = str(token_path)
            os.environ.pop("TEST_ACCESS_TOKEN", None)
        else:
            account = api_data(BASE, "POST", "/api/auth/register",
                               {"username": "p3-" + secrets.token_hex(12), "password": secrets.token_urlsafe(30)})
            os.environ["TEST_ACCESS_TOKEN"] = account["accessToken"]
            os.environ.pop("TEST_TOKENS_FILE", None)
        manifest = fixture.prepare("musical-low", K6 / "config/fixture-template.json",
                                   30, self.directory / "fixture.env.sh")
        return load(manifest), load(manifest.parent / "initial-seats.json")

    def book(self, index):
        seat = self.seats[index]["id"]
        reservation = api_data(BASE, "POST", "/api/reservations/pre-reserve",
                               {"performanceTimeId": self.manifest["performance_time_id"], "seatIds": [seat]},
                               self.token, extra_headers={"Idempotency-Key": "p3-r-" + secrets.token_hex(12)})["id"]
        payment = api_data(BASE, "POST", "/api/payments/prepare", {"reservationId": reservation},
                           self.token, extra_headers={"Idempotency-Key": "p3-p-" + secrets.token_hex(12)})
        return reservation, payment["paymentOrderId"], payment["providerPaymentId"], seat

    def verify(self, booking):
        _, payment, provider, _ = booking
        result = api_data(BASE, "POST", f"/api/payments/{payment}/verify",
                          {"providerPaymentId": provider}, self.token, timeout=10)
        return [result["reservationStatus"], result["paymentStatus"]]

    def state(self, booking):
        reservation, payment, _, seat = booking
        rows = self.mysql(f"""SELECT r.reservation_status, p.status, s.seat_status
FROM reservation r JOIN payment_order p ON p.reservation_id=r.id
JOIN reserved_seat rs ON rs.reservation_id=r.id JOIN seat s ON s.id=rs.seat_id
WHERE r.id={reservation} AND p.id={payment} AND s.id={seat};""")
        return rows[0].split("\t")

    def outbox(self, booking):
        rows = self.mysql(f"""SELECT event_id,status,attempts,COALESCE(last_failure,'-'),
COALESCE(CAST(lease_until AS CHAR),'-') FROM notification_outbox WHERE reservation_id={booking[0]};""")
        if not rows:
            return None
        event_id, status, attempts, failure, lease = rows[0].split("\t")
        return {"eventId": event_id, "status": status, "attempts": int(attempts), "failure": failure, "lease": lease}

    def accepted(self, event_id):
        if not self.gateway_log.exists():
            return []
        with self.gateway_log.open() as source:
            return [row for line in source if (row := json.loads(line))["eventId"] == event_id]

    def metric(self, name, outcome):
        with urlopen(BASE + "/actuator/prometheus", timeout=5) as response:
            sample = response.read().decode()
        pattern = fr'^{name}{{[^}}]*outcome="{outcome}"[^}}]*}} (\S+)$'
        found = re.search(pattern, sample, re.MULTILINE)
        return float(found[1]) if found else 0

    def published_once(self, booking):
        row = until(lambda: self.outbox(booking), lambda row: row is not None and row["status"] == "PUBLISHED")
        event = row["eventId"]
        deliveries = until(lambda: self.accepted(event))
        assert len(deliveries) == 1 and deliveries[0]["status"] == 202
        until(lambda: self.mysql(f"SELECT status FROM notification_delivery WHERE event_id='{event}';"),
              lambda statuses: statuses == ["ACCEPTED"])
        assert self.state(booking) == ["CONFIRMED", "APPLIED", "RESERVED"]
        return row

    def f04(self):
        booking = self.book(0)
        marker = self.output / "f04-barrier"
        marker.mkdir()
        with (marker / "debugger.log").open("w") as log:
            debugger = subprocess.Popen(
                ["java", "--add-modules", "jdk.jdi", str(HERE / "CommitBarrier.java"), str(marker),
                 "org.example.ticket.notification.publisher.NotificationPublisher", "publish"],
                stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                until(lambda: (marker / "barrier.ready").is_file())
                assert self.verify(booking) == ["CONFIRMED", "APPLIED"]
                until(lambda: (marker / "barrier.json").is_file())
                event = load(marker / "barrier.json")
                before = self.outbox(booking)
                before_state = self.state(booking)
                assert before["eventId"] == event["eventId"] and before["status"] == "PROCESSING"
                assert event["reservationId"] == booking[0] and not self.accepted(event["eventId"])
                assert before_state == ["CONFIRMED", "APPLIED", "RESERVED"]
                killed_at = time.time_ns() // 1_000_000
                self.stop(force=True)
                assert self.app.returncode == -9
            finally:
                if debugger.poll() is None:
                    debugger.terminate()
                debugger.wait(timeout=10)
        self.start()
        relayed = self.published_once(booking)
        assert relayed["eventId"] == event["eventId"] and relayed["attempts"] >= 2
        for _ in range(3):
            assert self.verify(booking) == ["CONFIRMED", "APPLIED"]
        assert self.outbox(booking) == relayed
        return {"barrier": event, "paymentOrderId": booking[1], "beforeState": before_state, "claimed": before,
                "after": relayed, "killSignal": 9, "killedAtMs": killed_at, "accepted": self.accepted(event["eventId"])}

    def f01(self):
        booking = self.book(1)
        self.change_mode("down")
        try:
            assert self.verify(booking) == ["CONFIRMED", "APPLIED"]
            failure = until(lambda: self.outbox(booking), lambda row: row and row["failure"] != "-")
            assert failure["status"] != "PUBLISHED" and not self.accepted(failure["eventId"])
        finally:
            self.change_mode("normal")
        return {"failure": failure, "after": self.published_once(booking)}

    def f02(self):
        self.stop()
        self.start(wrong_route=True)
        booking = self.book(2)
        assert self.verify(booking) == ["CONFIRMED", "APPLIED"]
        failure = until(lambda: self.outbox(booking), lambda row: row and row["failure"] == "RETURNED")
        assert failure["status"] != "PUBLISHED" and not self.accepted(failure["eventId"])
        self.stop()
        self.start()
        return {"failure": failure, "after": self.published_once(booking)}

    def f03(self):
        booking = self.book(3)
        duplicate_count = self.metric("notification_email_delivery_total", "duplicate")
        self.change_mode("drop-confirm")
        try:
            assert self.verify(booking) == ["CONFIRMED", "APPLIED"]
            failure = until(lambda: self.outbox(booking), lambda row: row and row["failure"] == "TIMEOUT")
            first = until(lambda: self.accepted(failure["eventId"]))
            assert len(first) == 1
            drops = (self.output / "proxy-faults.jsonl").read_text().splitlines()
            assert drops
        finally:
            self.change_mode("normal")
        after = self.published_once(booking)
        until(lambda: self.metric("notification_email_delivery_total", "duplicate"),
              lambda value: value > duplicate_count)
        return {"failure": failure, "after": after, "suppressedConfirmFrames": len(drops), "provider": first}

    def f05(self):
        booked = self.book(4)
        self.mysql("""CREATE TRIGGER p3_reject_insert BEFORE INSERT ON notification_outbox FOR EACH ROW
SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='P3 test: injected INSERT failure';""")
        try:
            try:
                self.verify(booked)
            except PreparationError as error:
                response_status = error.http_status
                assert response_status == 500, f"Expected HTTP 500, received {response_status}"
                assert "P3 test: injected INSERT failure" in (self.output / f"app-{self.starts}.log").read_text()
            else:
                raise AssertionError("The commit succeeded despite the Outbox insert failure")
            state = self.state(booked)
            assert state == ["PENDING_PAYMENT", "READY", "LOCKED"] and self.outbox(booked) is None
        finally:
            self.mysql("DROP TRIGGER p3_reject_insert;")
        assert self.verify(booked) == ["CONFIRMED", "APPLIED"]
        insert_recovery = self.published_once(booked)

        booked = self.book(5)
        self.mysql("""DELIMITER $$
CREATE TRIGGER p3_reject_published BEFORE UPDATE ON notification_outbox FOR EACH ROW
BEGIN
IF NEW.status = 'PUBLISHED' THEN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='P3 test: injected result update failure';
END IF;
END$$
DELIMITER ;
""")
        try:
            previous = self.metric("notification_outbox_relay_total", "state_error")
            assert self.verify(booked) == ["CONFIRMED", "APPLIED"]
            until(lambda: self.metric("notification_outbox_relay_total", "state_error"), lambda value: value > previous)
            claim = self.outbox(booked)
            assert claim["status"] == "PROCESSING" and claim["lease"] != "-"
            first = until(lambda: self.accepted(claim["eventId"]))
            duplicates = self.metric("notification_email_delivery_total", "duplicate")
        finally:
            self.mysql("DROP TRIGGER p3_reject_published;")
        after = self.published_once(booked)
        until(lambda: self.metric("notification_email_delivery_total", "duplicate"),
              lambda value: value > duplicates)
        assert after["attempts"] >= 2
        return {"insertFailureHttpStatus": response_status, "insertFailurePreservedState": state, "insertRecovery": insert_recovery,
                "afterAckButStateUpdateFailed": claim, "afterLeaseRetry": after, "acceptedOnce": first}

    def run(self, resume=False):
        if resume:
            self.prefix = load(self.output / "topology.json")["exchange"]
            self.env.update(NOTIFICATION_EXCHANGE=self.prefix, NOTIFICATION_EMAIL_QUEUE=self.prefix + ".email",
                            NOTIFICATION_EMAIL_DLQ=self.prefix + ".dlq", NOTIFICATION_DEAD_LETTER_EXCHANGE=self.prefix + ".dlx")
            self.starts = max(int(path.stem.split("-")[1]) for path in self.output.glob("app-*.log"))
        else:
            self.mysql("CREATE DATABASE p3_outbox;", database=False)
        self.change_mode("normal")
        with (self.output / "proxy.log").open("w") as proxy_log, (self.output / "gateway.log").open("w") as gateway_log:
            self.proxy = subprocess.Popen([sys.executable, str(HERE / "confirm-proxy.py"), str(self.mode),
                                           str(self.output / "proxy-faults.jsonl")], stdout=proxy_log, stderr=subprocess.STDOUT)
            self.gateway = subprocess.Popen([sys.executable, str(K6 / "scripts/fake_email_gateway.py"),
                                              "--log-file", str(self.gateway_log)], stdout=gateway_log, stderr=subprocess.STDOUT)
        self.start()
        self.manifest, self.seats = self.fixture()
        self.token = os.environ["TEST_ACCESS_TOKEN"]
        save(self.output / "topology.json", {"exchange": self.prefix, "queue": self.prefix + ".email",
                                             "dlq": self.prefix + ".dlq", "dlx": self.prefix + ".dlx"})
        scenarios = ("f05",) if resume or "--only-f05" in sys.argv[2:] else ("f04", "f01", "f02", "f03", "f05")
        for name in scenarios:
            print(f"{name.upper()} started", flush=True)
            save(self.output / f"{name}.json", getattr(self, name)())
            print(f"{name.upper()} passed", flush=True)
        if len(sys.argv) > 2 and sys.argv[2] == "--slo":
            from outbox_slo import run_slo
            run_slo(self)

    def close(self):
        self.stop()
        for process in (self.gateway, self.proxy):
            if process and process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


if __name__ == "__main__":
    directory = Path(sys.argv[1]).resolve(strict=True)
    if not re.fullmatch(r"imticket-outbox-local\.[A-Za-z0-9]{8}", directory.name):
        raise SystemExit("Use a fresh P3 experiment directory and the dedicated MySQL socket")
    test = Lab(directory)
    try:
        test.run(resume="--resume-f05" in sys.argv[2:])
    finally:
        test.close()
