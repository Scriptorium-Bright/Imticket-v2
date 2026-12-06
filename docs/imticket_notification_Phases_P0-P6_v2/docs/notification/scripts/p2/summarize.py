#!/usr/bin/env python3
"""Read P2's saved files and emit one JSON row per measured run."""
import collections
from datetime import datetime
import json
import math
from pathlib import Path
import statistics
import sys


def load(path):
    return json.loads(path.read_text())


def epoch_ms(value):
    return datetime.fromisoformat(value).timestamp() * 1000


def samples(path):
    data = load(path)
    if data["status"] != "success":
        raise ValueError(f"Prometheus response failed: {path}")
    return data["data"]["result"]


def peak(series, start_ms, end_ms, queue=None):
    values = [float(value) for metric in series if not queue or metric["metric"].get("queue") == queue
              for at, value in metric["values"] if start_ms <= at * 1000 <= end_ms and value != "NaN"]
    return max(values, default=None)


def delta(series, start_ms, end_ms):
    totals = []
    for metric in series:
        values = [float(value) for at, value in metric["values"]
                  if start_ms <= at * 1000 <= end_ms and value != "NaN"]
        if len(values) > 1:
            totals.append(values[-1] - values[0])
    return sum(totals) if totals else None


def recover(queue_samples, publish_end_ms):
    positions = collections.defaultdict(dict)
    for name, series in queue_samples.items():
        for metric in series:
            if metric["metric"].get("queue") != "notification.email":
                continue
            for timestamp, value in metric["values"]:
                if timestamp * 1000 >= publish_end_ms:
                    positions[timestamp][name] = float(value)
    complete = [(timestamp, sum(values.values())) for timestamp, values in sorted(positions.items())
                if set(values) == queue_samples.keys()]
    last_nonzero = max((timestamp for timestamp, value in complete if value > 0), default=0)
    zero = next((timestamp for timestamp, value in complete if timestamp > last_nonzero and value == 0), None)
    return {"lastNonzeroAfterPublishSec": max(0, last_nonzero - publish_end_ms / 1000),
            "firstSustainedZeroAfterPublishSec": zero - publish_end_ms / 1000 if zero else None}


def success_latency(path):
    by_endpoint = collections.defaultdict(list)
    with path.open() as source:
        for line in source:
            point = json.loads(line)
            if point.get("type") != "Point" or point.get("metric") != "http_req_duration":
                continue
            data = point["data"]
            tags = data.get("tags", {})
            if tags.get("status", "").startswith("2") and tags.get("api"):
                by_endpoint[tags["api"]].append(data["value"])

    def percentile(values, fraction):
        index = (len(values) - 1) * fraction
        low, high = math.floor(index), math.ceil(index)
        return values[low] + (index - low) * (values[high] - values[low])

    result = {}
    for name, values in by_endpoint.items():
        values.sort()
        result[name] = {"count": len(values), "p95": percentile(values, .95), "p99": percentile(values, .99)}
    return result


def summarize(root, attempt_file):
    attempt = load(attempt_file)
    if not attempt["measurement"]:
        return {"label": attempt_file.parent.name, "attempt": attempt}
    out = root / attempt["measurement"]
    audit = load(out / "p2-audit.json")
    timeline = load(out / "p2-timeline.json")
    observations = load(out / "pilot-observations.json")
    meta = load(out / "run-metadata.json")
    points = out / "p2-prometheus"
    series = {path.stem: samples(path) for path in points.glob("*.json")}
    injector = load(out / "injector.json") if attempt["rate"] else None
    start = epoch_ms(meta["measurement_started_at"])
    end = epoch_ms(meta["measurement_ended_at"])
    measure_peaks = {name: peak(series.get(name, []), start, end)
                     for name in ("app_cpu", "system_cpu", "tomcat_busy", "hikari_active",
                                  "hikari_pending", "executor_queue")}
    queue_samples = {name: series.get(name, []) for name in ("queue_ready", "queue_unacked")}
    queue_peaks = {name: peak(data, start, max(end, audit["queueEmptyObservedAtMs"]), "notification.email")
                   for name, data in queue_samples.items()}
    resource_path = out / "resources.jsonl"
    container_cpu = collections.defaultdict(list)
    if resource_path.exists():
        for line in resource_path.read_text().splitlines():
            sample = json.loads(line)
            if start <= sample["atMs"] <= end:
                for container in sample["containers"]:
                    name = container["Name"].removeprefix("imticket-notify-p2-").removesuffix("-1")
                    container_cpu[name].append(float(container["CPUPerc"].strip("%")))
    gateway_count = delta(series.get("gateway_time_count", []), start, end)
    gateway_time = delta(series.get("gateway_time_sum", []), start, end)
    publish_rate = (injector["sent"] * 1000 / (injector["endedMs"] - injector["startedMs"])
                    if injector else 0)
    publish_end = injector["endedMs"] if injector else end
    with (out / "p2-gateway.jsonl").open() as gateway_log:
        accepted = [row for line in gateway_log if not (row := json.loads(line))["duplicate"]]
    last_accept = max((row["atUnixMs"] for row in accepted), default=None)
    booking_after = [row["atUnixMs"] for row in accepted if row["atUnixMs"] > publish_end
                     and not row["eventId"].startswith(timeline["prefix"])]
    counters = observations["count_totals"]
    return {
        "label": attempt_file.parent.name, "runId": meta["run_id"], "rate": attempt["rate"],
        "startMs": start, "endMs": end, "runExitCode": attempt["runExitCode"],
        "bookingTps": observations["completed_booking_throughput_per_second"],
        "journeysStarted": counters["iteration_started"], "bookings": counters["booking_completed"],
        "journeysCompleted": counters["iterations"], "dropped": counters["dropped_iterations"],
        "httpRequests": counters["http_reqs"], "http5xx": observations["http_5xx_requests"],
        "businessFailures": observations["business_failure_reasons"], "systemFailures": observations["system_failure_reasons"],
        "httpLatency": observations["latency_ms"]["http_req_duration"], "apiLatency": observations["api_latency_ms"],
        "apiSuccessLatency": success_latency(out / "k6-points.json"),
        "bookingLatency": observations["successful_booking_latency_ms"],
        "injector": injector, "achievedEmailPerSec": publish_rate,
        "audit": audit, "peaks": measure_peaks, "queuePeaks": queue_peaks,
        "publisherRejectedDelta": delta(series.get("executor_rejected", []), start, end),
        "hikariTimeoutDelta": delta(series.get("hikari_timeout", []), start, end),
        "containerCpuMaxPct": {name: max(values) for name, values in container_cpu.items()},
        "containerCpuMedianPct": {name: statistics.median(values) for name, values in container_cpu.items()},
        "containerCpuSamples": {name: len(values) for name, values in container_cpu.items()},
        "gatewayMeanMs": 1000 * gateway_time / gateway_count if gateway_count and gateway_time is not None else None,
        "gatewayCallsMeasured": gateway_count,
        "mysqlStatusDelta": {name: value - timeline["mysqlBefore"][name] for name, value in timeline["mysqlAfter"].items()},
        "queueRecovery": {
            **recover(queue_samples, publish_end),
            "lastGatewayAcceptAfterPublishSec": (last_accept - publish_end) / 1000 if last_accept else None,
            "brokerEmptyObservedAfterPublishSec": (audit["queueEmptyObservedAtMs"] - publish_end) / 1000,
            "bookingEmailsAcceptedAfterPublish": len(booking_after),
            "lastBookingEmailAfterPublishSec": (max(booking_after) - publish_end) / 1000 if booking_after else None,
        },
        "prometheusSeriesCount": {name: len(data) for name, data in series.items()},
        "k6PrometheusStatus": meta["prometheus_collection_status"],
        "loadValidation": observations["validation"]["status"],
        "previousDeliveryId": timeline["previousDeliveryId"],
    }


if __name__ == "__main__":
    root = Path(sys.argv[1])
    print(json.dumps([summarize(root, attempt) for attempt in sorted(root.glob("output/*/attempt.json"))],
                     indent=2, ensure_ascii=False))
