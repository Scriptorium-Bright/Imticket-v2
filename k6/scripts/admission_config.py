#!/usr/bin/env python3
"""Build a single-Y config for the documented Nginx or Redis admission experiment."""
import argparse
import json
from pathlib import Path

from common import K6_ROOT, read_json, write_json


def positive_integer(value, name, maximum=None):
    if type(value) is not int or value < 1 or (maximum is not None and value > maximum):
        limit = f" and at most {maximum}" if maximum is not None else ""
        raise ValueError(f"{name} must be a positive integer{limit}")


def duration_for(users, rate):
    duration = users / rate
    value = f"{duration:.6f}".rstrip("0").rstrip(".")
    return f"{value}s"


def build(phase, rate, output, x=200, users=3000, queue_workers=128, queue_join_rps=None, queue_instances=1):
    positive_integer(users, "Users", 8000)
    if users < 3000:
        raise ValueError("Users must be at least 3000; this loop increases load through 8000 users")
    positive_integer(x, "X", 300)
    if rate > users:
        raise ValueError("Y must not exceed the total user count")
    if phase == "queue":
        positive_integer(queue_workers, "Queue HTTP workers", 2048)
        positive_integer(queue_instances, "Queue HTTP instances", 8)
        if queue_join_rps is None:
            queue_join_rps = users
        positive_integer(queue_join_rps, "Queue join ingress rate", 100000)
    elif queue_join_rps is not None or queue_instances != 1:
        raise ValueError("Queue ingress rate and instance count only apply to the queue phase")
    template = K6_ROOT / "config" / f"admission-{phase}.example.json"
    config = read_json(template)
    if phase == "nginx":
        config["auth"]["tokenPoolSize"] = users
        config["measurement"]["startRate"] = rate
        config["measurement"]["preAllocatedVUs"] = x
        config["measurement"]["maxVUs"] = x
        config["measurement"]["stages"] = [{"duration": duration_for(users, rate), "target": rate}]
        config["admissionTest"] = {
            "totalUsers": users,
            "maxConcurrentJourneys": x,
            "admissionsPerSecond": rate,
            "nginxRateLimitPerSecond": rate,
            "queueJoinIngressRatePerSecond": 0,
            "gzipEnabled": True,
            "concurrencyEnforcedBy": "k6 maxVUs; Nginx does not hold a multi-request booking permit",
        }
    else:
        config["auth"]["tokenPoolSize"] = users
        config["measurement"]["vus"] = users
        config["queue"]["maxActive"] = x
        config["queue"]["admissionsPerSecond"] = rate
        config["queue"]["httpWorkers"] = queue_workers
        config["queue"]["httpInstances"] = queue_instances
        config["admissionTest"] = {
            "totalUsers": users,
            "maxConcurrentJourneys": x,
            "admissionsPerSecond": rate,
            "nginxRateLimitPerSecond": rate,
            "queueJoinIngressRatePerSecond": queue_join_rps,
            "gzipEnabled": True,
            "concurrencyEnforcedBy": "Redis ZSET active permit",
        }
    output = Path(output).expanduser().resolve()
    write_json(output, config)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("nginx", "queue"))
    parser.add_argument("rate", type=int)
    parser.add_argument("--x", type=int, default=200, help="Concurrency cap; queue permit count or Nginx-run max VUs")
    parser.add_argument("--users", type=int, default=3000, help="Total booking journeys, from 3000 through 8000")
    parser.add_argument("--queue-workers", type=int, default=128, help="Queue HTTP worker pool; queue phase only")
    parser.add_argument("--queue-join-rps", type=int, default=None,
                        help="Nginx queue-join ingress rate; defaults to Users, queue phase only")
    parser.add_argument("--queue-instances", type=int, default=1,
                        help="Queue HTTP service processes behind Nginx; queue phase only")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        positive_integer(args.rate, "Y")
        print(build(args.phase, args.rate, args.output, args.x, args.users, args.queue_workers,
                    args.queue_join_rps, args.queue_instances))
    except ValueError as error:
        parser.error(str(error))
