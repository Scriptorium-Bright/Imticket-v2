"""F02: abandon a reservation response, then replay its idempotency key."""

import argparse
import http.client
import importlib
import json
import os
import socket
import socketserver
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))
from common import result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import PreparationError, api_data, queue_preflight, token_pool_from_env
from test_accounts import prepare_accounts


def query(sql, marker):
    output = execute_sql(sql + f"\nSELECT '{marker}';\n", marker, timeout=20)
    return json.loads(output.splitlines()[0])


def booking_state(member_id, key, seat_id):
    return query(f"""
SELECT JSON_OBJECT('idempotency_rows', COUNT(DISTINCT ri.id),
 'idempotency_status', COALESCE(MAX(ri.status), 'MISSING'),
 'reservation_id', MAX(ri.reservation_id),
 'reservation_status', COALESCE(MAX(r.reservation_status), 'MISSING'),
 'seat_status', COALESCE(MAX(s.seat_status), 'MISSING'),
 'seat_links', COUNT(DISTINCT rs.id))
FROM reservation_idempotency ri
LEFT JOIN reservation r ON r.id=ri.reservation_id
LEFT JOIN reserved_seat rs ON rs.reservation_id=r.id AND rs.seat_id={int(seat_id)}
LEFT JOIN seat s ON s.id=rs.seat_id
WHERE ri.member_id={int(member_id)} AND ri.idempotency_key='{key}';
""", "F02_BOOKING")


def wait_committed_booking(member_id, key, seat_id, timeout=15):
    deadline = time.monotonic() + timeout
    observations = []
    while time.monotonic() < deadline:
        state = booking_state(member_id, key, seat_id)
        status = state["idempotency_status"]
        observations.append({"observed_at": result_now(), "status": status,
                             "reservation_status": state["reservation_status"]})
        if status in {"SUCCEEDED", "FAILED"}:
            return state, observations
        time.sleep(0.25)
    return booking_state(member_id, key, seat_id), observations


def response_drop_proxy(base):
    upstream = urlsplit(base)
    if upstream.scheme != "http" or not upstream.hostname:
        raise ValueError("F02 requires the isolated lab HTTP BASE_URL")

    class Handler(__import__("http.server", fromlist=["BaseHTTPRequestHandler"]).BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            headers = {name: value for name, value in self.headers.items()
                       if name.lower() not in {"host", "connection", "proxy-connection"}}
            connection = http.client.HTTPConnection(upstream.hostname, upstream.port or 80, timeout=30)
            try:
                connection.request("POST", self.path, body=body, headers=headers)
                response = connection.getresponse()
                response_body = response.read()
                self.server.result.update({"upstream_status": response.status,
                    "upstream_response_bytes": len(response_body),
                    "upstream_response_received_at": result_now(),
                    "response_forwarded_to_client": False})
            except Exception as error:
                self.server.result["upstream_error"] = {"type": type(error).__name__, "message": str(error)}
            finally:
                connection.close()
                self.server.completed.set()
                # The proxy has the complete upstream response and drops it here.
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                self.connection.close()

        def log_message(self, _format, *_args):
            return

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

        def __init__(self):
            super().__init__(("127.0.0.1", 0), Handler)
            self.result = {"response_forwarded_to_client": False}
            self.completed = threading.Event()

    server = Server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def abandon_response(proxy_port, token, time_id, seat_id, key):
    path = "/api/reservations/pre-reserve"
    payload = json.dumps({"performanceTimeId": time_id, "seatIds": [seat_id]}).encode("utf-8")
    connection = http.client.HTTPConnection("127.0.0.1", proxy_port, timeout=10)
    try:
        connection.putrequest("POST", path)
        connection.putheader("Authorization", "Bearer " + token)
        connection.putheader("Accept", "application/json")
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Content-Length", str(len(payload)))
        connection.putheader("Connection", "close")
        connection.putheader("X-Queue-Performance-Time", str(time_id))
        connection.putheader("Idempotency-Key", key)
        connection.endheaders(payload)
        sent_at = result_now()
    finally:
        # Deliberately do not call getresponse(): client drops the response.
        connection.close()
    return {"body_sent_at": sent_at, "client_response_read": False,
            "client_closed_connection_before_reading_response": True,
            "payload_bytes": len(payload)}


def reserve(base, token, time_id, seat_id, key):
    result = {}

    def post():
        result.update(api_data(base, "POST", "/api/reservations/pre-reserve",
            {"performanceTimeId": time_id, "seatIds": [seat_id]}, token,
            extra_headers={"X-Queue-Performance-Time": str(time_id), "Idempotency-Key": key}, timeout=15))

    queue_preflight(base, time_id, token, timeout=20, verify_admitted=post)
    return result


def read_map(base, token, time_id, seat_id):
    result = {}

    def get():
        rows = api_data(base, "GET", f"/api/seats/{time_id}", token=token,
            extra_headers={"X-Queue-Performance-Time": str(time_id)}, timeout=20)
        row = next((value for value in rows if int(value["id"]) == int(seat_id)), None)
        if row is None:
            raise ValueError("Probe seat is missing from seat map")
        result["status"] = row["status"]

    queue_preflight(base, time_id, token, timeout=20, verify_admitted=get)
    return result["status"]


def wait_projection_drain(seat_id, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pending = int(execute_sql(f"SELECT COUNT(*) FROM seat_projection_job "
            f"WHERE FIND_IN_SET('{int(seat_id)}', seat_ids)>0; SELECT 'F02_DRAIN';",
            "F02_DRAIN", timeout=10).splitlines()[0])
        if pending == 0:
            return {"pending": 0, "observed_at": result_now()}
        time.sleep(0.25)
    raise TimeoutError("Projection job for the booking did not drain")


def probe(output, repeat):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (output / "result.json").exists():
        raise FileExistsError(f"Refusing to overwrite evidence: {output}")
    os.chmod(output, 0o700)
    base, mode = os.environ["BASE_URL"], os.environ["SEAT_CACHE_MODE"]
    account_file = output / "f02-accounts.local.json"
    token_file = fixture_path = None
    report = {"schema_version": 1, "fault": "F02_client_response_loss_idempotent_replay",
        "project": "imticket-seat-cache", "mode": mode,
        "isolation": os.environ.get("SEAT_CACHE_ISOLATION"), "repeat": repeat,
        "started_at": result_now(), "stages": {}, "attempts": []}

    def save():
        write_json(output / "result.json", report)

    try:
        if mode in {"WRITE_BACK", "COALESCING"}:
            pending = int(execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'F02_EMPTY';",
                "F02_EMPTY", timeout=10).splitlines()[0])
            if pending:
                raise RuntimeError(f"Refusing F02 with {pending} pending projection jobs")
        _, token_file = prepare_accounts(base, 1, 1, account_file)
        os.environ["TEST_TOKENS_FILE"] = str(token_file)
        os.environ.pop("TEST_ACCESS_TOKEN", None)
        os.environ["K6_QUEUE_ENABLED"] = "true"
        account = token_pool_from_env()[0]
        token, member_id = account["accessToken"], int(account["memberId"])
        fixture = importlib.import_module("prepare-fixture")
        fixture_path = fixture.prepare("seat-cache-fault",
            ROOT / "experiments/cache-fault-tolerance/workloads/fault-fixture-template.json", 30,
            output / "fixture.env.sh")
        manifest = json.loads(Path(fixture_path).read_text())
        time_id = int(manifest["performance_time_id"])
        seats = [int(row["id"]) for row in json.loads(
            (Path(fixture_path).parent / "initial-seats.json").read_text())]
        report["identity"] = {"fixture_manifest": str(fixture_path), "member_id": member_id,
            "performance_time_id": time_id, "available_seat_count": len(seats)}

        qualified = None
        for attempt_no, seat_id in enumerate(seats[:5], start=1):
            key = f"reserve-f02-{os.environ.get('F02_RUN_TAG', 'probe')}-{repeat}-{attempt_no}"
            attempt = {"attempt": attempt_no, "seat_id": seat_id, "idempotency_key": key,
                       "started_at": result_now()}

            def send_without_reading():
                server, thread = response_drop_proxy(base)
                try:
                    attempt["client"] = abandon_response(server.server_address[1], token, time_id, seat_id, key)
                    if not server.completed.wait(35):
                        raise TimeoutError("Response-drop proxy did not receive the upstream response")
                    attempt["proxy"] = dict(server.result)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=2)

            try:
                queue_preflight(base, time_id, token, timeout=20, verify_admitted=send_without_reading)
            except PreparationError as error:
                attempt["queue_or_send_error"] = {"type": type(error).__name__,
                    "http_status": error.http_status, "message": str(error)}
                report["attempts"].append(attempt)
                save()
                continue
            state, observations = wait_committed_booking(member_id, key, seat_id)
            attempt["database_observations"] = observations
            attempt["database_after_wait"] = state
            attempt["qualified_as_committed_response_loss"] = (
                state["idempotency_rows"] == 1 and state["idempotency_status"] == "SUCCEEDED"
                and state["reservation_id"] is not None
                and state["reservation_status"] == "PENDING_PAYMENT"
                and state["seat_status"] == "LOCKED" and state["seat_links"] == 1
                and attempt.get("client", {}).get("client_response_read") is False
                and attempt.get("proxy", {}).get("upstream_status") == 200
                and attempt.get("proxy", {}).get("upstream_response_bytes", 0) > 0
                and attempt.get("proxy", {}).get("response_forwarded_to_client") is False)
            report["attempts"].append(attempt)
            save()
            if attempt["qualified_as_committed_response_loss"]:
                qualified = (attempt_no, seat_id, key, state)
                break

        if qualified is None:
            raise RuntimeError("No disconnect request was proven committed; F02 is inconclusive")
        attempt_no, seat_id, key, committed = qualified
        report["stages"]["response_lost_commit"] = {"attempt": attempt_no,
            "client_did_not_read_response": True,
            "proxy": report["attempts"][attempt_no - 1].get("proxy"), "database": committed}
        first_replay = reserve(base, token, time_id, seat_id, key)
        second_replay = reserve(base, token, time_id, seat_id, key)
        drain = {"pending": 0, "observed_at": result_now()}
        if mode in {"WRITE_BACK", "COALESCING"}:
            drain = wait_projection_drain(seat_id)
        final = booking_state(member_id, key, seat_id)
        map_status = read_map(base, token, time_id, seat_id)
        expected_id = int(committed["reservation_id"])
        report["stages"]["same_key_replay"] = {"first_reservation_id": int(first_replay["id"]),
            "second_reservation_id": int(second_replay["id"]), "database": final,
            "seat_map_status": map_status, "projection_drain": drain}
        report["verdict"] = {
            "request_body_sent_without_reading_response": (
                report["attempts"][attempt_no - 1].get("client", {}).get("client_response_read") is False
                and report["attempts"][attempt_no - 1].get("proxy", {}).get("upstream_status") == 200
                and report["attempts"][attempt_no - 1].get("proxy", {}).get("response_forwarded_to_client") is False),
            "disconnect_request_committed_once": final["idempotency_rows"] == 1
                and final["idempotency_status"] == "SUCCEEDED"
                and final["reservation_id"] == expected_id and final["seat_links"] == 1,
            "same_key_replay_returned_original_reservation": int(first_replay["id"]) == expected_id
                and int(second_replay["id"]) == expected_id,
            "reservation_and_seat_ledger_match": final["reservation_status"] == "PENDING_PAYMENT"
                and final["seat_status"] == "LOCKED" and map_status == "LOCKED",
            "projection_job_drained": drain["pending"] == 0,
        }
        save()
        if not all(report["verdict"].values()):
            raise RuntimeError(f"F02 assertions failed: {report['verdict']}")
        clean_fixture(fixture_path, "delete")
        report["fixture_cleanup"] = "deleted-after-verified-replay"
        report["finished_at"] = result_now()
        save()
        return 0
    except Exception as error:
        report["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
        report["fixture_cleanup"] = "retained-for-investigation"
        report["finished_at"] = result_now()
        save()
        raise
    finally:
        for path in (token_file, account_file, account_file.with_suffix(account_file.suffix + ".lock")):
            if path:
                Path(path).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", required=True, type=int)
    args = parser.parse_args()
    probe(args.output, args.repeat)


if __name__ == "__main__":
    main()
