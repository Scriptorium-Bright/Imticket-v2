#!/usr/bin/env python3
"""Sample Docker, Redis, and Async Queue runtime metrics during measured k6 runs."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def all_run_metadata(results_dir):
    return sorted(results_dir.glob("*/run-metadata.json"), key=lambda item: item.stat().st_mtime)


def active_run(results_dir, seen):
    for path in all_run_metadata(results_dir):
        if path.parent.name in seen:
            continue
        metadata = read_json(path)
        if metadata and metadata.get("status") == "running":
            return path, metadata
    return None, None


def docker_stats(project):
    names = subprocess.run(
        ["docker", "ps", "--filter", f"label=com.docker.compose.project={project}", "--format", "{{.Names}}"],
        check=True, capture_output=True, text=True, timeout=5,
    ).stdout.splitlines()
    if not names:
        return []
    output = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{json .}}", *names],
        check=True, capture_output=True, text=True, timeout=10,
    ).stdout
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def redis_metrics():
    raw = subprocess.run(
        ["docker", "exec", "imticket-v2-redis", "redis-cli", "--raw", "INFO"],
        check=True, capture_output=True, text=True, timeout=5,
    ).stdout
    sections = {}
    current = ""
    for line in raw.splitlines():
        if line.startswith("# "):
            current = line[2:].strip().lower()
        elif ":" in line:
            key, value = line.split(":", 1)
            if current == "commandstats":
                command, _, fields = value.partition(",")
                row = {}
                for field in value.split(","):
                    name, separator, number = field.partition("=")
                    if separator:
                        row[name] = number
                sections.setdefault(current, {})[key] = row
            else:
                sections.setdefault(current, {})[key] = value
    selected = {
        "clients": ("connected_clients", "blocked_clients", "maxclients"),
        "memory": ("used_memory", "used_memory_peak", "used_memory_rss", "mem_fragmentation_ratio"),
        "stats": ("total_connections_received", "total_commands_processed", "instantaneous_ops_per_sec",
                  "total_net_input_bytes", "total_net_output_bytes", "keyspace_hits", "keyspace_misses",
                  "evicted_keys", "rejected_connections"),
        "persistence": ("aof_enabled", "aof_current_size", "aof_delayed_fsync"),
        "cpu": ("used_cpu_sys", "used_cpu_user"),
    }
    result = {f"{section}.{key}": sections.get(section, {}).get(key)
              for section, keys in selected.items() for key in keys}
    result["commandstats"] = {
        name: sections.get("commandstats", {}).get(f"cmdstat_{name}")
        for name in ("eval", "evalsha", "info", "zadd", "zrange", "zrank", "zrem", "zremrangebyscore", "zcard")
    }
    return result


def queue_metrics(container):
    code = (
        "import json,urllib.request; "
        "print(urllib.request.urlopen('http://127.0.0.1:8081/_async_probe/stats', timeout=2).read().decode())"
    )
    output = subprocess.run(
        ["docker", "exec", container, "python3", "-c", code],
        check=True, capture_output=True, text=True, timeout=5,
    ).stdout
    return json.loads(output)


def sample(project):
    result = {"at": datetime.now(timezone.utc).isoformat(), "docker": docker_stats(project)}
    errors = {}
    for name, action in (
        ("redis", redis_metrics),
        ("queue", lambda: queue_metrics("imticket-v2-queue")),
        ("queue2", lambda: queue_metrics("imticket-v2-queue2")),
    ):
        try:
            result[name] = action()
        except (OSError, ValueError, subprocess.SubprocessError, json.JSONDecodeError) as error:
            errors[name] = type(error).__name__
    if errors:
        result["collection_errors"] = errors
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default="qps-v0")
    parser.add_argument("--results-dir", type=Path, default=Path("k6/results"))
    parser.add_argument("--output-root", type=Path,
                        default=Path("experiments/queue-polling-vs-sse/raw-results/v0"))
    parser.add_argument("--max-runs", type=int, default=3)
    parser.add_argument("--interval-seconds", type=float, default=1)
    parser.add_argument("--timeout-seconds", type=int, default=7200)
    args = parser.parse_args()
    args.output_root.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + args.timeout_seconds
    seen = set()
    while len(seen) < args.max_runs and time.monotonic() < deadline:
        metadata_path, metadata = active_run(args.results_dir, seen)
        if metadata_path is None:
            time.sleep(0.2)
            continue
        run_id = metadata_path.parent.name
        seen.add(run_id)
        output_path = args.output_root / run_id / "runtime-samples.jsonl"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as output:
            while time.monotonic() < deadline:
                current = read_json(metadata_path)
                if not current or current.get("status") != "running":
                    break
                row = {"run_id": run_id, **sample(args.project)}
                output.write(json.dumps(row, separators=(",", ":")) + "\n")
                output.flush()
                time.sleep(args.interval_seconds)
    if len(seen) != args.max_runs:
        raise SystemExit(f"Runtime collector observed {len(seen)}/{args.max_runs} runs before timeout")


if __name__ == "__main__":
    main()
