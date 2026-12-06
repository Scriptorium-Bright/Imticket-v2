#!/usr/bin/env python3
"""Low-rate OCI host/container sampler for admission experiments."""
import argparse
import json
import signal
import subprocess
import time
from pathlib import Path


CONTAINERS = (
    "imticket-v2-app", "imticket-v2-mysql", "imticket-v2-nginx",
    "imticket-v2-queue", "imticket-v2-queue2", "imticket-v2-redis",
)
QUEUE_SERVICES = ("imticket-v2-queue", "imticket-v2-queue2")
running = True


def stop(_signum, _frame):
    global running
    running = False


def tcp_snapshot(container, port):
    result = subprocess.run(
        ["docker", "exec", container, "cat", "/proc/net/tcp"],
        capture_output=True, text=True, timeout=5, check=True,
    )
    established = 0
    state_counts = {}
    listen_queued = 0
    listen_sockets = 0
    for line in result.stdout.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 5:
            continue
        local_port = int(fields[1].rsplit(":", 1)[1], 16)
        if local_port != port:
            continue
        state = fields[3]
        state_counts[state] = state_counts.get(state, 0) + 1
        if state == "01":
            established += 1
        elif state == "0A":
            listen_sockets += 1
            listen_queued += int(fields[4].split(":", 1)[1], 16)
    return {
        "established": established,
        "syn_sent": state_counts.get("02", 0),
        "syn_received": state_counts.get("03", 0),
        "fin_wait1": state_counts.get("04", 0),
        "fin_wait2": state_counts.get("05", 0),
        "time_wait": state_counts.get("06", 0),
        "close_wait": state_counts.get("08", 0),
        "last_ack": state_counts.get("09", 0),
        "listen_sockets": listen_sockets,
        "listen_queued": listen_queued,
    }


def host_tcp_counters():
    lines = Path("/proc/net/netstat").read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines[:-1]):
        if not line.startswith("TcpExt:"):
            continue
        keys = line.split()[1:]
        values = lines[index + 1].split()[1:]
        if not lines[index + 1].startswith("TcpExt:"):
            continue
        counters = {key: int(value) for key, value in zip(keys, values)}
        names = (
            "ListenOverflows", "ListenDrops", "SyncookiesSent",
            "TCPBacklogDrop", "TCPRcvQDrop",
        )
        return {name: counters.get(name, 0) for name in names}
    return {}


def container_tcp_counters(container):
    result = subprocess.run(
        ["docker", "exec", container, "cat", "/proc/net/netstat"],
        capture_output=True, text=True, timeout=5, check=True,
    )
    lines = result.stdout.splitlines()
    for index, line in enumerate(lines[:-1]):
        if not line.startswith("TcpExt:"):
            continue
        value_line = lines[index + 1]
        if not value_line.startswith("TcpExt:"):
            continue
        keys = line.split()[1:]
        values = value_line.split()[1:]
        counters = {key: int(value) for key, value in zip(keys, values)}
        names = (
            "SyncookiesSent", "SyncookiesRecv", "SyncookiesFailed",
            "TCPReqQFullDoCookies", "TCPReqQFullDrop", "ListenOverflows",
            "ListenDrops", "TCPSynRetrans",
        )
        return {name: counters.get(name, 0) for name in names}
    return {}


def container_tcp_settings(container):
    paths = {
        "tcp_max_syn_backlog": "/proc/sys/net/ipv4/tcp_max_syn_backlog",
        "tcp_syncookies": "/proc/sys/net/ipv4/tcp_syncookies",
        "somaxconn": "/proc/sys/net/core/somaxconn",
    }
    result = subprocess.run(
        ["docker", "exec", container, "sh", "-c",
         "; ".join(f"printf '{name}='; cat '{path}'" for name, path in paths.items())],
        capture_output=True, text=True, timeout=5, check=True,
    )
    settings = {}
    for line in result.stdout.splitlines():
        name, separator, value = line.partition("=")
        if separator:
            settings[name] = int(value)
    return settings


def sample():
    result = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{json .}}", *CONTAINERS],
        capture_output=True, text=True, timeout=10, check=True,
    )
    containers = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    available = None
    with open("/proc/meminfo", encoding="utf-8") as stream:
        for line in stream:
            if line.startswith("MemAvailable:"):
                available = int(line.split()[1]) * 1024
                break
    queue_http_instances = {}
    queue_http_instance_errors = {}
    queue_probe = (
        "import json,urllib.request; rows=[line.split() for line in open('/proc/net/tcp')][1:]; "
        "s=[r for r in rows if r[1].endswith(':1F91')]; "
        "listen=[r for r in s if r[3]=='0A']; "
        "established=sum(1 for r in s if r[3]=='01'); "
        "queued=sum(int(r[4].split(':')[1],16) for r in listen); "
        "threads=next(int(line.split()[1]) for line in open('/proc/1/status') if line.startswith('Threads:')); "
        "pool=json.load(urllib.request.urlopen('http://127.0.0.1:8082/stats',timeout=3)); "
        "print(json.dumps({'threads':threads,'established':established,'listen_queued':queued,**pool}))"
    )
    for container in QUEUE_SERVICES:
        try:
            result = subprocess.run(
                ["docker", "exec", container, "python", "-c", queue_probe],
                capture_output=True, text=True, timeout=5, check=True,
            )
            queue_http_instances[container] = json.loads(result.stdout)
        except Exception as error:
            queue_http_instance_errors[container] = type(error).__name__
    queue_http = queue_http_instances.get(QUEUE_SERVICES[0])
    queue_http_error = queue_http_instance_errors.get(QUEUE_SERVICES[0])
    nginx_http = None
    nginx_http_error = None
    nginx_tcp = None
    nginx_tcp_error = None
    nginx_tcp_settings = None
    nginx_tcp_settings_error = None
    try:
        nginx_http = tcp_snapshot("imticket-v2-nginx", 80)
    except Exception as error:
        nginx_http_error = type(error).__name__
    try:
        nginx_tcp = container_tcp_counters("imticket-v2-nginx")
    except Exception as error:
        nginx_tcp_error = type(error).__name__
    try:
        nginx_tcp_settings = container_tcp_settings("imticket-v2-nginx")
    except Exception as error:
        nginx_tcp_settings_error = type(error).__name__
    return {
        "epoch_ms": int(time.time() * 1000),
        "host_loadavg": Path("/proc/loadavg").read_text(encoding="utf-8").split()[:3],
        "host_mem_available_bytes": available,
        "host_tcp": host_tcp_counters(),
        "containers": containers,
        "queue_http": queue_http,
        "queue_http_sample_error": queue_http_error,
        "queue_http_instances": queue_http_instances,
        "queue_http_instance_sample_errors": queue_http_instance_errors,
        "nginx_http": nginx_http,
        "nginx_http_sample_error": nginx_http_error,
        "nginx_tcp": nginx_tcp,
        "nginx_tcp_sample_error": nginx_tcp_error,
        "nginx_tcp_settings": nginx_tcp_settings,
        "nginx_tcp_settings_sample_error": nginx_tcp_settings_error,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args()
    if args.interval < 1:
        parser.error("--interval must be at least one second")
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("a", encoding="utf-8", buffering=1) as output:
        while running:
            started = time.monotonic()
            try:
                output.write(json.dumps(sample(), separators=(",", ":")) + "\n")
            except Exception as error:
                output.write(json.dumps({"epoch_ms": int(time.time() * 1000),
                                         "sample_error": type(error).__name__}) + "\n")
            remaining = args.interval - (time.monotonic() - started)
            if remaining > 0:
                time.sleep(remaining)
