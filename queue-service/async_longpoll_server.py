"""Async Long Poll probe built on the existing async Queue API app."""

import asyncio
import re
import time

import async_server
from fastapi import Request
from longpoll_support import LONG_POLL_STATUS_SCRIPT, event_channel_prefix

_promoter_lock = asyncio.Lock()
_promoter_refs = {}
_promoter_tasks = {}
_PROMOTER_MEMBER_ID = "__queue_promoter__"
_PROMOTER_INTERVAL_SECONDS = 0.1


async def _queue_status(redis_client, performance_time_id, member_id):
    keys = async_server.queue_keys(performance_time_id)
    result = await redis_client.eval(
        LONG_POLL_STATUS_SCRIPT,
        5,
        keys[0],
        keys[1],
        keys[2],
        keys[3],
        event_channel_prefix(performance_time_id),
        int(time.time() * 1000),
        async_server.MAX_ACTIVE,
        async_server.ADMISSIONS_PER_SECOND,
        async_server.LEASE_MS,
        member_id,
        86400,
    )
    state, position, waiting_count, active_count = result
    return {
        "state": state,
        "position": int(position),
        "waiting": int(waiting_count),
        "active": int(active_count),
        "maxActive": async_server.MAX_ACTIVE,
        "admissionsPerSecond": async_server.ADMISSIONS_PER_SECOND,
    }


async def _promote_while_waiters_exist(performance_time_id, redis_client):
    try:
        while True:
            async with _promoter_lock:
                if _promoter_refs.get(performance_time_id, 0) <= 0:
                    return
            try:
                await _queue_status(redis_client, performance_time_id, _PROMOTER_MEMBER_ID)
            except async_server.RedisError:
                pass
            await asyncio.sleep(_PROMOTER_INTERVAL_SECONDS)
    finally:
        async with _promoter_lock:
            if _promoter_tasks.get(performance_time_id) is asyncio.current_task():
                _promoter_tasks.pop(performance_time_id, None)


async def _acquire_promoter(performance_time_id, redis_client):
    async with _promoter_lock:
        _promoter_refs[performance_time_id] = _promoter_refs.get(performance_time_id, 0) + 1
        task = _promoter_tasks.get(performance_time_id)
        if task is None or task.done():
            task = asyncio.create_task(
                _promote_while_waiters_exist(performance_time_id, redis_client),
                name=f"queue-promoter-{performance_time_id}",
            )
            _promoter_tasks[performance_time_id] = task


async def _release_promoter(performance_time_id):
    async with _promoter_lock:
        remaining = _promoter_refs.get(performance_time_id, 0) - 1
        if remaining <= 0:
            _promoter_refs.pop(performance_time_id, None)
        else:
            _promoter_refs[performance_time_id] = remaining


async def long_poll_wait(request: Request, performance_time_id: str):
    """Wait for the member-specific admission event without occupying a thread."""
    if not re.fullmatch(r"[1-9][0-9]*", performance_time_id):
        return async_server._json(404, {"error": "not-found"})
    member_id = async_server.authenticated_member(request.headers)
    if member_id is None:
        return async_server._json(401, {"error": "unauthorized"})

    try:
        timeout_ms = int(request.query_params.get("timeout_ms", "25000"))
    except (TypeError, ValueError):
        timeout_ms = 25000
    timeout_ms = min(max(timeout_ms, 1000), 30000)
    deadline = asyncio.get_running_loop().time() + timeout_ms / 1000
    redis_client = request.app.state.redis
    pubsub = redis_client.pubsub()
    channel = event_channel_prefix(performance_time_id) + member_id
    promoter_acquired = False
    try:
        await pubsub.subscribe(channel)
        body = await _queue_status(redis_client, performance_time_id, member_id)
        if body["state"] == "waiting":
            await _acquire_promoter(performance_time_id, redis_client)
            promoter_acquired = True
            while body["state"] == "waiting":
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    body = await _queue_status(redis_client, performance_time_id, member_id)
                    break
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=min(5.0, remaining),
                )
                body = await _queue_status(redis_client, performance_time_id, member_id)
        return async_server._json(200, body)
    finally:
        if promoter_acquired:
            await _release_promoter(performance_time_id)
        await pubsub.aclose()


async_server.app.add_api_route(
    "/queue/{performance_time_id}/wait",
    long_poll_wait,
    methods=["GET"],
    include_in_schema=False,
)
_wait_route = async_server.app.router.routes.pop()
_fallback_index = next(
    index
    for index, route in enumerate(async_server.app.router.routes)
    if getattr(route, "path", None) == "/{path:path}"
)
async_server.app.router.routes.insert(_fallback_index, _wait_route)


if __name__ == "__main__":
    async_server.uvicorn.run(
        async_server.app,
        host="0.0.0.0",
        port=8081,
        loop="asyncio",
        http="h11",
        workers=1,
        backlog=int(async_server.os.environ.get("QUEUE_ASYNC_BACKLOG", "8192")),
        limit_concurrency=int(async_server.os.environ.get("QUEUE_ASYNC_LIMIT_CONCURRENCY", "8192")),
        timeout_keep_alive=int(async_server.os.environ.get("QUEUE_ASYNC_KEEPALIVE_SECONDS", "60")),
        access_log=False,
        log_level=async_server.os.environ.get("QUEUE_ASYNC_LOG_LEVEL", "warning"),
    )
