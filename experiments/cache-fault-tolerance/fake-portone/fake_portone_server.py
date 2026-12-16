#!/usr/bin/env python3
"""Stateful, volume-backed PortOne-shaped provider for isolated F10 probes."""

import argparse
import json
import os
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

DATA = Path(os.environ.get("FAKE_PORTONE_DATA_DIR", "/data"))
PAYMENTS = DATA / "payments"
AUDIT = DATA / "audit.jsonl"
ADMIN_TOKEN = os.environ.get("FAKE_PORTONE_ADMIN_TOKEN", "")
API_SECRET = os.environ.get("FAKE_PORTONE_API_SECRET", "")
LOCK = threading.RLock()
RELEASES = {}
ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,120}$")


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def payment_path(payment_id):
    if not ID_RE.fullmatch(payment_id):
        raise ValueError("invalid payment ID")
    return PAYMENTS / f"{payment_id}.json"


def write_state(payment_id, state):
    path = payment_path(payment_id)
    temporary = path.with_suffix(".tmp")
    payload = json.dumps(state, sort_keys=True, separators=(",", ":")).encode()
    with temporary.open("wb") as output:
        output.write(payload)
        output.flush()
        os.fsync(output.fileno())
    os.replace(temporary, path)
    directory = os.open(str(path.parent), os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def read_state(payment_id):
    return json.loads(payment_path(payment_id).read_text())


def audit(payment_id, event, **fields):
    record = {"at": timestamp(), "payment_id": payment_id, "event": event, **fields}
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT.open("a", encoding="utf-8") as output:
        output.write(json.dumps(record, sort_keys=True) + "\n")
        output.flush()
        os.fsync(output.fileno())


def audit_for(payment_id):
    if not AUDIT.exists():
        return []
    return [json.loads(line) for line in AUDIT.read_text().splitlines() if line
            and json.loads(line).get("payment_id") == payment_id]


class Handler(BaseHTTPRequestHandler):
    server_version = "F10FakePortOne/1"

    def log_message(self, _format, *_args):
        return

    def send_json(self, status, payload):
        body = json.dumps(payload, separators=(",", ":")).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return False
        return True

    def body_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length < 1 or length > 16384:
            raise ValueError("invalid request body length")
        return json.loads(self.rfile.read(length))

    def admin_authorized(self):
        return bool(ADMIN_TOKEN) and self.headers.get("Authorization") == f"Bearer {ADMIN_TOKEN}"

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path == "/health":
            return self.send_json(200, {"status": "ok"})
        if parsed.path.startswith("/__lab/audit/"):
            if not self.admin_authorized():
                return self.send_json(401, {"error": "unauthorized"})
            payment_id = unquote(parsed.path.rsplit("/", 1)[-1])
            try:
                return self.send_json(200, {"events": audit_for(payment_id)})
            except ValueError:
                return self.send_json(400, {"error": "invalid payment ID"})
        if parsed.path.startswith("/__lab/state/"):
            if not self.admin_authorized():
                return self.send_json(401, {"error": "unauthorized"})
            payment_id = unquote(parsed.path.rsplit("/", 1)[-1])
            try:
                return self.send_json(200, read_state(payment_id))
            except FileNotFoundError:
                return self.send_json(404, {"error": "payment not found"})
            except ValueError:
                return self.send_json(400, {"error": "invalid payment ID"})

        prefix = "/payments/"
        if not parsed.path.startswith(prefix):
            return self.send_json(404, {"error": "not found"})
        if not API_SECRET or self.headers.get("Authorization") != f"PortOne {API_SECRET}":
            return self.send_json(401, {"error": "unauthorized"})
        payment_id = unquote(parsed.path[len(prefix):])
        try:
            with LOCK:
                state = read_state(payment_id)
                audit(payment_id, "lookup_started", status=state["status"])
                block_first = bool(state.get("block_first_lookup"))
                if block_first:
                    state["block_first_lookup"] = False
                    write_state(payment_id, state)
                    release = RELEASES.setdefault(payment_id, threading.Event())
                    audit(payment_id, "lookup_blocked")
                else:
                    release = None
        except FileNotFoundError:
            return self.send_json(404, {"error": "payment not found"})
        except ValueError:
            return self.send_json(400, {"error": "invalid payment ID"})

        if release is not None:
            was_released = release.wait(timeout=90)
            audit(payment_id, "lookup_released" if was_released else "lookup_block_timeout")
        response = {
            "id": state["id"], "status": state["status"],
            "transactionId": state["transaction_id"],
            "amount": {"total": state["amount"]}, "currency": state["currency"],
            "paidAt": state["paid_at"],
        }
        delivered = self.send_json(200, response)
        audit(payment_id, "provider_response_written" if delivered else "provider_response_peer_gone",
              status=state["status"])

    def do_POST(self):
        if not self.admin_authorized():
            return self.send_json(401, {"error": "unauthorized"})
        parsed = urlsplit(self.path)
        if parsed.path == "/__lab/seed":
            try:
                request = self.body_json()
                payment_id = str(request["id"])
                if not ID_RE.fullmatch(payment_id):
                    raise ValueError("invalid payment ID")
                state = {
                    "id": payment_id,
                    "status": request.get("status", "PAID"),
                    "transaction_id": str(request["transaction_id"]),
                    "amount": int(request["amount"]),
                    "currency": str(request.get("currency", "KRW")),
                    "paid_at": request.get("paid_at", timestamp()),
                    "block_first_lookup": bool(request.get("block_first_lookup", False)),
                }
                if state["status"] != "PAID" or state["amount"] <= 0:
                    raise ValueError("only a positive PAID fixture is supported")
                with LOCK:
                    write_state(payment_id, state)
                audit(payment_id, "approval_seeded", amount=state["amount"], currency=state["currency"])
                return self.send_json(201, {"stored": True, "id": payment_id})
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
                return self.send_json(400, {"error": str(error)})
        if parsed.path.startswith("/__lab/release/"):
            payment_id = unquote(parsed.path.rsplit("/", 1)[-1])
            try:
                payment_path(payment_id)
            except ValueError:
                return self.send_json(400, {"error": "invalid payment ID"})
            event = RELEASES.setdefault(payment_id, threading.Event())
            event.set()
            audit(payment_id, "release_requested")
            return self.send_json(200, {"released": True, "id": payment_id})
        return self.send_json(404, {"error": "not found"})


def serve():
    PAYMENTS.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("0.0.0.0", 8080), Handler)
    server.daemon_threads = True
    server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["serve"])
    parser.parse_args()
    serve()


if __name__ == "__main__":
    main()
