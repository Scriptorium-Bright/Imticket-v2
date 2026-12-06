#!/usr/bin/env python3
"""Run P5 against disposable MySQL, RabbitMQ and two local HTTP provider processes."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
P3 = HERE.parent / "p3"
P4 = HERE.parent / "p4"
sys.path.insert(0, str(P3))
spec = importlib.util.spec_from_file_location("outbox_probe", P3 / "verify-outbox.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
save, load, until = probe.save, probe.load, probe.until
BASE = probe.BASE
ENDPOINT = "/api/notifications"


class Lab(probe.Lab):
    def __init__(self, directory, remaining=False):
        super().__init__(directory)
        self.remaining = remaining
        self.output = directory / ("p5-remaining" if remaining else "p5")
        self.output.mkdir()
        self.gateway_log = self.output / "email.jsonl"
        self.sms_log = self.output / "sms.jsonl"
        self.email_fault = self.output / "email-fault.json"
        self.sms_fault = self.output / "sms-fault.json"
        self.sms = None
        self.amqp_classpath = self.libraries()
        self.env.update(NOTIFICATION_EMAIL_TEST_RECIPIENT_ENABLED="false",
                        NOTIFICATION_SMS_GATEWAY="http",
                        NOTIFICATION_SMS_HTTP_GATEWAY_URL="http://127.0.0.1:18182/send",
                        NOTIFICATION_SMS_HTTP_GATEWAY_TIMEOUT_MS="1000",
                        NOTIFICATION_SMS_HTTP_GATEWAY_IDEMPOTENCY_SUPPORTED="true",
                        NOTIFICATION_HTTP_GATEWAY_IDEMPOTENCY_SUPPORTED="true",
                        NOTIFICATION_OUTBOX_LEASE="5s",
                        NOTIFICATION_SCHEDULE_POLL_DELAY="250ms",
                        RESERVATION_EXPIRATION_FIXED_DELAY="1s")
        self.inbox_queue = self.env["NOTIFICATION_EMAIL_QUEUE"] + ".in-app"
        self.index = 0

    def libraries(self):
        files = []
        with ZipFile(next((probe.ROOT / "build/libs").glob("*-SNAPSHOT.jar"))) as archive:
            for prefix in ("amqp-client", "slf4j-api"):
                name = next(name for name in archive.namelist() if re.fullmatch(
                    "BOOT-INF/lib/" + prefix + r"-.+\.jar", name))
                target = self.output / Path(name).name
                target.write_bytes(archive.read(name))
                files.append(str(target))
        return os.pathsep.join(files)

    def fake_gateway(self, port, log, fault):
        save(fault, {})
        with log.with_suffix(".log").open("w") as trace:
            return subprocess.Popen([sys.executable, str(probe.K6 / "scripts/fake_email_gateway.py"),
                                     "--port", str(port), "--log-file", str(log), "--fault-file", str(fault)],
                                    stdout=trace, stderr=subprocess.STDOUT)

    def prepare(self):
        self.change_mode("normal")
        with (self.output / "proxy.log").open("w") as log:
            self.proxy = subprocess.Popen([sys.executable, str(P3 / "confirm-proxy.py"), str(self.mode),
                                           str(self.output / "proxy-faults.jsonl")], stdout=log,
                                          stderr=subprocess.STDOUT)
        self.gateway = self.fake_gateway(18181, self.gateway_log, self.email_fault)
        self.sms = self.fake_gateway(18182, self.sms_log, self.sms_fault)
        if self.remaining:
            assert self.outbox_columns() == ["payment_order_id\tYES", "reservation_id\tYES"]
            self.start()
        else:
            self.upgrade_mysql()
        self.new_fixture()
        self.owner = self.account()
        self.token = self.owner["accessToken"]
        self.time_id = int(self.manifest["performance_time_id"])

    def upgrade_mysql(self):
        self.mysql("CREATE DATABASE p3_outbox;", database=False)
        self.env.update(P3_APP_JAR=str(self.directory / "p4-legacy.jar"),
                        NOTIFICATION_EMAIL_TEST_RECIPIENT_ENABLED="true")
        self.start()
        self.new_fixture()
        legacy_event = self.confirm(self.next_booking())
        until(lambda: self.deliveries_legacy(legacy_event), seconds=20)
        self.stop()

        sql = (HERE / "upgrade-mysql.sql").read_text()
        old_columns = self.outbox_columns()
        self.mysql(sql)
        new_columns = self.outbox_columns()
        assert old_columns == ["payment_order_id\tNO", "reservation_id\tNO"], old_columns
        assert new_columns == ["payment_order_id\tYES", "reservation_id\tYES"], new_columns
        del self.env["P3_APP_JAR"]
        self.env["NOTIFICATION_EMAIL_TEST_RECIPIENT_ENABLED"] = "false"
        self.start()
        assert self.deliveries_legacy(legacy_event)
        save(self.output / "mysql-upgrade.json", {"before": old_columns, "after": new_columns,
                                                   "legacyEventId": legacy_event, "legacyDeliveryRetained": True})

    def outbox_columns(self):
        return self.mysql("""SELECT COLUMN_NAME,IS_NULLABLE FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='notification_outbox'
            AND COLUMN_NAME IN ('payment_order_id','reservation_id') ORDER BY COLUMN_NAME;""")

    def close(self):
        super().close()
        if self.sms and self.sms.poll() is None:
            self.sms.terminate()
            self.sms.wait(timeout=10)

    def new_fixture(self):
        self.manifest, self.seats = self.fixture()
        self.token = os.environ["TEST_ACCESS_TOKEN"]
        self.index = 0

    def account(self, organizer=False):
        login = {"username": "p5-" + secrets.token_hex(10), "password": secrets.token_urlsafe(24)}
        user = self.api("POST", "/api/auth/register", body=login)
        if organizer:
            self.mysql(f"UPDATE members SET role='ORGANIZER' WHERE id={user['memberId']};")
            user = self.api("POST", "/api/auth/login", body=login)
        return user

    def api(self, method, path, user=None, body=None):
        return probe.api_data(BASE, method, path, body=body, token=user["accessToken"] if user else None)

    def expected_error(self, code, method, path, user=None, body=None):
        try:
            self.api(method, path, user, body)
        except probe.PreparationError as error:
            assert error.http_status == code, str(error)
            return code
        raise AssertionError(f"{method} {path} unexpectedly allowed")

    def next_booking(self):
        booking = self.book(self.index)
        self.index += 1
        return booking

    def confirm(self, booking):
        assert self.verify(booking) == ["CONFIRMED", "APPLIED"]
        assert self.state(booking) == ["CONFIRMED", "APPLIED", "RESERVED"]
        return self.outbox(booking)["eventId"]

    def expired_deadline(self, booking):
        self.mysql(f"UPDATE reservation SET expired_at=DATE_SUB(UTC_TIMESTAMP(6),INTERVAL 1 SECOND) WHERE id={booking[0]};")

    def deliveries_legacy(self, event):
        return self.mysql(f"SELECT status FROM notification_delivery WHERE event_id='{event}' AND status='ACCEPTED';")

    def deliveries(self, event):
        rows = self.mysql(f"""SELECT channel,status,attempts,recipient_id
            FROM notification_delivery WHERE event_id='{event}' ORDER BY channel;""")
        return [dict(zip(("channel", "status", "attempts", "recipientKey"), line.split("\t"))) for line in rows]

    def channel_rows(self, event, expected):
        return until(lambda: self.deliveries(event),
                     lambda rows: {r["channel"]: r["status"] for r in rows} == expected, seconds=35)

    def inbox_count(self, event, count=None, member=None):
        owner = "" if member is None else f" AND member_id={member['memberId']}"
        read = lambda: int(self.mysql(f"SELECT COUNT(*) FROM notification_inbox WHERE event_id='{event}'{owner};")[0])
        if count is None:
            return read()
        return until(read, lambda observed: observed == count, seconds=40)

    def event(self, booking, event_type):
        lines = self.mysql(f"""SELECT event_id,event_payload FROM notification_outbox
            WHERE reservation_id={booking[0]} AND event_type='{event_type}';""")
        assert len(lines) == 1, lines
        return json.loads(lines[0].split("\t", 1)[1])

    def gateway_rows(self, path, event):
        if not path.exists():
            return []
        return sorted((row for line in path.read_text().splitlines()
                       if (row := json.loads(line))["eventId"] == event), key=lambda row: row["attempt"])

    def fault(self, path, spec=None):
        pending = path.with_suffix(".next")
        save(pending, spec or {})
        pending.replace(path)

    def replay(self, payload, event_class, routing_key):
        path = self.output / "replay.json"
        save(path, payload)
        subprocess.run(["java", "-cp", self.amqp_classpath, str(HERE / "PublishReplay.java"), self.prefix,
                        routing_key, event_class, str(path)], check=True, timeout=15)

    def channels(self):
        contact = {"email": "p5-test@example.test", "emailConsent": True,
                   "phoneE164": "+12025550123", "smsConsent": True}
        pending = self.api("PUT", ENDPOINT + "/contact", self.owner, contact)
        assert pending["hasEmail"] and pending["hasPhone"] and not pending["emailVerified"] and not pending["phoneVerified"]
        no_verified = self.confirm(self.next_booking())
        self.inbox_count(no_verified, 1)
        until(lambda: self.metric("notification_sms_delivery_total", "skipped")
              and self.metric("notification_email_delivery_total", "skipped"))
        assert self.deliveries(no_verified) == []
        owner_id = self.owner["memberId"]
        self.mysql(f"""UPDATE member_contact SET email_verified_at=UTC_TIMESTAMP(6),
                         phone_verified_at=UTC_TIMESTAMP(6) WHERE member_id={owner_id};""")
        accepted = []
        case = {"EMAIL": "ACCEPTED", "SMS": "ACCEPTED"}
        for _ in range(6):
            booking = self.next_booking()
            event = self.confirm(booking)
            rows = self.channel_rows(event, case)
            assert {r["recipientKey"] for r in rows} == {str(owner_id)}, rows
            self.inbox_count(event, 1)
            for path in (self.gateway_log, self.sms_log):
                assert [r["accepted"] for r in self.gateway_rows(path, event)] == [True]
            accepted.append({"eventId": event, "delivery": rows, "reservationId": booking[0]})

        example = accepted[0]
        event = example["eventId"]
        self.replay({"eventId": event, "eventType": "RESERVATION_CONFIRMED", "eventVersion": 1,
                     "reservationId": example["reservationId"], "memberId": owner_id,
                     "occurredAt": datetime.now(timezone.utc).isoformat()},
                    "ReservationConfirmedEvent", "reservation.confirmed")
        until(lambda: self.metric("notification_email_delivery_total", "duplicate")
              and self.metric("notification_sms_delivery_total", "duplicate"), seconds=15)
        assert self.inbox_count(event) == 1
        replay = self.deliveries(event)
        assert replay == example["delivery"]
        assert len(self.gateway_rows(self.gateway_log, event)) == len(self.gateway_rows(self.sms_log, event)) == 1

        self.fault(self.email_fault, {"status": 503})
        degraded = self.confirm(self.next_booking())
        state = self.channel_rows(degraded, {"EMAIL": "UNKNOWN", "SMS": "ACCEPTED"})
        self.fault(self.email_fault)
        email, sms = self.gateway_rows(self.gateway_log, degraded), self.gateway_rows(self.sms_log, degraded)
        assert [r["status"] for r in email] == [503, 503, 503] and [r["accepted"] for r in sms] == [True]
        assert sms[0]["atUnixMs"] < email[-1]["atUnixMs"], (email, sms)
        fault_tests = []
        for fault in ({"status": 429, "retryAfter": 1}, {"status": 503}, {"kind": "timeout", "delayMs": 1700},
                      {"kind": "drop-accepted"}):
            self.fault(self.sms_fault, dict(fault, firstAttempts=1))
            fault_event = self.confirm(self.next_booking())
            self.channel_rows(fault_event, case)
            attempts = self.gateway_rows(self.sms_log, fault_event)
            assert len(attempts) == 2 and sum(r["accepted"] for r in attempts) == 1, attempts
            if fault.get("status") == 429:
                assert attempts[-1]["atUnixMs"] - attempts[0]["atUnixMs"] >= 1000
            self.fault(self.sms_fault)
            fault_tests.append({"eventId": fault_event, "fault": fault, "sms": attempts})

        changed = self.api("PUT", ENDPOINT + "/contact", self.owner, dict(contact, phoneE164="+12025550124"))
        assert changed["emailVerified"] and not changed["phoneVerified"], changed
        return {"unverified": {"eventId": no_verified, "deliveryCount": 0}, "normal": accepted,
                "replay": {"eventId": event, "delivery": replay, "gatewayRequestsPerChannel": 1, "inboxCount": 1},
                "emailOutage": {"eventId": degraded, "delivery": state, "email": email, "sms": sms},
                "smsFaults": fault_tests, "changedContactVerificationReset": True}

    def inbox_api(self):
        other = self.account()
        first = self.api("GET", ENDPOINT + "?size=2", self.owner)
        assert len(first["items"]) == 2 and first["nextCursor"], first
        next_page = self.api("GET", ENDPOINT + "?size=2&cursor=" + str(first["nextCursor"]), self.owner)
        assert len(next_page["items"]) == 2
        assert {r["id"] for r in first["items"]}.isdisjoint(r["id"] for r in next_page["items"])
        target = first["items"][0]["id"]
        path = ENDPOINT + f"/{target}/read"
        denied = self.expected_error(404, "PATCH", path, other)
        assert self.api("GET", ENDPOINT, other)["items"] == []
        assert self.expected_error(403, "GET", ENDPOINT) == 403
        unread = self.api("GET", ENDPOINT + "/unread-count", self.owner)["count"]
        self.api("PATCH", path, self.owner)
        self.api("PATCH", path, self.owner)
        after = self.api("GET", ENDPOINT + "/unread-count", self.owner)["count"]
        assert after == unread - 1
        return {"page1": [r["id"] for r in first["items"]], "page2": [r["id"] for r in next_page["items"]],
                "unreadBefore": unread, "unreadAfterTwoReads": after, "otherMemberStatus": denied}

    def path(self, tail):
        return f"{ENDPOINT}/performance-times/{self.time_id}/{tail}"

    def subscription(self, user, method, kind):
        self.api(method, self.path("subscriptions/" + kind), user)

    def expiry_and_seats(self):
        watcher = self.account()
        non_subscriber = self.account()
        self.subscription(watcher, "PUT", "SEATS_RELEASED")
        first = self.next_booking()
        self.expired_deadline(first)
        until(lambda: self.state(first), lambda s: s == ["EXPIRED", "READY", "AVAILABLE"])
        released = self.event(first, "SEATS_RELEASED")
        expiry = self.event(first, "RESERVATION_EXPIRED")
        self.inbox_count(released["eventId"], 1, watcher)
        self.inbox_count(expiry["eventId"], 1, self.owner)
        assert self.inbox_count(released["eventId"], member=non_subscriber) == 0
        self.replay(released, "InAppEvent", "notification.in-app")
        self.stop()
        self.env.update(RESERVATION_EXPIRATION_SCHEDULER_ENABLED="false",
                        SPRING_RABBITMQ_LISTENER_SIMPLE_AUTO_STARTUP="false")
        self.start()
        self.subscription(non_subscriber, "PUT", "SEATS_RELEASED")

        second = self.next_booking()
        self.expired_deadline(second)
        assert self.verify(second) == ["EXPIRED", "REFUND_PENDING"]
        released_second = self.event(second, "SEATS_RELEASED")
        refund = self.event(second, "REFUND_PENDING")
        self.subscription(watcher, "DELETE", "SEATS_RELEASED")

        third_index = self.index
        third = self.next_booking()
        self.expired_deadline(third)
        assert self.verify(third) == ["EXPIRED", "REFUND_PENDING"]
        released_third = self.event(third, "SEATS_RELEASED")
        reselection = self.book(third_index)
        assert reselection[3] == third[3] and self.state(reselection)[-1] == "LOCKED"
        self.stop()
        del self.env["SPRING_RABBITMQ_LISTENER_SIMPLE_AUTO_STARTUP"]
        self.start()
        self.inbox_count(released_second["eventId"], 1, non_subscriber)
        self.inbox_count(refund["eventId"], 1, self.owner)
        until(lambda: self.queue_depth() == 0, seconds=20)
        assert self.inbox_count(released["eventId"]) == 1
        assert self.inbox_count(released_second["eventId"], member=watcher) == 0
        assert self.inbox_count(released_third["eventId"]) == 0
        return {"scheduledExpiry": {"reservationState": self.state(first), "event": released["eventId"],
                                   "subscribedInbox": 1, "unsubscribedInbox": 0, "afterReplay": 1},
                "latePayment": {"reservationState": self.state(second), "refundInbox": 1,
                                "unsubscribedBeforeConsume": 0, "activeSubscriber": 1},
                "returnedThenLocked": {"event": released_third["eventId"], "inboxCount": 0}}

    def queue_depth(self):
        result = subprocess.check_output(["java", "-cp", self.amqp_classpath, str(P4 / "BrokerProbe.java"),
                                          self.inbox_queue], text=True, timeout=10)
        return int(result.strip())

    def opening(self, organizer, seconds):
        opens = (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()
        self.api("PUT", self.path("sale-opening"), organizer, {"saleOpensAt": opens})
        return opens

    def sale_jobs(self):
        return [json.loads(row) for row in self.mysql(f"""
            SELECT event_payload FROM notification_outbox WHERE event_type='SALE_OPENING'
            AND JSON_EXTRACT(event_payload,'$.performanceTimeId')={self.time_id} ORDER BY occurred_at,event_id;""")]

    @contextmanager
    def barrier(self):
        directory = self.output / "schedule-crash"
        directory.mkdir()
        with (directory / "debugger.log").open("w") as log:
            process = subprocess.Popen(["java", "--add-modules", "jdk.jdi", str(P3 / "CommitBarrier.java"),
                                        str(directory), "org.example.ticket.notification.publisher.NotificationPublisher",
                                        "publish"], stdout=log, stderr=subprocess.STDOUT)
            try:
                until(lambda: (directory / "barrier.ready").is_file() or process.poll() is not None)
                assert process.poll() is None, (directory / "debugger.log").read_text()
                yield directory / "barrier.json"
            finally:
                if process.poll() is None:
                    process.terminate()
                process.wait(timeout=10)

    def sale(self):
        organizer = self.account(organizer=True)
        denied = self.expected_error(403, "PUT", self.path("sale-opening"), self.owner,
                                     {"saleOpensAt": (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()})
        staying = self.account()
        leaving = self.account()
        self.opening(organizer, 90_000)
        for minutes in (10, 60, 1440):
            self.subscription(staying, "PUT", f"SALE_OPENING?leadMinutes={minutes}")
        offset_rows = self.mysql(f"""SELECT lead_minutes,TIMESTAMPDIFF(MINUTE,due_at,sale_opens_at)
            FROM notification_schedule WHERE member_id={staying['memberId']} ORDER BY lead_minutes;""")
        assert offset_rows == ["10\t10", "60\t60", "1440\t1440"], offset_rows
        for minutes in (10, 60, 1440):
            self.subscription(staying, "DELETE", f"SALE_OPENING?leadMinutes={minutes}")
        self.stop()
        self.env["SPRING_RABBITMQ_LISTENER_SIMPLE_AUTO_STARTUP"] = "false"
        self.start()
        previous = self.opening(organizer, 5)
        for user in (staying, leaving):
            self.subscription(user, "PUT", "SALE_OPENING")
        old_jobs = until(self.sale_jobs, lambda rows: len(rows) == 2, seconds=20)
        until(lambda: self.queue_depth() == 2)
        updated = self.opening(organizer, 21)
        self.subscription(leaving, "DELETE", "SALE_OPENING")
        self.stop()
        del self.env["SPRING_RABBITMQ_LISTENER_SIMPLE_AUTO_STARTUP"]
        self.start()
        until(lambda: self.queue_depth() == 0)
        assert all(self.inbox_count(job["eventId"]) == 0 for job in old_jobs)
        with self.barrier() as marker:
            until(marker.is_file, seconds=45)
            point = load(marker)
            new_jobs = [job for job in self.sale_jobs() if job not in old_jobs]
            assert len(new_jobs) == 1 and new_jobs[0]["eventId"] == point["eventId"], new_jobs
            event = point["eventId"]
            assert self.mysql(f"SELECT status FROM notification_outbox WHERE event_id='{event}';") == ["PROCESSING"]
            assert self.mysql(f"SELECT COUNT(*) FROM notification_schedule WHERE event_id='{event}' AND due_at IS NULL;") == ["1"]
            self.stop(force=True)
            assert self.app.returncode == -9
        self.start()
        self.inbox_count(event, 1, staying)
        assert self.inbox_count(event, member=leaving) == 0
        publish_attempts = int(until(lambda: self.mysql(
            f"SELECT attempts FROM notification_outbox WHERE event_id='{event}' AND status='PUBLISHED';"))[0])
        assert publish_attempts >= 2
        self.replay(new_jobs[0], "InAppEvent", "notification.in-app")
        until(lambda: self.queue_depth() == 0)
        assert self.inbox_count(event) == 1 and len(self.sale_jobs()) == 3
        return {"organizerRoleRequiredHttpStatus": denied, "verifiedLeadMinutes": [10, 60, 1440],
                "previousSaleOpensAt": previous, "updatedSaleOpensAt": updated,
                "oldJobs": [j["eventId"] for j in old_jobs], "staleInboxCount": 0,
                "unsubscribedInboxCount": 0, "newEventId": event, "killSignal": 9,
                "publishedAfterRestartAttempts": publish_attempts, "newInboxCountAfterReplay": 1,
                "newOutboxRows": 1}

    def counters(self):
        return {name: int(value) for row in self.mysql("""SHOW GLOBAL STATUS WHERE Variable_name IN
            ('Com_select','Com_insert','Com_update','Innodb_rows_read');""") for name, value in [row.split("\t")]}

    def fanout(self, size):
        self.new_fixture()
        self.time_id = int(self.manifest["performance_time_id"])
        cohort = "p5-fanout-" + secrets.token_hex(6) + "-"
        for first in range(0, size, 500):
            members = ",".join(f"('{cohort}{i}','fixture-disabled','MEMBER')" for i in range(first, min(first + 500, size)))
            self.mysql("INSERT INTO members(username,password_hash,role) VALUES " + members + ";")
        self.mysql(f"""INSERT INTO notification_subscription(member_id,performance_time_id,type,lead_minutes,
            active,generation,activated_at) SELECT id,{self.time_id},'SEATS_RELEASED',0,1,1,UTC_TIMESTAMP(6)
            FROM members WHERE username LIKE '{cohort}%';""")
        booking = self.next_booking()
        self.expired_deadline(booking)
        before = self.counters()
        queue_before = self.queue_depth()
        start = time.monotonic()
        assert self.verify(booking) == ["EXPIRED", "REFUND_PENDING"]
        event = self.event(booking, "SEATS_RELEASED")
        self.inbox_count(event["eventId"], size)
        completion = time.monotonic()
        after = self.counters()
        elapsed_ms = float(self.mysql(f"""SELECT TIMESTAMPDIFF(MICROSECOND,o.occurred_at,MAX(n.created_at))/1000
            FROM notification_outbox o JOIN notification_inbox n ON n.event_id=o.event_id
            WHERE o.event_id='{event["eventId"]}' GROUP BY o.occurred_at;""")[0])
        return {"subscribers": size, "inboxRows": size, "eventId": event["eventId"],
                "elapsedEventToLastInsertMs": elapsed_ms, "elapsedObservedMs": 1000 * (completion - start),
                "databaseGlobalCounterDelta": {key: after[key] - value for key, value in before.items()},
                "queueReadyBefore": queue_before, "queueReadyAfter": self.queue_depth(),
                "publishedSeatEventEnvelopes": 1}

    def run_case(self, name, function):
        print(name + " started", flush=True)
        save(self.output / (name + ".json"), function())
        print(name + " verified", flush=True)

    def run(self):
        self.prepare()
        if self.remaining:
            for _ in range(4):
                self.inbox_count(self.confirm(self.next_booking()), 1)
        else:
            self.run_case("channels", self.channels)
        self.run_case("inbox-api", self.inbox_api)
        self.env["RESERVATION_EXPIRATION_SCHEDULER_ENABLED"] = "true"
        self.stop()
        self.start()
        self.run_case("seat-release", self.expiry_and_seats)
        self.run_case("sale-opening", self.sale)
        for size in (1000, 10000):
            self.run_case(f"fanout-{size}", lambda: self.fanout(size))


if __name__ == "__main__":
    directory = Path(sys.argv[1]).resolve(strict=True)
    if not re.fullmatch(r"imticket-outbox-local\.[A-Za-z0-9]{8}", directory.name):
        raise SystemExit("Use a disposable P5 lab directory")
    options = sys.argv[2:]
    if options not in ([], ["--remaining"]):
        raise SystemExit("Use no option or --remaining")
    test = Lab(directory, remaining=options == ["--remaining"])
    try:
        test.run()
    finally:
        test.close()
