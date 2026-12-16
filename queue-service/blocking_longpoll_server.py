"""Blocking Long Poll probe; each waiting request occupies one pool worker."""

import re
import threading
import time
from http.server import HTTPServer
from urllib.parse import parse_qs, urlsplit

from longpoll_support import BlockingPromoter, event_channel_prefix, run_status_script
from server import (
    PooledHTTPServer,
    QueueHandler,
    QueueStatsHandler,
    authenticated_member,
    redis_client,
)

PROMOTER = BlockingPromoter(redis_client)


class BlockingLongPollHandler(QueueHandler):
    """Add an isolated `/wait` route while keeping the existing Queue routes."""

    def route(self):
        parts = [part for part in urlsplit(self.path).path.split("/") if part]
        if len(parts) == 3 and parts[0] == "queue" and parts[2] == "wait" and self.command == "GET":
            self.wait_for_admission(parts[1])
            return
        super().route()

    def wait_for_admission(self, performance_time_id):
        """Hold the current HTTP worker until its Redis admission notification."""
        if not re.fullmatch(r"[1-9][0-9]*", performance_time_id):
            self.send_json(404, {"error": "not-found"})
            return
        member_id = authenticated_member(self.headers)
        if member_id is None:
            self.send_json(401, {"error": "unauthorized"})
            return

        query = parse_qs(urlsplit(self.path).query)
        try:
            timeout_ms = int(query.get("timeout_ms", ["25000"])[0])
        except (ValueError, TypeError):
            timeout_ms = 25000
        timeout_ms = min(max(timeout_ms, 1000), 30000)
        channel = event_channel_prefix(performance_time_id) + member_id
        pubsub = redis_client.pubsub()
        promoter_acquired = False
        try:
            pubsub.subscribe(channel)
            body = run_status_script(redis_client, performance_time_id, member_id)
            if body["state"] == "waiting":
                PROMOTER.acquire(performance_time_id)
                promoter_acquired = True
                deadline = time.monotonic() + timeout_ms / 1000
                while body["state"] == "waiting":
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        body = run_status_script(redis_client, performance_time_id, member_id)
                        break
                    message = pubsub.get_message(
                        ignore_subscribe_messages=True,
                        timeout=min(5.0, remaining),
                    )
                    body = run_status_script(redis_client, performance_time_id, member_id)
            self.send_json(200, body)
        finally:
            if promoter_acquired:
                PROMOTER.release(performance_time_id)
            pubsub.close()


if __name__ == "__main__":
    queue_server = PooledHTTPServer(("0.0.0.0", 8081), BlockingLongPollHandler)
    stats_server = HTTPServer(("127.0.0.1", 8082), QueueStatsHandler)
    stats_server.queue_server = queue_server
    threading.Thread(target=stats_server.serve_forever, name="queue-stats", daemon=True).start()
    queue_server.serve_forever()
