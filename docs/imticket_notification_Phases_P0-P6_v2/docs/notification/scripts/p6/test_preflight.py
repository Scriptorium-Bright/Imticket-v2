#!/usr/bin/env python3
"""Offline deterministic tests for the P6 fail-closed preflight."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import preflight


HERE = Path(__file__).resolve().parent


def fixture(manifest):
    containers = {}
    for role, spec in manifest["containers"].items():
        name = spec["candidates"][0]
        containers[role] = {"candidates": [{
            "name": name,
            "image": spec["image"],
            "state": "running",
            "nanocpus": spec.get("nanocpus", 0),
            "memory": spec.get("memory", 0),
            "purpose": spec.get("requiredPurposeLabel"),
            "networks": [spec.get("requiredNetwork")],
            "env": dict(spec.get("env", {})),
        }]}
    rabbit = manifest["rabbit"]
    return {
        "containers": containers,
        "queueHealth": dict(manifest["queueHealth"]),
        "rabbit": {
            "bindings": copy.deepcopy(rabbit["requiredBindings"]),
            "queues": [{"name": name, **values} for name, values in rabbit["queues"].items()],
        },
        "nginx": dict(manifest["nginx"]),
        "remoteLoadPathHealth": True,
    }


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.manifest_path = HERE / "peak-run37.preflight.json"
        self.manifest = preflight.load_manifest(self.manifest_path)
        self.expected, _ = preflight.expected_config(self.manifest, self.manifest_path)
        self.actual = copy.deepcopy(self.expected)
        self.snapshot = fixture(self.manifest)

    def evaluate(self, manifest=None, expected=None, actual=None, snapshot=None, transport="sharded-ssh",
                 management=None):
        return preflight.evaluate(manifest or self.manifest,
                                  expected or self.expected,
                                  actual or self.actual,
                                  snapshot or self.snapshot,
                                  transport, True,
                                  management or {"appApi": True, "brokerMetrics": True})

    def test_matching_config_and_runtime_pass(self):
        self.assertEqual([], self.evaluate())

    def test_rabbit_binding_banner_and_default_exchange_rows_parse(self):
        output = ("Listing bindings for vhost /...\n"
                  "\tp4.run.email\tp4.run.email\n"
                  "notification.events\tnotification.email\treservation.confirmed\n")
        self.assertEqual([
            ["", "p4.run.email", "p4.run.email"],
            ["notification.events", "notification.email", "reservation.confirmed"],
        ], preflight.parse_binding_output(output))

    def test_config_drift_blocks(self):
        changed = copy.deepcopy(self.actual)
        changed["queue"]["admissionsPerSecond"] = 25
        findings = self.evaluate(actual=changed)
        self.assertTrue(any(item.get("field") == "queue.admissionsPerSecond" for item in findings))

    def test_missing_bulk_binding_blocks(self):
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["rabbit"]["bindings"].remove(
            ["notification.events", "notification.email.bulk", "notification.bulk"])
        findings = self.evaluate(snapshot=snapshot)
        self.assertTrue(any(item["check"] == "rabbit-binding" for item in findings))

    def test_cross_routing_blocks(self):
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["rabbit"]["bindings"].append(
            ["notification.events", "notification.email", "notification.bulk"])
        findings = self.evaluate(snapshot=snapshot)
        self.assertTrue(any(item["check"] == "rabbit-binding" and item.get("expected") == "absent"
                            for item in findings))

    def test_live_email_backlog_blocks(self):
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["rabbit"]["queues"][0]["messagesReady"] = 1
        findings = self.evaluate(snapshot=snapshot)
        self.assertTrue(any(item["check"] == "rabbit-queue" and item.get("field") == "messagesReady"
                            for item in findings))

    def test_transport_drift_blocks(self):
        findings = self.evaluate(transport="direct")
        self.assertTrue(any(item["check"] == "transport" for item in findings))

    def test_missing_management_tunnel_blocks_before_preparation(self):
        findings = self.evaluate(management={"appApi": False, "brokerMetrics": True})
        self.assertEqual(["appApi"], [item["target"] for item in findings
                                      if item["check"] == "management-tunnel"])

    def test_two_active_app_containers_block(self):
        snapshot = copy.deepcopy(self.snapshot)
        duplicate = copy.deepcopy(snapshot["containers"]["app"]["candidates"][0])
        duplicate["name"] = "imticket-p6-app-email-fixed"
        snapshot["containers"]["app"]["candidates"].append(duplicate)
        findings = self.evaluate(snapshot=snapshot)
        self.assertTrue(any(item["check"] == "container" and item.get("role") == "app"
                            and item.get("actual") == 2 for item in findings))

    def test_x100_inherits_runtime_checks_and_overrides_config(self):
        path = HERE / "peak-x100.preflight.json"
        manifest = preflight.load_manifest(path)
        expected, _ = preflight.expected_config(manifest, path)
        actual = copy.deepcopy(expected)
        snapshot = fixture(manifest)
        self.assertEqual(100, expected["queue"]["maxActive"])
        self.assertEqual([], preflight.evaluate(manifest, expected, actual, snapshot, "sharded-ssh", True,
                                                {"appApi": True, "brokerMetrics": True}))

    def test_report_is_written_for_a_passing_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path = root / "effective-config.json"
            report_path = root / "preflight.json"
            config_path.write_text(json.dumps(self.actual), encoding="utf-8")
            report = preflight.run_preflight(self.manifest_path, config_path, report_path,
                                             ["ssh", "unused"], snapshot=self.snapshot,
                                             transport_result=("sharded-ssh", True),
                                             management_result={"appApi": True, "brokerMetrics": True})
            self.assertEqual("PASS", report["status"])
            self.assertEqual("PASS", json.loads(report_path.read_text())["status"])


if __name__ == "__main__":
    unittest.main()
