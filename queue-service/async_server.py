"""Async Queue API experiment that preserves the blocking server's contracts."""

import asyncio
import os
import re
import time
from contextlib import asynccontextmanager

import redis.asyncio as async_redis
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from redis.exceptions import RedisError

from server import (
    ADMISSIONS_PER_SECOND,
    GATE_ENABLED,
    JOIN_SCRIPT,
    LEASE_MS,
    LEAVE_SCRIPT,
    MAX_ACTIVE,
    REDIS_HOST,
    REDIS_PORT,
    STATUS_SCRIPT,
    VALIDATE_SCRIPT,
    authenticated_member,
    queue_keys,
)


_stats = {
    "active_requests": 0,
    "max_active_requests": 0,
    "completed_requests": 0,
    "request_duration_ms_sum": 0.0,
    "request_duration_ms_max": 0.0,
    "event_loop_lag_ms_max": 0.0,
}
_probe_routes = {"/_async_probe/stats", "/_async_probe/stats/reset"}


def _reset_stats():
    _stats.update({
        "active_requests": 0,
        "max_active_requests": 0,
        "completed_requests": 0,
        "request_duration_ms_sum": 0.0,
        "request_duration_ms_max": 0.0,
        "event_loop_lag_ms_max": 0.0,
    })


async def _watch_event_loop_lag():
    loop = asyncio.get_running_loop()
    interval = 0.1
    while True:
        deadline = loop.time() + interval
        await asyncio.sleep(interval)
        lag_ms = max(0.0, (loop.time() - deadline) * 1000)
        _stats["event_loop_lag_ms_max"] = max(_stats["event_loop_lag_ms_max"], lag_ms)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = async_redis.Redis(
        host=REDIS_HOST,
        port=REDIS_PORT,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=3,
        max_connections=int(os.environ.get("QUEUE_REDIS_MAX_CONNECTIONS", "1024")),
    )
    lag_task = asyncio.create_task(_watch_event_loop_lag(), name="queue-event-loop-lag")
    try:
        yield
    finally:
        lag_task.cancel()
        try:
            await lag_task
        except asyncio.CancelledError:
            pass
        await app.state.redis.aclose()


app = FastAPI(
    title="Imticket Queue API async experiment",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    redirect_slashes=False,
    lifespan=lifespan,
)


@app.middleware("http")
async def observe_requests(request: Request, call_next):
    if request.url.path in _probe_routes:
        return await call_next(request)

    started = time.perf_counter()
    _stats["active_requests"] += 1
    _stats["max_active_requests"] = max(
        _stats["max_active_requests"], _stats["active_requests"]
    )
    try:
        return await call_next(request)
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000
        _stats["active_requests"] -= 1
        _stats["completed_requests"] += 1
        _stats["request_duration_ms_sum"] += elapsed_ms
        _stats["request_duration_ms_max"] = max(
            _stats["request_duration_ms_max"], elapsed_ms
        )


def _json(status, body):
    return JSONResponse(
        status_code=status,
        content=body,
        headers={"Cache-Control": "no-store"},
    )


def _empty(status):
    return Response(
        status_code=status,
        content=b"",
        headers={"Content-Length": "0", "Cache-Control": "no-store"},
    )


def _is_loopback(request: Request):
    return request.client is not None and request.client.host in {"127.0.0.1", "::1"}


@app.get("/_async_probe/stats", include_in_schema=False)
async def probe_stats(request: Request):
    if not _is_loopback(request):
        return Response(status_code=404)
    return JSONResponse({**_stats, "event_loop_tasks": len(asyncio.all_tasks())})


@app.post("/_async_probe/stats/reset", include_in_schema=False)
async def reset_probe_stats(request: Request):
    if not _is_loopback(request):
        return Response(status_code=404)
    _reset_stats()
    return _empty(204)


@app.exception_handler(RedisError)
async def redis_error_handler(_request: Request, _error: RedisError):
    return _json(503, {"error": "queue-unavailable"})


@app.exception_handler(Exception)
async def unexpected_error_handler(_request: Request, _error: Exception):
    return _json(500, {"error": "queue-internal-error"})


@app.api_route("/{path:path}", methods=["GET", "POST"], include_in_schema=False)
async def queue_endpoint(request: Request, path: str):
    parts = [part for part in request.url.path.split("/") if part]
    method = request.method
    client = request.app.state.redis

    if parts == ["health"] and method == "GET":
        await client.ping()
        return _json(200, {"status": "UP"})

    if parts == ["validate"] and method == "GET":
        if not GATE_ENABLED:
            return _empty(204)
        member_id = authenticated_member(request.headers)
        performance_time_id = request.headers.get("X-Queue-Performance-Time", "")
        if member_id is None or not re.fullmatch(r"[1-9][0-9]*", performance_time_id):
            return _empty(403)
        _, active, _, _ = queue_keys(performance_time_id)
        admitted = await client.eval(
            VALIDATE_SCRIPT,
            1,
            active,
            member_id,
            int(time.time() * 1000),
            LEASE_MS,
        )
        return _empty(204 if admitted else 403)

    if len(parts) != 3 or parts[0] != "queue" or not re.fullmatch(r"[1-9][0-9]*", parts[1]):
        return _json(404, {"error": "not-found"})

    member_id = authenticated_member(request.headers)
    if member_id is None:
        return _json(401, {"error": "unauthorized"})

    performance_time_id, action = parts[1], parts[2]
    keys = queue_keys(performance_time_id)
    if action == "join" and method == "POST":
        result = await client.eval(
            JOIN_SCRIPT,
            3,
            keys[0],
            keys[1],
            keys[3],
            member_id,
            86400,
        )
        return _json(200, {"state": "admitted" if result == 2 else "waiting", "existing": result != 0})

    if action == "status" and method == "GET":
        result = await client.eval(
            STATUS_SCRIPT,
            4,
            keys[0],
            keys[1],
            keys[2],
            keys[3],
            int(time.time() * 1000),
            MAX_ACTIVE,
            ADMISSIONS_PER_SECOND,
            LEASE_MS,
            member_id,
            86400,
        )
        state, position, waiting_count, active_count = result
        return _json(200, {
            "state": state,
            "position": int(position),
            "waiting": int(waiting_count),
            "active": int(active_count),
            "maxActive": MAX_ACTIVE,
            "admissionsPerSecond": ADMISSIONS_PER_SECOND,
        })

    if action == "leave" and method == "POST":
        await client.eval(LEAVE_SCRIPT, 2, keys[0], keys[1], member_id)
        return _json(200, {"state": "released"})

    return _json(405, {"error": "method-not-allowed"})


if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8081,
        loop="asyncio",
        http="h11",
        workers=1,
        backlog=int(os.environ.get("QUEUE_ASYNC_BACKLOG", "8192")),
        limit_concurrency=int(os.environ.get("QUEUE_ASYNC_LIMIT_CONCURRENCY", "8192")),
        timeout_keep_alive=int(os.environ.get("QUEUE_ASYNC_KEEPALIVE_SECONDS", "60")),
        access_log=False,
        log_level=os.environ.get("QUEUE_ASYNC_LOG_LEVEL", "warning"),
    )
