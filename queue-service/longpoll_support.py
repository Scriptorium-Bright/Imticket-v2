"""Shared Redis notification and queue-promotion helpers for Long Poll probes."""

import threading
import time

from server import (
    ADMISSIONS_PER_SECOND,
    KEY_TTL_SECONDS,
    LEASE_MS,
    MAX_ACTIVE,
    STATUS_SCRIPT,
    queue_keys,
)

_STATUS_INSERT = "  redis.call('ZADD', admitted, now, tostring(admission_id))"
if STATUS_SCRIPT.count(_STATUS_INSERT) != 1:
    raise RuntimeError("STATUS_SCRIPT changed; update the Long Poll publish hook")

LONG_POLL_STATUS_SCRIPT = STATUS_SCRIPT.replace(
    _STATUS_INSERT,
    _STATUS_INSERT
    + "\n  redis.call('PUBLISH', KEYS[5] .. next_member[1], 'admitted')",
)


def event_channel_prefix(performance_time_id):
    """Return a per-event prefix; the member ID is appended for each channel."""
    return f"imticket:queue:{{{performance_time_id}}}:event:"


def run_status_script(redis_connection, performance_time_id, member_id):
    """Re-evaluate one member and promote waiting members with notifications."""
    keys = queue_keys(performance_time_id)
    result = redis_connection.eval(
        LONG_POLL_STATUS_SCRIPT,
        5,
        keys[0],
        keys[1],
        keys[2],
        keys[3],
        event_channel_prefix(performance_time_id),
        int(time.time() * 1000),
        MAX_ACTIVE,
        ADMISSIONS_PER_SECOND,
        LEASE_MS,
        member_id,
        KEY_TTL_SECONDS,
    )
    state, position, waiting_count, active_count = result
    return {
        "state": state,
        "position": int(position),
        "waiting": int(waiting_count),
        "active": int(active_count),
        "maxActive": MAX_ACTIVE,
        "admissionsPerSecond": ADMISSIONS_PER_SECOND,
    }


class BlockingPromoter:
    """Use one short-lived control thread per event to advance Long Poll queues."""

    def __init__(self, redis_connection, interval_seconds=0.1):
        self.redis_connection = redis_connection
        self.interval_seconds = interval_seconds
        self.lock = threading.Lock()
        self.references = {}
        self.threads = {}
        self.stop_events = {}

    def acquire(self, performance_time_id):
        with self.lock:
            self.references[performance_time_id] = self.references.get(performance_time_id, 0) + 1
            thread = self.threads.get(performance_time_id)
            if thread is not None and thread.is_alive():
                return

            stop_event = threading.Event()
            thread = threading.Thread(
                target=self._run,
                args=(performance_time_id, stop_event),
                name=f"queue-promoter-{performance_time_id}",
                daemon=True,
            )
            self.stop_events[performance_time_id] = stop_event
            self.threads[performance_time_id] = thread
            thread.start()

    def release(self, performance_time_id):
        with self.lock:
            remaining = self.references.get(performance_time_id, 0) - 1
            if remaining <= 0:
                self.references.pop(performance_time_id, None)
                stop_event = self.stop_events.get(performance_time_id)
                if stop_event is not None:
                    stop_event.set()
            else:
                self.references[performance_time_id] = remaining

    def _run(self, performance_time_id, stop_event):
        try:
            while not stop_event.wait(self.interval_seconds):
                with self.lock:
                    if self.references.get(performance_time_id, 0) <= 0:
                        return
                try:
                    run_status_script(
                        self.redis_connection,
                        performance_time_id,
                        "__queue_promoter__",
                    )
                except Exception:
                    # Waiting handlers perform a final state check before timeout.
                    continue
        finally:
            with self.lock:
                if self.threads.get(performance_time_id) is threading.current_thread():
                    self.threads.pop(performance_time_id, None)
                    self.stop_events.pop(performance_time_id, None)
