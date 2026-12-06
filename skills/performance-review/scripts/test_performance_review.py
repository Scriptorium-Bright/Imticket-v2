"""Unit tests for performance_review.py; run with python3 -m unittest."""
from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import performance_review as pr


class PerformanceReviewTests(unittest.TestCase):
    def test_nearest_rank_percentile(self):
        self.assertEqual(pr.nearest_rank([1, 2, 3, 4, 100], 95), 100)
        self.assertEqual(pr.nearest_rank([1, 2, 3, 4, 100], 50), 3)

    def test_raw_samples_calculate_slo_and_event_ratio(self):
        result = pr.analyze({
            "schema_version": 1,
            "runs": [{"id": "r1", "samples": {"latency": {"unit": "s", "values": [0.01, 0.05, 0.2]}}}],
            "slos": [{"metric": "latency", "statistic": "p95", "value": 100, "unit": "ms", "operator": "<="}],
        })
        check = result["slo_checks"][0]
        self.assertEqual(check["observed_statistic"], 200)
        self.assertEqual((check["good"], check["total"], check["bad"]), (2, 3, 1))
        self.assertEqual(check["status"], "MISS")

    def test_summary_only_does_not_invent_event_ratio(self):
        result = pr.analyze({
            "schema_version": 1,
            "runs": [{"id": "r1", "statistics": {"latency": {"statistic": "p95", "value": 90, "unit": "ms"}}}],
            "slos": [{"metric": "latency", "statistic": "p95", "value": 100, "unit": "ms"}],
        })
        check = result["slo_checks"][0]
        self.assertEqual(check["status"], "PASS")
        self.assertEqual(check["source"], "reported_run_statistic")
        self.assertNotIn("good", check)

    def test_ratio_counters_and_error_budget_inputs(self):
        result = pr.analyze({
            "schema_version": 1,
            "runs": [{"id": "r1", "counters": {"good": 999, "total": 1000}}],
            "slos": [{"name": "availability", "mode": "ratio", "good_counter": "good", "total_counter": "total", "value": 0.999, "operator": ">="}],
        })
        self.assertEqual(result["slo_checks"][0]["status"], "PASS")
        self.assertEqual(result["slo_checks"][0]["bad"], 1)

    def test_config_differences_are_reported_without_causal_claim(self):
        result = pr.analyze({
            "schema_version": 1,
            "runs": [{"id": "a", "config": {"workers": 2}}, {"id": "b", "config": {"workers": 3}}],
        })
        diff = result["config_differences"][0]
        self.assertFalse(diff["config_equal"])
        self.assertEqual(diff["changed"][0]["key"], "workers")
        self.assertIn("do not prove causality", result["limitations"][2])

    def test_comparison_reports_descriptive_delta(self):
        result = pr.analyze({
            "schema_version": 1,
            "runs": [
                {"id": "before", "statistics": {"latency": {"statistic": "p95", "value": 100, "unit": "ms"}}},
                {"id": "after", "statistics": {"latency": {"statistic": "p95", "value": 80, "unit": "ms"}}},
            ],
            "comparisons": [{"baseline_run": "before", "candidate_run": "after", "metrics": ["latency"]}],
        })
        comparison = result["comparisons"][0]["metrics"][0]
        self.assertEqual(comparison["absolute_change"], -20)
        self.assertEqual(comparison["percent_change"], -20)
        self.assertIn("causality are not inferred", result["comparisons"][0]["note"])

    def test_reconciliation_counts_and_event_ids(self):
        result = pr.analyze({
            "schema_version": 1,
            "reconciliations": [{"name": "count", "expected": 3, "actual": 2}],
            "event_reconciliations": [{"name": "ids", "expected_ids": ["a", "b"], "actual_ids": ["a", "a", "c"]}],
        })
        self.assertFalse(result["reconciliations"][0]["match"])
        self.assertEqual(result["reconciliations"][0]["delta"], -1)
        self.assertEqual(result["reconciliations"][1]["missing"], ["b"])
        self.assertEqual(result["reconciliations"][1]["unexpected"], ["c"])
        self.assertEqual(result["reconciliations"][1]["duplicates"], ["a"])

    def test_histogram_upper_bound_and_invalid_monotonic_counts(self):
        valid = pr._histograms([{"name": "h", "unit": "ms", "count": 100, "percentiles": [95], "buckets": [{"le": 50, "count": 80}, {"le": 100, "count": 97}, {"le": None, "count": 100}]}])[0]
        self.assertTrue(valid["valid"])
        self.assertEqual(valid["quantile_upper_bounds"]["p95_upper_bound"], 100)
        self.assertIn("upper bound", valid["note"])
        invalid = pr._histograms([{"name": "bad", "count": 5, "buckets": [{"le": 10, "count": 4}, {"le": 20, "count": 3}, {"le": None, "count": 5}]}])[0]
        self.assertFalse(invalid["valid"])
        self.assertIn("non-decreasing", invalid["errors"][0])

    def test_reported_value_check(self):
        result = pr.analyze({
            "schema_version": 1,
            "reported_values": [{"name": "p95", "reported": 10.2, "measured": 10.0, "tolerance": 0.1, "unit": "ms"}],
        })
        self.assertFalse(result["reported_value_checks"][0]["match"])

    def test_csv_raw_samples_and_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "samples.csv"
            with data.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["run_id", "metric", "value", "unit"])
                writer.writeheader()
                writer.writerows([
                    {"run_id": "r1", "metric": "latency", "value": "50", "unit": "ms"},
                    {"run_id": "r1", "metric": "latency", "value": "120", "unit": "ms"},
                ])
            config = root / "config.json"
            config.write_text(json.dumps({"slos": [{"metric": "latency", "statistic": "p95", "value": 100, "unit": "ms"}]}), encoding="utf-8")
            document = pr._load_csv(data, config)
            result = pr.analyze(document)
            self.assertEqual(result["run_summaries"][0]["metrics"]["latency"]["count"], 2)
            self.assertEqual(result["slo_checks"][0]["status"], "MISS")

    def test_bad_schema_and_units_are_not_silently_repaired(self):
        with self.assertRaises(pr.InputError):
            pr.analyze({"schema_version": 2, "runs": []})
        with self.assertRaises(pr.InputError):
            pr.analyze({"schema_version": 1, "runs": [{"id": "x", "samples": {"m": {"unit": "ms", "values": [float("nan")]}}}]})


if __name__ == "__main__":
    unittest.main()
