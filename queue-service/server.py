"""HTTP adapter for Redis-backed, per-performance-time admission control."""

import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

import redis


JWT_SECRET = os.environ.get("JWT_SECRET", "")
REDIS_HOST = os.environ.get("REDIS_HOST", "redis")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
MAX_ACTIVE = int(os.environ.get("QUEUE_MAX_ACTIVE", "200"))
ADMISSIONS_PER_SECOND = int(os.environ.get("QUEUE_ADMISSIONS_PER_SECOND", "25"))
LEASE_MS = int(os.environ.get("QUEUE_LEASE_MS", "120000"))
GATE_ENABLED = os.environ.get("QUEUE_GATE_ENABLED", "false").lower() == "true"
HTTP_WORKERS = int(os.environ.get("QUEUE_HTTP_WORKERS", "128"))
KEY_TTL_SECONDS = 86400

if len(JWT_SECRET.encode("utf-8")) < 32:
    raise RuntimeError("JWT_SECRET must contain at least 32 bytes")
if MAX_ACTIVE < 1 or ADMISSIONS_PER_SECOND < 1 or LEASE_MS < 10000:
    raise RuntimeError("Queue limits must be positive and the lease must be at least 10 seconds")
if not 1 <= HTTP_WORKERS <= 2048:
    raise RuntimeError("QUEUE_HTTP_WORKERS must be between 1 and 2048")

redis_client = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    decode_responses=True,
    socket_connect_timeout=2,
    socket_timeout=3,
    max_connections=1024,
)

# Keep each state transition inside one Redis command so queue and queue2 share
# the same duplicate check and ordering decision.
JOIN_SCRIPT = """
local waiting, active, sequence = KEYS[1], KEYS[2], KEYS[3]
local member = ARGV[1]
if redis.call('ZSCORE', active, member) then return 2 end
if redis.call('ZSCORE', waiting, member) then return 1 end
local order = redis.call('INCR', sequence)
redis.call('ZADD', waiting, order, member)
redis.call('EXPIRE', waiting, ARGV[2])
redis.call('EXPIRE', active, ARGV[2])
redis.call('EXPIRE', sequence, ARGV[2])
return 0
"""

# A status poll also performs lease cleanup and admission; it is not read-only.
STATUS_SCRIPT = """
local waiting, active, admitted, sequence = KEYS[1], KEYS[2], KEYS[3], KEYS[4]
local now = tonumber(ARGV[1])
local max_active = tonumber(ARGV[2])
local rate = tonumber(ARGV[3])
local lease_ms = tonumber(ARGV[4])
local member = ARGV[5]
local ttl = tonumber(ARGV[6])

redis.call('ZREMRANGEBYSCORE', active, '-inf', now)
redis.call('ZREMRANGEBYSCORE', admitted, '-inf', now - 1000)
if redis.call('ZSCORE', active, member) then
  redis.call('ZADD', active, now + lease_ms, member)
end

local active_count = redis.call('ZCARD', active)
local rate_used = redis.call('ZCARD', admitted)
local capacity = math.max(0, max_active - active_count)
local rate_budget = math.max(0, rate - rate_used)
local count = math.min(capacity, rate_budget)
for i = 1, count do
  local next_member = redis.call('ZRANGE', waiting, 0, 0)
  if #next_member == 0 then break end
  redis.call('ZREM', waiting, next_member[1])
  redis.call('ZADD', active, now + lease_ms, next_member[1])
  local admission_id = redis.call('INCR', sequence)
  redis.call('ZADD', admitted, now, tostring(admission_id))
end

local state = 'not_joined'
local position = 0
if redis.call('ZSCORE', active, member) then
  state = 'admitted'
else
  local rank = redis.call('ZRANK', waiting, member)
  if rank then
    state = 'waiting'
    position = rank + 1
  end
end
redis.call('EXPIRE', waiting, ttl)
redis.call('EXPIRE', active, ttl)
redis.call('EXPIRE', admitted, ttl)
redis.call('EXPIRE', sequence, ttl)
return {state, position, redis.call('ZCARD', waiting), redis.call('ZCARD', active)}
"""

# The protected API asks this script to verify and extend the active permit.
VALIDATE_SCRIPT = """
local active = KEYS[1]
local member = ARGV[1]
local now = tonumber(ARGV[2])
local lease_ms = tonumber(ARGV[3])
local score = redis.call('ZSCORE', active, member)
if not score or tonumber(score) <= now then
  redis.call('ZREM', active, member)
  return 0
end
redis.call('ZADD', active, now + lease_ms, member)
return 1
"""

# Return a user's place and permit when their booking journey ends.
LEAVE_SCRIPT = """
local waiting, active = KEYS[1], KEYS[2]
local member = ARGV[1]
redis.call('ZREM', waiting, member)
redis.call('ZREM', active, member)
return 1
"""


def b64url_decode(value):
    """Decode a JWT base64url segment after restoring its omitted padding."""
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def authenticated_member(headers):
    """Return the positive numeric subject only when the Bearer JWT is valid."""
    authorization = headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        return None
    token = authorization[7:].strip()
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        header = json.loads(b64url_decode(parts[0]))
        claims = json.loads(b64url_decode(parts[1]))
        algorithms = {"HS256": "sha256", "HS384": "sha384", "HS512": "sha512"}
        digest = algorithms.get(header.get("alg"))
        if digest is None:
            return None
        actual = b64url_decode(parts[2])
        expected = hmac.new(JWT_SECRET.encode("utf-8"), f"{parts[0]}.{parts[1]}".encode("ascii"), digest).digest()
        if not hmac.compare_digest(actual, expected):
            return None
        member_id = str(int(claims["sub"]))
        if int(member_id) < 1 or float(claims["exp"]) <= time.time():
            return None
        return member_id
    except (ValueError, KeyError, TypeError, UnicodeError, json.JSONDecodeError):
        return None


def queue_keys(performance_time_id):
    """Build the four Redis keys whose state is isolated to one performance time."""
    prefix = f"imticket:queue:{{{performance_time_id}}}"
    return [f"{prefix}:waiting", f"{prefix}:active", f"{prefix}:admitted", f"{prefix}:sequence"]


class QueueHandler(BaseHTTPRequestHandler):
    """Translate Queue HTTP endpoints into authenticated Redis state transitions."""

    server_version = "ImticketQueue/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, _format, *_args):
        """Suppress BaseHTTPRequestHandler's default request log format."""
        return

    def send_json(self, status, body):
        """Write a compact, non-cacheable JSON response with an explicit length."""
        raw = json.dumps(body, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)

    def send_empty(self, status):
        """Write a bodyless response used by the internal admission check."""
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()

    def route(self):
        """Validate the route and identity, then execute the matching queue script."""
        parts = [part for part in urlsplit(self.path).path.split("/") if part]
        if parts == ["health"] and self.command == "GET":
            redis_client.ping()
            self.send_json(200, {"status": "UP"})
            return
        if parts == ["validate"] and self.command == "GET":
            self.validate_admission()
            return
        if len(parts) != 3 or parts[0] != "queue" or not re.fullmatch(r"[1-9][0-9]*", parts[1]):
            self.send_json(404, {"error": "not-found"})
            return
        performance_time_id, action = parts[1], parts[2]
        member_id = authenticated_member(self.headers)
        if member_id is None:
            self.send_json(401, {"error": "unauthorized"})
            return
        keys = queue_keys(performance_time_id)
        if action == "join" and self.command == "POST":
            result = redis_client.eval(JOIN_SCRIPT, 3, keys[0], keys[1], keys[3], member_id, KEY_TTL_SECONDS)
            self.send_json(200, {"state": "admitted" if result == 2 else "waiting", "existing": result != 0})
            return
        if action == "status" and self.command == "GET":
            result = redis_client.eval(
                STATUS_SCRIPT, 4, keys[0], keys[1], keys[2], keys[3],
                int(time.time() * 1000), MAX_ACTIVE, ADMISSIONS_PER_SECOND, LEASE_MS, member_id, KEY_TTL_SECONDS,
            )
            state, position, waiting_count, active_count = result
            self.send_json(200, {
                "state": state,
                "position": int(position),
                "waiting": int(waiting_count),
                "active": int(active_count),
                "maxActive": MAX_ACTIVE,
                "admissionsPerSecond": ADMISSIONS_PER_SECOND,
            })
            return
        if action == "leave" and self.command == "POST":
            redis_client.eval(LEAVE_SCRIPT, 2, keys[0], keys[1], member_id)
            self.send_json(200, {"state": "released"})
            return
        self.send_json(405, {"error": "method-not-allowed"})

    def validate_admission(self):
        """Apply the optional Nginx auth_request gate and refresh a valid permit."""
        if not GATE_ENABLED:
            self.send_empty(204)
            return
        member_id = authenticated_member(self.headers)
        performance_time_id = self.headers.get("X-Queue-Performance-Time", "")
        if member_id is None or not re.fullmatch(r"[1-9][0-9]*", performance_time_id):
            self.send_empty(403)
            return
        _, active, _, _ = queue_keys(performance_time_id)
        admitted = redis_client.eval(VALIDATE_SCRIPT, 1, active, member_id, int(time.time() * 1000), LEASE_MS)
        self.send_empty(204 if admitted else 403)

    def do_GET(self):
        """Handle GET routes and translate Redis or unexpected failures to HTTP."""
        try:
            self.route()
        except redis.RedisError:
            self.send_json(503, {"error": "queue-unavailable"})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            self.send_json(500, {"error": "queue-internal-error"})

    def do_POST(self):
        """Handle POST routes and translate Redis or unexpected failures to HTTP."""
        try:
            self.route()
        except redis.RedisError:
            self.send_json(503, {"error": "queue-unavailable"})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            self.send_json(500, {"error": "queue-internal-error"})


class PooledHTTPServer(HTTPServer):
    """Run accepted Queue requests on a fixed worker pool and expose its counters."""

    request_queue_size = 8192

    def __init__(self, address, handler):
        """Initialize queue-wait accounting before starting the HTTP listener."""
        self._pool_state_lock = threading.Lock()
        self._active_handlers = 0
        self._pending_tasks = {}
        self._next_task_id = 0
        self._started_handlers = 0
        self._start_delay_ms_sum = 0.0
        self._start_delay_ms_max = 0.0
        self._completed_handlers = 0
        self._handler_duration_ms_sum = 0.0
        self._handler_duration_ms_max = 0.0
        self.pool = ThreadPoolExecutor(max_workers=HTTP_WORKERS, thread_name_prefix="queue-http")
        super().__init__(address, handler)

    def pool_snapshot(self):
        """Return process-local cumulative counts and current pending/active work."""
        now = time.monotonic()
        with self._pool_state_lock:
            oldest_pending_ms = max(
                (now - accepted_at) * 1000 for accepted_at in self._pending_tasks.values()
            ) if self._pending_tasks else 0.0
            return {
                "worker_capacity": HTTP_WORKERS,
                "active_handlers": self._active_handlers,
                "pending_connections": len(self._pending_tasks),
                "oldest_pending_ms": round(oldest_pending_ms, 3),
                "started_handlers": self._started_handlers,
                "start_delay_ms_sum": round(self._start_delay_ms_sum, 3),
                "start_delay_ms_max": round(self._start_delay_ms_max, 3),
                "completed_handlers": self._completed_handlers,
                "handler_duration_ms_sum": round(self._handler_duration_ms_sum, 3),
                "handler_duration_ms_max": round(self._handler_duration_ms_max, 3),
            }

    def process_request(self, request, client_address):
        """Submit an accepted socket to the worker pool and track its queue delay."""
        with self._pool_state_lock:
            self._next_task_id += 1
            task_id = self._next_task_id
            accepted_at = time.monotonic()
            self._pending_tasks[task_id] = accepted_at
        try:
            self.pool.submit(self._serve, request, client_address, task_id, accepted_at)
        except Exception:
            with self._pool_state_lock:
                self._pending_tasks.pop(task_id, None)
            self.shutdown_request(request)
            raise

    def _serve(self, request, client_address, task_id, accepted_at):
        """Serve one socket and update active, completion, and duration counters."""
        started_at = time.monotonic()
        start_delay_ms = (started_at - accepted_at) * 1000
        with self._pool_state_lock:
            self._pending_tasks.pop(task_id, None)
            self._active_handlers += 1
            self._started_handlers += 1
            self._start_delay_ms_sum += start_delay_ms
            self._start_delay_ms_max = max(self._start_delay_ms_max, start_delay_ms)
        try:
            self.finish_request(request, client_address)
        except Exception:
            self.handle_error(request, client_address)
        finally:
            handler_duration_ms = (time.monotonic() - started_at) * 1000
            with self._pool_state_lock:
                self._active_handlers -= 1
                self._completed_handlers += 1
                self._handler_duration_ms_sum += handler_duration_ms
                self._handler_duration_ms_max = max(self._handler_duration_ms_max, handler_duration_ms)
            self.shutdown_request(request)

    def server_close(self):
        """Stop accepting sockets, then wait for active worker tasks to finish."""
        super().server_close()
        self.pool.shutdown(wait=True, cancel_futures=True)


class QueueStatsHandler(BaseHTTPRequestHandler):
    """Serve loopback-only diagnostics for the Queue API worker pool."""

    def log_message(self, _format, *_args):
        """Suppress the base handler's default access log for the local endpoint."""
        return

    def do_GET(self):
        """Return the process-local pool snapshot for the sole `/stats` path."""
        if urlsplit(self.path).path != "/stats":
            self.send_error(404)
            return
        raw = json.dumps(self.server.queue_server.pool_snapshot(), separators=(",", ":")).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)


if __name__ == "__main__":
    queue_server = PooledHTTPServer(("0.0.0.0", 8081), QueueHandler)
    stats_server = HTTPServer(("127.0.0.1", 8082), QueueStatsHandler)
    stats_server.queue_server = queue_server
    threading.Thread(target=stats_server.serve_forever, name="queue-stats", daemon=True).start()
    queue_server.serve_forever()
