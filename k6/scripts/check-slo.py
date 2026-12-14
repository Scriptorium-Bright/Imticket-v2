#!/usr/bin/env python3
"""Evaluate booking SLOs from raw k6 points and optional P2 reconciliation evidence."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path

from common import APIS, K6_ROOT


def latency(values, goals, total=None):
    result = {}
    denominator = len(values) if total is None else total
    for name, limit in goals.items():
        required = int(name.removeprefix("p")) / 100
        good = sum(value <= limit for value in values)
        result[name] = {
            "limit": limit, "good": good, "total": denominator,
            "status": ("pass" if good / denominator >= required else "fail") if denominator else "unverified",
        }
    return result


def evaluate(directory, booking, notification):
    attempts = Counter()
    successes = Counter()
    checks = Counter()
    times = defaultdict(list)
    dropped = 0
    with (directory / "k6-points.json").open() as points:
        for line in points:
            entry = json.loads(line)
            if entry.get("type") != "Point":
                continue
            data = entry["data"]
            metric = entry["metric"]
            tags = data.get("tags", {})
            api = tags.get("api")
            value = data["value"]
            if not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"Invalid metric value in {directory}: {metric}")
            if metric == "dropped_iterations":
                dropped += value
            elif api in APIS:
                if metric == "http_attempted":
                    attempts[api] += value
                elif metric == "checks" and tags.get("check") == f"{api} contract":
                    checks[api] += 1
                    successes[api] += int(value == 1)
                elif metric == "http_req_duration" and tags.get("status", "0") != "0":
                    times[api].append(value)

    total = int(sum(attempts.values()))
    good = sum(successes.values())
    if any(checks[api] > attempts[api] or len(times[api]) > attempts[api] for api in APIS):
        raise ValueError(f"Inconsistent request accounting: {directory}")
    correctness = ("pass" if good / total >= booking["correctResponseMinimum"] else "fail") if total else "unverified"
    delays = {api: latency(times[api], goals) for api, goals in booking["latencyMs"].items()}
    dispatch = ("pass" if dropped <= booking["droppedIterationsMaximum"] else "fail") if total else "unverified"
    statuses = [correctness, dispatch, *(target["status"] for api in delays.values() for target in api.values())]
    decision = "fail" if "fail" in statuses else "unverified" if "unverified" in statuses else "pass"
    output = {
        "run": directory.name, "bookingStatus": decision, "bookingLatencyMs": delays,
        "correctResponses": {"good": good, "total": total, "status": correctness},
        "droppedIterations": {"count": int(dropped), "status": dispatch},
        "confirmation": {"status": "unverified"},
        "integrity": {"status": "unverified"},
    }

    audit_file = directory / "p2-audit.json"
    if audit_file.is_file():
        audit = json.loads(audit_file.read_text())
        output["integrity"] = {"status": "pass" if audit["integrityPassed"] else "fail"}
        measured = directory / "p2-confirmation-latency.json"
        if measured.is_file():
            rows = json.loads(measured.read_text())
            accepted = len({row["eventId"] for row in rows})
            expected = audit["bookingConfirmedApplied"]
            if accepted != len(rows) or accepted > expected:
                raise ValueError(f"Inconsistent confirmation accounting: {directory}")
            if accepted < audit["gatewayBookingEvents"]:
                raise ValueError(f"Confirmation timing evidence is incomplete: {directory}")
            lag = [row["latencyMs"] / 1000 for row in rows]
            confirmation_delay = latency(lag, notification["acceptanceSeconds"], expected)
            ok = (expected and accepted / expected >= notification["finalAcceptanceMinimum"]
                  and audit["integrityPassed"] and all(item["status"] == "pass" for item in confirmation_delay.values()))
            output["confirmation"] = {
                "status": ("pass" if ok else "fail") if expected else "unverified",
                "latencySeconds": confirmation_delay, "accepted": accepted, "expected": expected,
                "boundary": "event creation before commit to first gateway acceptance",
            }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=["normal", "peak"], required=True)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    config = json.loads((K6_ROOT / "config/slo.json").read_text())
    runs = [evaluate(run, config["booking"][args.profile], config["notification"]["confirmation"])
            for run in args.runs]
    print(json.dumps({"version": config["version"], "profile": args.profile, "runs": runs}, indent=2))
    return 0 if all(run["bookingStatus"] == "pass"
                    and run["confirmation"]["status"] != "fail"
                    and run["integrity"]["status"] != "fail" for run in runs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
