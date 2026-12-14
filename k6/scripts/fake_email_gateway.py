#!/usr/bin/env python3
"""Independent fake HTTP email gateway for notification load experiments."""
from __future__ import annotations

import argparse
import json
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


class State:
    def __init__(self, delay_ms: int, log_path: str | None, fault_file: str | None = None) -> None:
        self.delay_seconds = delay_ms / 1000
        self.log_path = log_path
        self.lock = threading.Lock()
        self.requests = 0
        self.requested_ids: list[str] = []
        self.accepted: dict[str, float] = {}
        self.attempts: dict[str, int] = {}
        self.fault_file = Path(fault_file) if fault_file else None
        self.duplicates = 0
        self.duplicate_ids: list[str] = []

    def write_log(self, row: dict[str, object]) -> None:
        if not self.log_path:
            return
        with self.lock, open(self.log_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    def fault(self, attempt: int) -> dict:
        if not self.fault_file or not self.fault_file.is_file():
            return {}
        settings = json.loads(self.fault_file.read_text())
        return settings if attempt <= settings.get("firstAttempts", attempt) else {}


class Handler(BaseHTTPRequestHandler):
    state: State
    protocol_version = "HTTP/1.1"
    # Send the short response headers and body together on persistent connections.
    wbufsize = 8192

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self.respond(200, {"healthy": True})
            return
        if parsed.path == "/metrics":
            prefix = parse_qs(parsed.query).get("prefix", [""])[0]
            with self.state.lock:
                event_ids = [event_id for event_id in self.state.accepted if event_id.startswith(prefix)]
                requests_started = sum(event_id.startswith(prefix) for event_id in self.state.requested_ids)
                duplicate_requests = sum(event_id.startswith(prefix) for event_id in self.state.duplicate_ids)
                body = {
                    "requests_started": requests_started,
                    "accepted": len(event_ids),
                    "duplicate_requests": duplicate_requests,
                    "configured_delay_ms": round(self.state.delay_seconds * 1000),
                    "event_ids": event_ids,
                }
            self.respond(200, body)
            return
        self.respond(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/send":
            self.respond(404, {"error": "not found"})
            return
        started = time.monotonic()
        try:
            size = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(size))
        except (ValueError, json.JSONDecodeError):
            self.respond(400, {"error": "invalid json"})
            return

        event_id = self.headers.get("Idempotency-Key", payload.get("eventId", ""))
        with self.state.lock:
            self.state.requests += 1
            self.state.requested_ids.append(event_id)
            attempt = self.state.attempts.get(event_id, 0) + 1
            self.state.attempts[event_id] = attempt
        fault = self.state.fault(attempt)
        status = int(fault.get("status", 202))
        kind = fault.get("kind")
        delay = int(fault.get("delayMs", 0)) / 1000
        if kind == "timeout":
            time.sleep(delay)
            status = 0
        if status == 202 and self.state.delay_seconds:
            time.sleep(self.state.delay_seconds)
        elapsed_ms = (time.monotonic() - started) * 1000
        with self.state.lock:
            duplicate = status == 202 and event_id in self.state.accepted
            accepted = status == 202 and not duplicate
            if duplicate:
                self.state.duplicates += 1
                self.state.duplicate_ids.append(event_id)
            elif accepted:
                self.state.accepted[event_id] = elapsed_ms
        self.state.write_log({
            "eventId": event_id,
            "reservationId": reservation_id(payload.get("body")),
            "atUnixMs": time.time_ns() // 1_000_000,
            "elapsedMs": round(elapsed_ms, 3),
            "duplicate": duplicate,
            "accepted": accepted,
            "status": status,
            "attempt": attempt,
            "fault": kind,
        })
        if kind in {"drop-accepted", "timeout"}:
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        if kind == "hold-accepted":
            time.sleep(delay)
        headers = {}
        if status == 202:
            headers["X-Provider-Message-Id"] = "fake-" + event_id
        if "retryAfter" in fault:
            headers["Retry-After"] = str(fault["retryAfter"])
        try:
            self.respond(status, {"accepted": status == 202, "duplicate": duplicate}, elapsed_ms, headers)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def respond(self, status: int, body: dict[str, object], elapsed_ms: float | None = None,
                headers: dict[str, str] | None = None) -> None:
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        if elapsed_ms is not None:
            self.send_header("X-Gateway-Elapsed-Ms", f"{elapsed_ms:.3f}")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(encoded)
        self.wfile.flush()

    def log_message(self, fmt: str, *args: object) -> None:
        return


def reservation_id(body: object) -> int | None:
    match = re.search(r"^예매 ID: ([0-9]+)$", body, re.MULTILINE) if isinstance(body, str) else None
    return int(match[1]) if match else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18181)
    parser.add_argument("--delay-ms", type=int, default=0)
    parser.add_argument("--log-file")
    parser.add_argument("--fault-file")
    args = parser.parse_args()
    if args.log_file:
        Path(args.log_file).parent.mkdir(parents=True, exist_ok=True)
    Handler.state = State(args.delay_ms, args.log_file, args.fault_file)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print(f"fake-email-gateway listening on {args.host}:{args.port}; delay_ms={args.delay_ms}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
