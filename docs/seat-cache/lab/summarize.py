"""Extract comparison fields from k6 and DB artifacts without exporting tokens or fixture rows."""

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def read(directory, name):
    return json.loads((directory / name).read_text())


def timestamp(value):
    normalized = re.sub(r"\.(\d+)(?=Z$|[+-]\d\d:\d\d$)", lambda m: "." + m[1][:6].ljust(6, "0"), value)
    return datetime.fromisoformat(normalized.replace("Z", "+00:00")).timestamp()


def windows(observations, run_id, device, start, end):
    if not observations or not start or not end:
        return {}
    run_marker = f"/{run_id}"
    sources = [log.parent for log in observations.glob("*/runner.log")
               if any(line.endswith(run_marker) for line in log.read_text().splitlines()
                      if line.startswith("Run directory:"))]
    if len(sources) != 1:
        return {"observation_source": "missing-or-ambiguous"}

    lower, upper = timestamp(start), timestamp(end)
    location = sources[0]
    db_samples = {}
    for line in (location / "mysql-status.tsv").read_text().splitlines():
        iso, name, value = line.split("\t")
        point = timestamp(iso)
        if lower <= point <= upper:
            db_samples.setdefault(point, {})[name] = int(value)
    db = {}
    if len(db_samples) >= 2:
        first, last = min(db_samples), max(db_samples)
        gauges = {"Innodb_buffer_pool_pages_dirty", "Innodb_row_lock_current_waits"}
        db = {
            "sample_span_s": last - first,
            "delta": {key: db_samples[last][key] - db_samples[first][key]
                      for key in db_samples[first].keys() & db_samples[last].keys() if key not in gauges},
            "gauge_peaks": {key: max(row[key] for row in db_samples.values() if key in row)
                            for key in gauges if any(key in row for row in db_samples.values())},
        }

    disk_samples = []
    columns, second = [], None
    for line in (location / "iostat.txt").read_text().splitlines():
        if re.fullmatch(r"\d{2}/\d{2}/\d{2} \d\d:\d\d:\d\d", line):
            second = datetime.strptime(line, "%m/%d/%y %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        elif line.startswith("Device"):
            columns = line.split()[1:]
        elif second is not None and lower + 1 <= second <= upper:
            parts = line.split()
            if parts and parts[0] == device and len(parts) == len(columns) + 1:
                disk_samples.append(dict(zip(columns, map(float, parts[1:]))))
    disk = {}
    if disk_samples:
        names = ("r/s", "w/s", "rkB/s", "wkB/s", "aqu-sz", "%util")
        disk = {name: sum(row[name] for row in disk_samples) / len(disk_samples) for name in names}
        for latency, rate in (("r_await", "r/s"), ("w_await", "w/s")):
            operations = sum(row[rate] for row in disk_samples)
            disk[latency] = sum(row[latency] * row[rate] for row in disk_samples) / operations if operations else None
        disk.update(device=device, samples=len(disk_samples))
    pending_samples = []
    pending_log = location / "seat-projection-pending.tsv"
    if pending_log.exists():
        for line in pending_log.read_text().splitlines():
            iso, count, age = line.split("\t")
            if lower <= timestamp(iso) <= upper:
                pending_samples.append((int(count), int(age)))
    queue = ({"peak_pending": max(count for count, _ in pending_samples),
              "peak_oldest_age_seconds": max(age for _, age in pending_samples),
              "samples": len(pending_samples)} if pending_samples else {})
    return {"observation_source": location.name, "window_start": start, "window_end": end,
            "mysql_inside_window": db, "shared_disk_inside_window": disk, "write_back_pending": queue}


def summarize(directory, observations=None, device="sda"):
    metadata = read(directory, "run-metadata.json")
    evidence = read(directory, "vu-baseline-observations.json")
    inventory = read(directory, "seat-inventory.json")
    summary = read(directory, "k6-summary.json")["metrics"]
    db = inventory["db"] or {}
    starts = Counter()
    if metadata.get("performance_count", 1) > 1:
        with (directory / "k6-points.json").open() as points:
            for raw in points:
                point = json.loads(raw)
                if point.get("type") == "Point" and point.get("metric") == "iteration_started":
                    tags = point["data"]["tags"]
                    if tags.get("scenario") == "baseline":
                        starts[tags.get("performance_time_id", "missing")] += int(point["data"]["value"])
    drain = metadata.get("seat_projection_drain")
    result = {
        "run_id": directory.name,
        "performances": metadata.get("performance_count", 1),
        "starts_by_performance": dict(starts),
        "valid": evidence["validation"]["status"],
        "failed_checks": [key for key, value in evidence["validation"]["checks"].items()
                          if value["status"] == "failed"],
        "prometheus": metadata.get("prometheus_collection_status"),
        "starts": evidence["counts"]["iteration_started"],
        "dropped": evidence["counts"]["dropped_iterations"],
        "system_failures": evidence["counts"]["system_failures"],
        "confirmed_bookings": db.get("confirmed_booking_count"),
        "confirmed_seats": db.get("unique_sold_seat_count"),
        "duplicate_sales": db.get("duplicate_oversold_seat_count"),
        "locked_after_workload": db.get("locked_seat_count"),
        "write_back_drain": drain,
        "http_rps": metadata.get("http_rps"),
        "seat_map_ms": {k: summary["http_req_duration{api:seat-map}"]["values"].get(k)
                        for k in ("count", "med", "p(95)", "p(99)")},
    }
    return result | windows(observations, directory.name, device, metadata.get("measurement_started_at"),
                            drain["ended_at"] if drain else metadata.get("measurement_ended_at"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--observations-dir", type=Path)
    parser.add_argument("--device", default="sda")
    args = parser.parse_args()
    print(json.dumps([summarize(run, args.observations_dir, args.device) for run in args.runs],
                     ensure_ascii=False, indent=2))
