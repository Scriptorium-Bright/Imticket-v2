#!/usr/bin/env python3
"""Summarize timer histogram increments between P6 application scrapes."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import re


def read_histograms(path):
    histograms = defaultdict(dict)
    for line in path.read_text().splitlines():
        match = re.fullmatch(r"(\w+)\{([^}]+)\}\s+(\S+)", line)
        if not match:
            continue
        name, labels, value = match.groups()
        tags = dict(re.findall(r'(\w+)="([^"]*)"', labels))
        boundary = tags.pop("le", None)
        metric, separator, statistic = name.rpartition("_")
        if separator and statistic in ("bucket", "count", "sum"):
            histograms[metric, tuple(sorted(tags.items()))][statistic, boundary] = float(value)
    return histograms


def report(before, after):
    rows = []
    for (metric, labels), current in sorted(after.items()):
        previous = before.get((metric, labels), {})
        increments = {key: value - previous.get(key, 0) for key, value in current.items()}
        if any(value < 0 for value in increments.values()):
            raise ValueError(f"Metric {metric} reset between scrapes")
        count = int(increments.get(("count", None), 0))
        if not count:
            continue
        timer = metric.endswith("_seconds")
        scale = 1000 if timer else 1
        buckets = sorted((float(boundary), amount) for (statistic, boundary), amount in increments.items()
                         if statistic == "bucket")
        row = {"metric": metric, "labels": dict(labels), "count": count, "unit": "ms" if timer else "items",
               "mean": round(increments.get(("sum", None), 0) * scale / count, 3)}
        for percentile in (0.5, 0.95, 0.99):
            bucket = next((bound for bound, cumulative in buckets
                           if cumulative >= math.ceil(count * percentile)), math.inf)
            row[f"p{int(percentile * 100)}UpperBucket"] = round(bucket * scale, 3) if math.isfinite(bucket) else None
        rows.append(row)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Scenario baseline directory with stages-*.prom")
    args = parser.parse_args()
    before = read_histograms(args.run / "stages-before.prom")
    workload = read_histograms(args.run / "stages-workload-end.prom")
    drained = read_histograms(args.run / "stages-drained.prom")
    print(json.dumps({"workload": report(before, workload), "drain": report(workload, drained),
                      "full": report(before, drained)}, indent=2))
