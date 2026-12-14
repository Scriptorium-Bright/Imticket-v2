#!/usr/bin/env python3
"""Fail closed before a P6 peak run if workload or isolated OCI state drifted."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[5]
DEFAULT_MANIFEST = HERE / "peak-run37.preflight.json"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_manifest(path: Path):
    manifest = read_json(path)
    parent = manifest.pop("extends", None)
    if not parent:
        return manifest
    inherited = load_manifest((path.parent / parent).resolve())

    def merge(base, override):
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(base.get(key), dict):
                merge(base[key], value)
            else:
                base[key] = value
        return base

    return merge(inherited, manifest)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def display_path(path: Path):
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return path.name


def lookup(value, dotted_path):
    for key in dotted_path.split("."):
        if not isinstance(value, dict) or key not in value:
            return _MISSING
        value = value[key]
    return value


_MISSING = object()


def set_path(value, dotted_path, replacement):
    parts = dotted_path.split(".")
    current = value
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    current[parts[-1]] = replacement


def expected_config(manifest, manifest_path: Path):
    reference = (manifest_path.parent / manifest["referenceConfig"]).resolve()
    config = read_json(reference)
    for dotted_path, replacement in manifest.get("expectedConfigOverrides", {}).items():
        set_path(config, dotted_path, replacement)
    return config, reference


def parse_binding_output(raw):
    bindings = []
    for line in raw.splitlines():
        if "\t" not in line:
            continue  # rabbitmqctl writes a human-readable vhost banner before the tabular rows
        fields = line.split("\t")
        if len(fields) != 3:
            raise ValueError("unexpected RabbitMQ binding row")
        bindings.append(fields)
    return bindings


def config_findings(expected, actual, critical_paths):
    findings = []
    for dotted_path in critical_paths:
        expected_value = lookup(expected, dotted_path)
        actual_value = lookup(actual, dotted_path)
        if expected_value is _MISSING:
            findings.append({"check": "config", "field": dotted_path,
                             "expected": "present-in-reference", "actual": "missing"})
        elif actual_value is _MISSING:
            findings.append({"check": "config", "field": dotted_path,
                             "expected": expected_value, "actual": "missing"})
        elif expected_value != actual_value:
            findings.append({"check": "config", "field": dotted_path,
                             "expected": expected_value, "actual": actual_value})
    return findings


def _container_for_role(snapshot, role, role_spec, findings):
    observed = snapshot.get("containers", {}).get(role, {})
    candidates = role_spec.get("candidates", [])
    running = [item for item in observed.get("candidates", []) if item.get("state") == "running"]
    if len(running) != 1:
        findings.append({"check": "container", "role": role,
                         "expected": "exactly-one-running-candidate", "actual": len(running)})
        return None
    item = running[0]
    for field in ("image", "nanocpus", "memory"):
        if field in role_spec and item.get(field) != role_spec[field]:
            findings.append({"check": "container", "role": role, "name": item.get("name"),
                             "field": field, "expected": role_spec[field], "actual": item.get(field)})
    if role_spec.get("requiredPurposeLabel") is not None and item.get("purpose") != role_spec["requiredPurposeLabel"]:
        findings.append({"check": "container", "role": role, "name": item.get("name"),
                         "field": "purpose-label", "expected": role_spec["requiredPurposeLabel"],
                         "actual": item.get("purpose")})
    required_network = role_spec.get("requiredNetwork")
    if required_network and required_network not in item.get("networks", []):
        findings.append({"check": "container", "role": role, "name": item.get("name"),
                         "field": "network", "expected": required_network,
                         "actual": item.get("networks", [])})
    for key, value in role_spec.get("env", {}).items():
        actual_value = item.get("env", {}).get(key)
        if actual_value != value:
            findings.append({"check": "container-env", "role": role, "name": item.get("name"),
                             "field": key, "expected": value, "actual": actual_value})
    return item


def evaluate(manifest, expected, actual, snapshot, transport, transport_ok, management):
    findings = config_findings(expected, actual, manifest["criticalConfigPaths"])
    if snapshot.get("collectionError"):
        findings.append({"check": "runtime-collection", "expected": "read-only snapshot",
                         "actual": snapshot["collectionError"]})

    for role, role_spec in manifest["containers"].items():
        _container_for_role(snapshot, role, role_spec, findings)

    for role, expected_ok in manifest.get("queueHealth", {}).items():
        actual_ok = snapshot.get("queueHealth", {}).get(role)
        if actual_ok is not expected_ok:
            findings.append({"check": "queue-health", "role": role,
                             "expected": expected_ok, "actual": actual_ok})

    rabbit = snapshot.get("rabbit", {})
    bindings = {tuple(item) for item in rabbit.get("bindings", [])}
    for binding in manifest.get("rabbit", {}).get("requiredBindings", []):
        key = tuple(binding)
        if key not in bindings:
            findings.append({"check": "rabbit-binding", "expected": list(key), "actual": "missing"})
    for binding in manifest.get("rabbit", {}).get("forbiddenBindings", []):
        key = tuple(binding)
        if key in bindings:
            findings.append({"check": "rabbit-binding", "expected": "absent", "actual": list(key)})

    queues = {item.get("name"): item for item in rabbit.get("queues", [])}
    for queue_name, expected_queue in manifest.get("rabbit", {}).get("queues", {}).items():
        actual_queue = queues.get(queue_name)
        if actual_queue is None:
            findings.append({"check": "rabbit-queue", "queue": queue_name,
                             "expected": expected_queue, "actual": "missing"})
            continue
        for field, expected_value in expected_queue.items():
            actual_value = actual_queue.get(field)
            if actual_value != expected_value:
                findings.append({"check": "rabbit-queue", "queue": queue_name, "field": field,
                                 "expected": expected_value, "actual": actual_value})

    nginx = snapshot.get("nginx", {})
    for field, expected_value in manifest.get("nginx", {}).items():
        actual_value = nginx.get(field)
        if actual_value != expected_value:
            findings.append({"check": "nginx", "field": field,
                             "expected": expected_value, "actual": actual_value})

    if transport != manifest.get("transport"):
        findings.append({"check": "transport", "expected": manifest.get("transport"),
                         "actual": transport})
    if not transport_ok:
        findings.append({"check": "load-path-health", "expected": "HTTP 200 /actuator/health",
                         "actual": "unavailable-or-not-UP"})
    for target, healthy in management.items():
        if not healthy:
            findings.append({"check": "management-tunnel", "target": target,
                             "expected": "reachable from the load generator", "actual": "unavailable"})
    return findings


REMOTE_COLLECTOR = r'''import json, re, subprocess, sys
spec = json.load(sys.stdin)
snapshot = {"containers": {}, "queueHealth": {}, "rabbit": {"bindings": [], "queues": []},
            "nginx": {}, "collectionErrors": []}
def call(label, args, timeout=20):
    try:
        result = subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    except Exception:
        snapshot["collectionErrors"].append(label)
        return None
    if result.returncode:
        snapshot["collectionErrors"].append(label)
        return None
    return result.stdout.strip()
names_text = call("docker-list", ["docker", "ps", "-a", "--format", "{{.Names}}"])
if names_text is None:
    snapshot["collectionError"] = "docker-list-failed"
    print(json.dumps(snapshot)); sys.exit(0)
known_names = set(names_text.splitlines())
for role, role_spec in spec["containers"].items():
    observed = []
    for name in role_spec["candidates"]:
        if name not in known_names:
            continue
        template = ('{{.Name}}|{{.Config.Image}}|{{.State.Status}}|{{.HostConfig.NanoCpus}}|'
                    '{{.HostConfig.Memory}}|{{if .Config.Labels}}{{index .Config.Labels "purpose"}}{{end}}|'
                    '{{range $network, $value := .NetworkSettings.Networks}}{{$network}},{{end}}')
        line = call("docker-inspect", ["docker", "inspect", "--format", template, name])
        if line is None:
            continue
        fields = line.split("|")
        if len(fields) != 7:
            snapshot["collectionErrors"].append("docker-inspect-format")
            continue
        item = {"name": fields[0].lstrip("/"), "image": fields[1], "state": fields[2],
                "nanocpus": int(fields[3]), "memory": int(fields[4]),
                "purpose": fields[5] or None,
                "networks": [name for name in fields[6].split(",") if name], "env": {}}
        if item["state"] == "running":
            for key in role_spec.get("envKeys", []):
                value = call("allowlisted-env", ["docker", "exec", name, "printenv", key])
                item["env"][key] = value if value is not None else None
        observed.append(item)
    snapshot["containers"][role] = {"candidates": observed}

for role, role_name in spec.get("queueHealthRoles", {}).items():
    selected = snapshot["containers"].get(role_name, {}).get("candidates", [])
    running = [item for item in selected if item.get("state") == "running"]
    ok = False
    if len(running) == 1:
        name = running[0]["name"]
        code = ('from urllib.request import urlopen; import json; '
                'r=urlopen("http://127.0.0.1:8081/health",timeout=3); '
                'd=json.loads(r.read()); print(1 if r.status==200 and d.get("status")=="UP" else 0)')
        result = call("queue-health", ["docker", "exec", name, "python3", "-c", code], timeout=6)
        ok = result == "1"
    snapshot["queueHealth"][role] = ok

rabbit_candidates = [item for item in snapshot["containers"].get("rabbitmq", {}).get("candidates", [])
                     if item.get("state") == "running"]
if len(rabbit_candidates) == 1:
    name = rabbit_candidates[0]["name"]
    raw = call("rabbit-bindings", ["docker", "exec", name, "rabbitmqctl", "list_bindings",
                                    "--no-table-headers", "source_name", "destination_name", "routing_key"])
    if raw is not None:
        snapshot["rabbit"]["bindingsOutput"] = raw
    raw = call("rabbit-queues", ["docker", "exec", name, "rabbitmqctl", "list_queues",
                                  "--no-table-headers", "name", "consumers", "messages_ready",
                                  "messages_unacknowledged"])
    if raw is not None:
        for line in raw.splitlines():
            parts = line.split("\t")
            if len(parts) == 4:
                try:
                    snapshot["rabbit"]["queues"].append({"name": parts[0], "consumers": int(parts[1]),
                        "messagesReady": int(parts[2]), "messagesUnacknowledged": int(parts[3])})
                except ValueError:
                    snapshot["collectionErrors"].append("rabbit-queue-format")

nginx_candidates = [item for item in snapshot["containers"].get("nginx", {}).get("candidates", [])
                    if item.get("state") == "running"]
if len(nginx_candidates) == 1:
    raw = call("nginx-config", ["docker", "exec", nginx_candidates[0]["name"], "nginx", "-T"], timeout=10)
    if raw is not None:
        join_rate = seat_rate = None
        join_limit = seat_limit = False
        gzip = False
        for line in raw.splitlines():
            match = re.match(r"\s*limit_req_zone\s+\$server_name\s+zone=(queue_join_global|seat_map_global):\S+\s+rate=(\d+)r/s;", line)
            if match:
                if match.group(1) == "queue_join_global": join_rate = int(match.group(2))
                if match.group(1) == "seat_map_global": seat_rate = int(match.group(2))
            if re.match(r"\s*limit_req\s+zone=queue_join_global(?:\s|;)", line): join_limit = True
            if re.match(r"\s*limit_req\s+zone=seat_map_global(?:\s|;)", line): seat_limit = True
            if re.match(r"\s*gzip\s+on\s*;", line): gzip = True
        snapshot["nginx"] = {"joinRatePerSecond": join_rate, "seatRatePerSecond": seat_rate,
                             "joinLimitEnabled": join_limit, "seatLimitEnabled": seat_limit,
                             "gzipEnabled": gzip}

if snapshot["collectionErrors"]:
    snapshot["collectionError"] = ",".join(sorted(set(snapshot["collectionErrors"])))
print(json.dumps(snapshot))
'''


def collect_snapshot(manifest, ssh_command):
    alias = ssh_command[-1]
    spec = {"containers": {}, "queueHealthRoles": {}}
    for role, role_spec in manifest["containers"].items():
        spec["containers"][role] = {"candidates": role_spec["candidates"],
                                     "envKeys": list(role_spec.get("env", {}).keys())}
    for role in manifest.get("queueHealth", {}):
        spec["queueHealthRoles"][role] = role
    command = [*ssh_command[:-1], alias, "python3 -c " + shlex.quote(REMOTE_COLLECTOR)]
    result = subprocess.run(command, input=json.dumps(spec), text=True, capture_output=True, timeout=90)
    if result.returncode:
        return {"collectionError": "ssh-snapshot-command-failed"}
    try:
        snapshot = json.loads(result.stdout)
        bindings_output = snapshot.get("rabbit", {}).pop("bindingsOutput", "")
        snapshot.setdefault("rabbit", {})["bindings"] = parse_binding_output(bindings_output)
        return snapshot
    except json.JSONDecodeError:
        return {"collectionError": "invalid-snapshot-json"}
    except ValueError:
        return {"collectionError": "rabbit-binding-format"}


def _health_ok(url):
    try:
        with urlopen(url.rstrip("/") + "/actuator/health", timeout=4) as response:
            if response.status != 200:
                return False
            return json.loads(response.read()).get("status") == "UP"
    except (OSError, ValueError):
        return False


def probe_management(manifest):
    local = manifest["localDependencies"]
    app_port = int(local["appApiPort"])
    metrics_port = int(local["brokerMetricsPort"])
    app_ok = _health_ok(f"http://127.0.0.1:{app_port}")
    metrics_url = (f"http://127.0.0.1:{metrics_port}/metrics/detailed?"
                   "family=queue_coarse_metrics&family=queue_metrics")
    metrics_ok = False
    try:
        with urlopen(metrics_url, timeout=4) as response:
            sample = response.read(2_000_000).decode("utf-8", errors="replace")
            metrics_ok = response.status == 200 and "rabbitmq_detailed_queue_" in sample
    except OSError:
        pass
    return {"appApi": app_ok, "brokerMetrics": metrics_ok}


def probe_load_path(ssh_command, direct_url):
    if direct_url:
        return "direct", _health_ok(direct_url)
    tunnels = []
    try:
        for port in range(38100, 38112):
            command = [*ssh_command[:-1], "-o", "ControlMaster=no", "-o", "ControlPath=none",
                       "-o", "ExitOnForwardFailure=yes", "-N", "-L",
                       f"{port}:127.0.0.1:38081", ssh_command[-1]]
            try:
                tunnel = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                return "sharded-ssh", False
            tunnels.append(tunnel)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if tunnel.poll() is not None:
                    return "sharded-ssh", False
                if _health_ok(f"http://127.0.0.1:{port}"):
                    break
                time.sleep(0.25)
            else:
                return "sharded-ssh", False
        return "sharded-ssh", len(tunnels) == 12
    finally:
        for tunnel in tunnels:
            if tunnel.poll() is None:
                tunnel.terminate()
        for tunnel in tunnels:
            try:
                tunnel.wait(timeout=5)
            except subprocess.TimeoutExpired:
                tunnel.kill()
                tunnel.wait(timeout=5)


def run_preflight(manifest_path: Path, actual_config_path: Path, report_path: Path,
                  ssh_command, direct_url=None, snapshot=None, transport_result=None,
                  management_result=None):
    findings = []
    manifest_path = manifest_path.resolve()
    actual_config_path = actual_config_path.resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {}
    try:
        manifest = load_manifest(manifest_path)
        expected, reference_path = expected_config(manifest, manifest_path)
        actual = read_json(actual_config_path)
        if snapshot is None:
            snapshot = collect_snapshot(manifest, ssh_command)
        if transport_result is None:
            transport, transport_ok = probe_load_path(ssh_command, direct_url)
        else:
            transport, transport_ok = transport_result
        if management_result is None:
            management_result = probe_management(manifest)
        findings = evaluate(manifest, expected, actual, snapshot, transport, transport_ok, management_result)
        report = {
            "status": "PASS" if not findings else "BLOCK",
            "scenario": manifest.get("scenario"),
            "checkedAtUtc": datetime.now(timezone.utc).isoformat(),
            "configs": {"reference": display_path(reference_path), "referenceSha256": sha256(reference_path),
                        "actual": display_path(actual_config_path), "actualSha256": sha256(actual_config_path)},
            "transport": transport,
            "management": management_result,
            "runtime": snapshot,
            "findingCount": len(findings),
            "findings": findings,
            "scope": "read-only local workload and OCI runtime preflight; no load or seed data was started",
        }
    except Exception as error:
        # Do not serialize exception strings from external commands; they can contain runtime details.
        report = {"status": "BLOCK", "scenario": manifest.get("scenario"),
                  "checkedAtUtc": datetime.now(timezone.utc).isoformat(),
                  "findingCount": 1,
                  "findings": [{"check": "preflight-input", "actual": type(error).__name__}],
                  "scope": "preflight stopped before load or seed data"}
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--config", required=True, type=Path, help="effective workload JSON")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--snapshot", type=Path, help="offline sanitized runtime snapshot for tests")
    parser.add_argument("--skip-network-probe", action="store_true", help="only for offline validation")
    args = parser.parse_args()
    try:
        snapshot = read_json(args.snapshot) if args.snapshot else None
        transport_result = None
        management_result = None
        if args.skip_network_probe:
            transport_result = ("sharded-ssh", bool(snapshot and snapshot.get("remoteLoadPathHealth")))
            management_result = (snapshot or {}).get("management", {})
        report = run_preflight(args.manifest, args.config, args.report,
                               ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "imticket"],
                               os.environ.get("P6_PEAK_BASE_URL"), snapshot, transport_result,
                               management_result)
    except Exception as error:
        print(json.dumps({"status": "BLOCK", "error": type(error).__name__}, indent=2))
        return 2
    print(json.dumps({"status": report["status"], "report": str(args.report.resolve()),
                      "findingCount": report.get("findingCount")}, ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
