#!/usr/bin/env python3
"""Exercise real SIGKILL, MySQL, and durable RabbitMQ queues in the isolated P4 lab."""
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import urlopen
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
P3 = HERE.parent / "p3"
sys.path.insert(0, str(P3))
spec = importlib.util.spec_from_file_location("outbox_probe", P3 / "verify-outbox.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
from outbox_slo import run_slo

save, load, until = probe.save, probe.load, probe.until
now_ms = lambda: time.time_ns() // 1_000_000


class DeliveryLab(probe.Lab):
    def __init__(self, directory, baseline):
        super().__init__(directory)
        self.output = directory / ("p4-before" if baseline else "p4-after")
        self.output.mkdir()
        self.gateway_log = self.output / "gateway.jsonl"
        self.mode = self.output / "amqp-mode"
        self.fault_file = self.output / "fault.json"
        self.prefix = self.prefix.replace("p3.", "p4.")
        self.baseline = baseline
        self.jar = (directory / "p3-error-fix.jar" if baseline
                    else next((probe.ROOT / "build/libs").glob("*-SNAPSHOT.jar")))
        libraries = []
        with ZipFile(self.jar) as archive:
            for library in ("amqp-client", "slf4j-api"):
                name = next(name for name in archive.namelist()
                            if re.fullmatch(r"BOOT-INF/lib/" + library + r"-.+\.jar", name))
                target = self.output / Path(name).name
                target.write_bytes(archive.read(name))
                libraries.append(str(target))
        self.amqp_classpath = os.pathsep.join(libraries)
        self.env.update(P3_APP_JAR=str(self.jar), NOTIFICATION_EXCHANGE=self.prefix,
                        NOTIFICATION_EMAIL_QUEUE=self.prefix + ".email",
                        NOTIFICATION_EMAIL_DLQ=self.prefix + ".dlq",
                        NOTIFICATION_DEAD_LETTER_EXCHANGE=self.prefix + ".dlx",
                        NOTIFICATION_HTTP_GATEWAY_IDEMPOTENCY_SUPPORTED="true",
                        NOTIFICATION_HTTP_GATEWAY_TIMEOUT_MS="1000",
                        NOTIFICATION_EMAIL_DELIVERY_LEASE="5s",
                        NOTIFICATION_EMAIL_DELIVERY_POLL_DELAY="125ms")
        self.seat_index = 0

    def prepare(self):
        self.change_mode("normal")
        self.fault()
        with (self.output / "proxy.log").open("w") as proxy_log, (self.output / "gateway.log").open("w") as gateway_log:
            self.proxy = subprocess.Popen([sys.executable, str(P3 / "confirm-proxy.py"), str(self.mode),
                                           str(self.output / "proxy-faults.jsonl")],
                                          stdout=proxy_log, stderr=subprocess.STDOUT)
            self.gateway = subprocess.Popen([sys.executable, str(probe.K6 / "scripts/fake_email_gateway.py"),
                                              "--log-file", str(self.gateway_log), "--fault-file", str(self.fault_file)],
                                             stdout=gateway_log, stderr=subprocess.STDOUT)
        self.start()
        self.manifest, self.seats = self.fixture()
        self.token = os.environ["TEST_ACCESS_TOKEN"]

    def fault(self, **options):
        pending = self.fault_file.with_suffix(".next")
        save(pending, options)
        pending.replace(self.fault_file)

    def row(self, event):
        assert re.fullmatch(r"[0-9a-f-]{36}", event)
        columns = ("status" if self.baseline else
                   "status,COALESCE(attempts,0),COALESCE(failure_type,'-'),"
                   "COALESCE(TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',next_action_at) DIV 1000,0),"
                   "COALESCE(dead_letter_pending,0),COALESCE(provider_message_id,'-')")
        rows = self.mysql(f"SELECT {columns} FROM notification_delivery WHERE event_id='{event}';")
        if not rows:
            return None
        if self.baseline:
            return {"status": rows[0]}
        status, attempts, reason, due, dead_letter, receipt = rows[0].split("\t")
        return {"status": status, "attempts": int(attempts), "failure": reason, "nextActionMs": int(due),
                "deadLetterPending": dead_letter == "1", "providerMessageId": receipt}

    def state_is(self, event, status):
        return until(lambda: self.row(event), lambda row: row and row["status"] == status)

    def next_booking(self):
        booking = self.book(self.seat_index)
        self.seat_index += 1
        return booking

    def commit(self, booking):
        assert self.verify(booking) == ["CONFIRMED", "APPLIED"]
        assert self.state(booking) == ["CONFIRMED", "APPLIED", "RESERVED"]
        return self.outbox(booking)["eventId"]

    def gateway_rows(self, event):
        return sorted(self.accepted(event), key=lambda row: row["attempt"])

    def broker(self, suffix, peek=False):
        args = ["java", "-cp", self.amqp_classpath, str(HERE / "BrokerProbe.java"), self.prefix + suffix]
        if peek:
            args.append("peek")
        lines = subprocess.check_output(args, text=True, timeout=15).strip().splitlines()
        return {"count": int(lines[0]), "first": json.loads(lines[1]) if len(lines) > 1 else None}

    @contextmanager
    def barrier(self, name, target, method):
        directory = self.output / name
        directory.mkdir()
        with (directory / "debugger.log").open("w") as log:
            debugger = subprocess.Popen(
                ["java", "--add-modules", "jdk.jdi", str(P3 / "CommitBarrier.java"), str(directory),
                 "org.example.ticket.notification." + target, method],
                stdout=log, stderr=subprocess.STDOUT)
            try:
                until(lambda: (directory / "barrier.ready").is_file() or debugger.poll() is not None)
                assert debugger.poll() is None, (directory / "debugger.log").read_text()
                yield directory / "barrier.json"
            finally:
                if debugger.poll() is None:
                    debugger.terminate()
                debugger.wait(timeout=10)

    def crash_case(self, name, target, method, status, before_requests, after_requests):
        booking = self.next_booking()
        with self.barrier(name, target, method) as marker:
            event = self.commit(booking)
            until(marker.is_file)
            point = load(marker)
            assert point["eventId"] == event, point
            before = self.row(event)
            calls_before = self.gateway_rows(event)
            assert before["status"] == status and len(calls_before) == before_requests, (before, calls_before)
            kill_ms = now_ms()
            self.stop(force=True)
            assert self.app.returncode == -9
        self.start()
        expected_metric = "duplicate" if self.baseline else "redelivered"
        deliveries = until(lambda: self.metric("notification_email_delivery_total", expected_metric))
        if self.baseline:
            assert self.row(event) == before
            assert self.gateway_rows(event) == calls_before
        else:
            self.state_is(event, "ACCEPTED")
            calls = self.assert_acceptance(event, after_requests)
            if status == "RETRY_WAIT":
                assert calls[-1]["atUnixMs"] >= before["nextActionMs"], (before, calls)
        return {"eventId": event, "barrier": point, "killSignal": 9, "killedAtMs": kill_ms,
                "before": before, "after": self.row(event), "gatewayBefore": calls_before,
                "gatewayAfter": self.gateway_rows(event), "brokerRedeliveryOrDuplicateMetric": deliveries}

    def assert_acceptance(self, event, requests):
        rows = until(lambda: self.gateway_rows(event), lambda rows: len(rows) >= requests)
        assert len(rows) == requests and sum(row["accepted"] for row in rows) == 1, rows
        assert self.row(event)["providerMessageId"] == "fake-" + event
        return rows

    def terminal(self, event, status):
        self.state_is(event, status)
        return until(lambda: self.row(event),
                     lambda row: not row["deadLetterPending"] and not row["nextActionMs"])

    def lasting_503(self, require_empty_dlq=False):
        before = self.broker(".dlq")
        if require_empty_dlq:
            assert before["count"] == 0, before
        self.fault(status=503)
        started = time.monotonic()
        booking = self.next_booking()
        event = self.commit(booking)
        terminal = self.terminal(event, "UNKNOWN")
        until(lambda: time.monotonic() - started >= 30, seconds=32)
        fault_window = time.monotonic() - started
        self.fault()
        rows = self.gateway_rows(event)
        assert [row["status"] for row in rows] == [503, 503, 503] and terminal["attempts"] == 3, rows
        assert not any(row["accepted"] for row in rows), rows
        gaps = [after["atUnixMs"] - before["atUnixMs"] for before, after in zip(rows, rows[1:])]
        assert gaps[0] >= 1000 and gaps[1] >= 2000, gaps
        after = self.broker(".dlq", peek=before["count"] == 0)
        assert after["count"] == before["count"] + 1, after
        if before["count"] == 0:
            message = after["first"]
            assert message and message["eventId"] == event and message["reservationId"] == booking[0], after
        return {"eventId": event, "faultWindowSeconds": fault_window,
                "retryGapsMs": gaps, "gateway": rows, "delivery": terminal,
                "dlqName": self.prefix + ".dlq", "dlqBefore": before, "dlqAfter": after}

    def retry_after(self):
        self.fault(status=429, retryAfter=2, firstAttempts=1)
        event = self.commit(self.next_booking())
        self.state_is(event, "ACCEPTED")
        rows = self.assert_acceptance(event, 2)
        gap = rows[1]["atUnixMs"] - rows[0]["atUnixMs"]
        assert rows[0]["status"] == 429 and gap >= 2000, rows
        self.fault()
        return {"eventId": event, "retryGapMs": gap, "gateway": rows, "delivery": self.row(event)}

    def permanent_and_replay(self):
        before = self.broker(".dlq")
        self.fault(status=400)
        event = self.commit(self.next_booking())
        terminal = self.terminal(event, "FAILED")
        after = self.broker(".dlq", peek=True)
        assert after["count"] == before["count"] + 1, after
        if before["count"] == 0:
            assert after["first"]["eventId"] == event
        assert [row["status"] for row in self.gateway_rows(event)] == [400]
        self.fault()
        updated = self.mysql(f"""UPDATE notification_delivery
SET status='RETRY_WAIT', next_action_at=UTC_TIMESTAMP(6), attempts=0,
    failure_type=NULL, updated_at=UTC_TIMESTAMP(6)
WHERE event_id='{event}' AND channel='EMAIL' AND status='FAILED' AND dead_letter_pending=0
AND recipient_id='notification-test@example.test' AND event_payload IS NOT NULL AND lease_token IS NULL;
SELECT ROW_COUNT();""")
        assert updated == ["1"], updated
        self.state_is(event, "ACCEPTED")
        rows = self.assert_acceptance(event, 2)
        return {"eventId": event, "terminalDelivery": terminal, "dlqBefore": before, "dlqAfter": after,
                "replayUpdatedRows": int(updated[0]), "gateway": rows, "delivery": self.row(event)}

    def response_loss(self, idempotent):
        if not idempotent:
            self.stop()
            self.env["NOTIFICATION_HTTP_GATEWAY_IDEMPOTENCY_SUPPORTED"] = "false"
            self.start()
        self.fault(kind="drop-accepted", firstAttempts=1)
        event = self.commit(self.next_booking())
        if idempotent:
            before = self.state_is(event, "RETRY_WAIT")
            self.state_is(event, "ACCEPTED")
            rows = self.assert_acceptance(event, 2)
            assert rows[1]["duplicate"] and before["failure"] == "IOException", (before, rows)
        else:
            before = self.terminal(event, "UNKNOWN")
            time.sleep(1.5)
            rows = self.gateway_rows(event)
            assert len(rows) == 1 and rows[0]["accepted"], rows
        self.fault()
        if not idempotent:
            self.stop()
            self.env["NOTIFICATION_HTTP_GATEWAY_IDEMPOTENCY_SUPPORTED"] = "true"
            self.start()
        return {"eventId": event, "intermediate": before, "gateway": rows, "delivery": self.row(event)}

    def read_timeout(self):
        self.fault(kind="timeout", delayMs=1700, firstAttempts=1)
        event = self.commit(self.next_booking())
        before = self.state_is(event, "RETRY_WAIT")
        assert before["failure"] == "HttpTimeoutException", before
        self.state_is(event, "ACCEPTED")
        rows = self.assert_acceptance(event, 2)
        assert rows[0]["status"] == 0 and not rows[0]["accepted"], rows
        self.fault()
        return {"eventId": event, "intermediate": before, "gateway": rows, "delivery": self.row(event)}

    def broker_restart(self):
        self.stop()
        self.env["SPRING_RABBITMQ_LISTENER_SIMPLE_AUTO_STARTUP"] = "false"
        self.start()
        booking = self.next_booking()
        event = self.commit(booking)
        until(lambda: self.outbox(booking), lambda row: row["status"] == "PUBLISHED")
        before = self.broker(".email", peek=True)
        assert before["count"] == 1 and before["first"]["eventId"] == event and not self.row(event), before
        command = ["ssh", "imticket", "docker restart imticket-notify-p4-rabbitmq"]
        restart = subprocess.check_output(command, text=True, timeout=40).strip()
        assert restart == "imticket-notify-p4-rabbitmq", restart
        def queue_after_start():
            try:
                return self.broker(".email", peek=True)
            except subprocess.CalledProcessError:
                return None
        after = until(queue_after_start, seconds=50)
        assert after == before, (before, after)
        self.stop()
        del self.env["SPRING_RABBITMQ_LISTENER_SIMPLE_AUTO_STARTUP"]
        self.start()
        self.state_is(event, "ACCEPTED")
        return {"eventId": event, "container": restart, "queueBefore": before, "queueAfter": after,
                "gateway": self.assert_acceptance(event, 1), "delivery": self.row(event)}

    def run_case(self, name, action):
        print(name + " started", flush=True)
        save(self.output / f"{name}.json", action())
        print(name + " verified", flush=True)

    def run(self, only_f01=False):
        self.prepare()
        if only_f01:
            self.run_case("f01-503-dlq-recheck", lambda: self.lasting_503(require_empty_dlq=True))
            return
        if self.baseline:
            self.run_case("before-provider-old", lambda: self.crash_case(
                "barrier-old", "gateway.HttpEmailGateway", "send", "PROCESSING", 0, 0))
            return
        try:
            urlopen(probe.BASE + "/error", timeout=5)
        except HTTPError as error:
            assert error.code == 403
            save(self.output / "direct-error.json", {"unauthenticatedDirectErrorStatus": error.code})
        else:
            raise AssertionError("Direct unauthenticated /error unexpectedly allowed")
        self.run_case("f04-before-provider", lambda: self.crash_case(
            "barrier-f04", "gateway.HttpEmailGateway", "send", "PROCESSING", 0, 1))
        self.run_case("f05-after-provider", lambda: self.crash_case(
            "barrier-f05-provider", "service.DeliveryTransactions", "markProviderAccepted", "PROCESSING", 1, 2))
        self.run_case("f06-response-lost", lambda: self.response_loss(True))
        self.run_case("f05-before-ack", lambda: self.crash_case(
            "barrier-f05-ack", "consumer.EmailConsumer", "acknowledge", "ACCEPTED", 1, 1))
        self.run_case("f03-f08-dlq-replay", self.permanent_and_replay)
        self.run_case("f01-503", self.lasting_503)
        self.run_case("f02-429", self.retry_after)
        self.run_case("timeout", self.read_timeout)
        self.fault(status=429, retryAfter=10, firstAttempts=1)
        self.run_case("f07-retry-persisted", lambda: self.crash_case(
            "barrier-f07", "consumer.EmailConsumer", "acknowledge", "RETRY_WAIT", 1, 2))
        self.fault()
        self.run_case("f06-non-idempotent", lambda: self.response_loss(False))
        self.run_case("f09-broker-restart", self.broker_restart)
        run_slo(self)


if __name__ == "__main__":
    directory = Path(sys.argv[1]).resolve(strict=True)
    if not re.fullmatch(r"imticket-outbox-local\.[A-Za-z0-9]{8}", directory.name):
        raise SystemExit("Use the dedicated P3/P4 lab directory")
    options = sys.argv[2:]
    if options not in ([], ["--baseline"], ["--only-f01"]):
        raise SystemExit("Use no option, --baseline, or --only-f01")
    test = DeliveryLab(directory, baseline=options == ["--baseline"])
    try:
        test.run(only_f01=options == ["--only-f01"])
    finally:
        test.close()
