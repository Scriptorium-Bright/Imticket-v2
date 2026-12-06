#!/usr/bin/env python3
"""Deterministic checks for structured performance-review evidence (stdlib only)."""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

TIME_TO_MS = {
    "ns": 1e-6,
    "us": 1e-3,
    "µs": 1e-3,
    "μs": 1e-3,
    "ms": 1.0,
    "s": 1_000.0,
    "sec": 1_000.0,
    "seconds": 1_000.0,
    "min": 60_000.0,
    "m": 60_000.0,
}


class InputError(ValueError):
    pass


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise InputError(f"{label} must be finite")
    return number


def normalize(value: float, unit: str | None) -> tuple[float, str | None]:
    if unit is None:
        return value, None
    factor = TIME_TO_MS.get(unit.strip().lower())
    if factor is None:
        return value, unit
    return value * factor, "ms"


def nearest_rank(values: list[float], percentile: float) -> float:
    if not values:
        raise InputError("percentile requires at least one sample")
    if not 0 < percentile <= 100:
        raise InputError("percentile must be in (0, 100]")
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile / 100.0 * len(ordered)))
    return ordered[rank - 1]


def compare(value: float, target: float, operator: str) -> bool:
    if operator in ("<=", "le"):
        return value <= target
    if operator in ("<", "lt"):
        return value < target
    if operator in (">=", "ge"):
        return value >= target
    if operator in (">", "gt"):
        return value > target
    if operator in ("==", "eq"):
        return value == target
    raise InputError(f"unsupported comparison operator: {operator}")


def _validate_document(document: Any) -> dict[str, Any]:
    if not isinstance(document, dict):
        raise InputError("input root must be a JSON object")
    if document.get("schema_version") != 1:
        raise InputError("schema_version must be 1")
    runs = document.get("runs", [])
    if not isinstance(runs, list):
        raise InputError("runs must be a list")
    seen: set[str] = set()
    for index, run in enumerate(runs):
        label = f"runs[{index}]"
        if not isinstance(run, dict) or not isinstance(run.get("id"), str) or not run["id"]:
            raise InputError(f"{label}.id must be a non-empty string")
        if run["id"] in seen:
            raise InputError(f"duplicate run id: {run['id']}")
        seen.add(run["id"])
        for group in ("samples", "statistics", "counters", "config"):
            value = run.get(group, {})
            if not isinstance(value, dict):
                raise InputError(f"{label}.{group} must be an object")
        for metric, sample in run.get("samples", {}).items():
            if not isinstance(sample, dict) or not isinstance(sample.get("values"), list):
                raise InputError(f"{label}.samples.{metric} requires a values list")
            if not sample["values"]:
                raise InputError(f"{label}.samples.{metric}.values must not be empty")
            for i, value in enumerate(sample["values"]):
                _finite_number(value, f"{label}.samples.{metric}.values[{i}]")
    for group in ("slos", "comparisons", "reconciliations", "event_reconciliations", "histograms", "reported_values"):
        if group in document and not isinstance(document[group], list):
            raise InputError(f"{group} must be a list")
    return document


def _load_json(path: Path) -> dict[str, Any]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"cannot read JSON input {path}: {exc}") from exc
    return _validate_document(document)


def _load_csv(path: Path, config_path: Path | None) -> dict[str, Any]:
    runs: dict[str, dict[str, Any]] = {}
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            required = {"run_id", "metric", "value", "unit"}
            if reader.fieldnames is None or not required.issubset(reader.fieldnames):
                raise InputError("CSV requires columns: run_id, metric, value, unit")
            for line_number, row in enumerate(reader, start=2):
                run_id = (row.get("run_id") or "").strip()
                metric = (row.get("metric") or "").strip()
                unit = (row.get("unit") or "").strip() or None
                if not run_id or not metric:
                    raise InputError(f"CSV line {line_number}: run_id and metric are required")
                try:
                    value = float(row["value"])
                except (TypeError, ValueError) as exc:
                    raise InputError(f"CSV line {line_number}: value must be numeric") from exc
                _finite_number(value, f"CSV line {line_number}.value")
                run = runs.setdefault(run_id, {"id": run_id, "config": {}, "samples": {}, "statistics": {}, "counters": {}})
                metric_data = run["samples"].setdefault(metric, {"unit": unit, "values": []})
                if metric_data["unit"] != unit:
                    raise InputError(f"CSV line {line_number}: mixed units for {run_id}/{metric}")
                metric_data["values"].append(value)
    except OSError as exc:
        raise InputError(f"cannot read CSV input {path}: {exc}") from exc

    document: dict[str, Any] = {"schema_version": 1, "runs": list(runs.values())}
    if config_path is not None:
        try:
            settings = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise InputError(f"cannot read config JSON {config_path}: {exc}") from exc
        if not isinstance(settings, dict):
            raise InputError("CSV config root must be a JSON object")
        document.update(settings)
        run_configs = settings.get("run_configs", {})
        if not isinstance(run_configs, dict):
            raise InputError("run_configs must be an object")
        for run in document["runs"]:
            if run["id"] in run_configs:
                run["config"] = run_configs[run["id"]]
    return _validate_document(document)


def _normalize_sample(sample: dict[str, Any]) -> tuple[list[float], str | None]:
    unit = sample.get("unit")
    if unit is not None and not isinstance(unit, str):
        raise InputError("unit must be a string")
    normalized = [normalize(_finite_number(v, "sample"), unit) for v in sample["values"]]
    units = {u for _, u in normalized}
    if len(units) != 1:
        raise InputError("sample unit normalization produced inconsistent units")
    return [v for v, _ in normalized], next(iter(units))


def _summarize_runs(runs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    summaries: list[dict[str, Any]] = []
    run_by_id: dict[str, dict[str, Any]] = {}
    for run in runs:
        result: dict[str, Any] = {"id": run["id"], "config": run.get("config", {}), "metrics": {}}
        for metric, sample in run.get("samples", {}).items():
            values, unit = _normalize_sample(sample)
            result["metrics"][metric] = {
                "source": "raw_samples",
                "unit": unit,
                "count": len(values),
                "min": min(values),
                "max": max(values),
                "p50_nearest_rank": nearest_rank(values, 50),
                "p95_nearest_rank": nearest_rank(values, 95),
                "p99_nearest_rank": nearest_rank(values, 99),
            }
        for metric, statistic in run.get("statistics", {}).items():
            if metric in result["metrics"]:
                raise InputError(f"run {run['id']} has both raw samples and summary for {metric}")
            if not isinstance(statistic, dict) or not isinstance(statistic.get("statistic"), str):
                raise InputError(f"run {run['id']}.statistics.{metric} requires statistic")
            value = _finite_number(statistic.get("value"), f"run {run['id']}.{metric}.value")
            value, unit = normalize(value, statistic.get("unit"))
            result["metrics"][metric] = {
                "source": "reported_run_statistic",
                "statistic": statistic["statistic"],
                "value": value,
                "unit": unit,
            }
        result["counters"] = run.get("counters", {})
        summaries.append(result)
        run_by_id[run["id"]] = run
    return summaries, run_by_id


def _slo_results(slos: list[dict[str, Any]], summaries: list[dict[str, Any]], source_runs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for index, slo in enumerate(slos):
        if not isinstance(slo, dict):
            raise InputError(f"slos[{index}] must be an object")
        name = slo.get("name", slo.get("metric", f"slo-{index + 1}"))
        operator = slo.get("operator", "<=")
        target = _finite_number(slo.get("value"), f"slo {name}.value")
        target, target_unit = normalize(target, slo.get("unit"))
        statistic_name = slo.get("statistic", "p95")
        mode = slo.get("mode", "threshold")
        for summary in summaries:
            run_id = summary["id"]
            out: dict[str, Any] = {"name": name, "run_id": run_id, "target": {"operator": operator, "value": target, "unit": target_unit, "statistic": statistic_name}}
            if mode == "ratio":
                run = source_runs[run_id]
                good_key = slo.get("good_counter")
                total_key = slo.get("total_counter")
                if not good_key or not total_key:
                    raise InputError(f"SLO {name}: ratio mode requires good_counter and total_counter")
                counters = run.get("counters", {})
                total = _finite_number(counters.get(total_key), f"run {run_id}.{total_key}")
                good = _finite_number(counters.get(good_key), f"run {run_id}.{good_key}")
                if total <= 0 or good < 0 or good > total:
                    raise InputError(f"SLO {name}: invalid good/total counters in run {run_id}")
                ratio = good / total
                out.update({"source": "event_counters", "good": int(good), "total": int(total), "bad": int(total-good), "sli": ratio, "status": "PASS" if compare(ratio, target, operator) else "MISS"})
            else:
                metric = slo.get("metric")
                if not metric:
                    raise InputError(f"SLO {name}: metric is required")
                observed = summary["metrics"].get(metric)
                if observed is None:
                    out.update({"status": "NOT_EVALUABLE", "reason": f"metric {metric} is missing"})
                elif observed.get("source") == "raw_samples":
                    original = source_runs[run_id]["samples"][metric]
                    values, unit = _normalize_sample(original)
                    if unit != target_unit:
                        raise InputError(f"SLO {name}: metric unit {unit!r} does not match target unit {target_unit!r}")
                    percentile = float(statistic_name[1:]) if statistic_name.startswith("p") else None
                    if percentile is None:
                        raise InputError(f"SLO {name}: threshold mode statistic must be p50/p95/p99")
                    quantile = nearest_rank(values, percentile)
                    good_count = sum(compare(v, target, operator) for v in values)
                    ratio = good_count / len(values)
                    out.update({"source": "raw_samples", "observed_statistic": quantile, "good": good_count, "total": len(values), "bad": len(values)-good_count, "sli": ratio, "status": "PASS" if compare(quantile, target, operator) else "MISS"})
                else:
                    if observed.get("statistic") != statistic_name:
                        out.update({"status": "NOT_EVALUABLE", "reason": "reported statistic does not match target statistic"})
                    elif observed.get("unit") != target_unit:
                        raise InputError(f"SLO {name}: statistic unit does not match target unit")
                    else:
                        value = observed["value"]
                        out.update({"source": "reported_run_statistic", "observed_statistic": value, "status": "PASS" if compare(value, target, operator) else "MISS", "note": "run-summary check; not an event-level SLI"})
            results.append(out)
    return results


def _config_differences(summaries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(summaries) < 2:
        return []
    base = summaries[0]
    diffs = []
    for run in summaries[1:]:
        keys = sorted(set(base["config"]) | set(run["config"]))
        changed = [{"key": key, "baseline": base["config"].get(key), "candidate": run["config"].get(key)} for key in keys if base["config"].get(key) != run["config"].get(key)]
        diffs.append({"baseline_run": base["id"], "candidate_run": run["id"], "changed": changed, "config_equal": not changed})
    return diffs


def _comparisons(items: list[dict[str, Any]], summaries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {run["id"]: run for run in summaries}
    results = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise InputError(f"comparisons[{index}] must be an object")
        base_id, candidate_id = item.get("baseline_run"), item.get("candidate_run")
        if base_id not in by_id or candidate_id not in by_id:
            raise InputError(f"comparisons[{index}] references an unknown run")
        base, candidate = by_id[base_id], by_id[candidate_id]
        metrics = item.get("metrics") or sorted(set(base["metrics"]) & set(candidate["metrics"]))
        if not isinstance(metrics, list):
            raise InputError(f"comparisons[{index}].metrics must be a list")
        metric_results = []
        for metric in metrics:
            before, after = base["metrics"].get(metric), candidate["metrics"].get(metric)
            if before is None or after is None:
                metric_results.append({"metric": metric, "status": "NOT_EVALUABLE", "reason": "metric is missing from one run"})
                continue
            if before.get("unit") != after.get("unit"):
                metric_results.append({"metric": metric, "status": "NOT_EVALUABLE", "reason": "units differ"})
                continue
            if before.get("source") == "raw_samples":
                if after.get("source") != "raw_samples":
                    metric_results.append({"metric": metric, "status": "NOT_EVALUABLE", "reason": "statistic sources differ"})
                    continue
                statistic = item.get("statistic", "p95")
                key = f"{statistic}_nearest_rank"
                before_value, after_value = before.get(key), after.get(key)
            else:
                if after.get("source") != "reported_run_statistic" or before.get("statistic") != after.get("statistic"):
                    metric_results.append({"metric": metric, "status": "NOT_EVALUABLE", "reason": "statistic sources or types differ"})
                    continue
                if before.get("statistic") != item.get("statistic", before.get("statistic")):
                    metric_results.append({"metric": metric, "status": "NOT_EVALUABLE", "reason": "requested statistic does not match input"})
                    continue
                before_value, after_value = before["value"], after["value"]
            delta = after_value - before_value
            metric_results.append({"metric": metric, "statistic": item.get("statistic", before.get("statistic", "p95")), "unit": before.get("unit"), "baseline": before_value, "candidate": after_value, "absolute_change": delta, "percent_change": (delta / before_value * 100.0) if before_value != 0 else None})
        results.append({"baseline_run": base_id, "candidate_run": candidate_id, "metrics": metric_results, "note": "change is descriptive; direction and causality are not inferred"})
    return results


def _reconcile(document: dict[str, Any]) -> list[dict[str, Any]]:
    results = []
    for index, item in enumerate(document.get("reconciliations", [])):
        if not isinstance(item, dict):
            raise InputError(f"reconciliations[{index}] must be an object")
        expected = _finite_number(item.get("expected"), f"reconciliations[{index}].expected")
        actual = _finite_number(item.get("actual"), f"reconciliations[{index}].actual")
        results.append({"name": item.get("name", f"count-{index+1}"), "expected": expected, "actual": actual, "delta": actual-expected, "match": actual == expected})
    for index, item in enumerate(document.get("event_reconciliations", [])):
        if not isinstance(item, dict) or not isinstance(item.get("expected_ids"), list) or not isinstance(item.get("actual_ids"), list):
            raise InputError(f"event_reconciliations[{index}] requires expected_ids and actual_ids lists")
        expected = item["expected_ids"]
        actual = item["actual_ids"]
        expected_set, actual_set = set(expected), set(actual)
        dup = sorted({x for x in actual if actual.count(x) > 1}, key=str)
        results.append({"name": item.get("name", f"events-{index+1}"), "expected_count": len(expected), "actual_count": len(actual), "missing": sorted(expected_set-actual_set, key=str), "unexpected": sorted(actual_set-expected_set, key=str), "duplicates": dup, "match": expected_set == actual_set and not dup})
    return results


def _histograms(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = []
    for index, hist in enumerate(items):
        if not isinstance(hist, dict) or not isinstance(hist.get("buckets"), list) or not hist["buckets"]:
            raise InputError(f"histograms[{index}] requires non-empty buckets")
        errors = []
        normalized = []
        unit = hist.get("unit")
        for i, bucket in enumerate(hist["buckets"]):
            if not isinstance(bucket, dict) or "count" not in bucket or "le" not in bucket:
                raise InputError(f"histograms[{index}].buckets[{i}] requires le and count")
            count = _finite_number(bucket["count"], f"histograms[{index}].buckets[{i}].count")
            if count < 0 or not count.is_integer():
                errors.append(f"bucket {i} count must be a non-negative integer")
            boundary = bucket["le"]
            if boundary is not None:
                boundary = _finite_number(boundary, f"histograms[{index}].buckets[{i}].le")
                boundary, unit = normalize(boundary, unit)
            normalized.append({"le": boundary, "count": int(count)})
        finite_boundaries = [b["le"] for b in normalized if b["le"] is not None]
        if finite_boundaries != sorted(finite_boundaries) or len(set(finite_boundaries)) != len(finite_boundaries):
            errors.append("bucket boundaries must be strictly increasing")
        counts = [b["count"] for b in normalized]
        if counts != sorted(counts):
            errors.append("cumulative bucket counts must be non-decreasing")
        if any(b["le"] is None for b in normalized[:-1]):
            errors.append("+Inf bucket must be last")
        declared_count = hist.get("count")
        if declared_count is not None:
            declared_count = _finite_number(declared_count, f"histograms[{index}].count")
            if counts[-1] != declared_count:
                errors.append("last cumulative bucket count must match histogram count")
        quantiles = {}
        if not errors:
            total = int(declared_count if declared_count is not None else counts[-1])
            for percentile in hist.get("percentiles", [95]):
                p = _finite_number(percentile, "histogram percentile")
                if not 0 < p <= 100 or total <= 0:
                    errors.append("histogram percentile requires 0<p<=100 and a positive count")
                    break
                rank = max(1, math.ceil(p / 100 * total))
                selected = next((b for b in normalized if b["count"] >= rank), None)
                quantiles[f"p{p:g}_upper_bound"] = selected["le"] if selected else None
        results.append({"name": hist.get("name", f"histogram-{index+1}"), "unit": unit, "valid": not errors, "errors": errors, "buckets": normalized, "quantile_upper_bounds": quantiles, "note": "bucket upper bound, not an exact request percentile" if quantiles else None})
    return results


def _reported_checks(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise InputError(f"reported_values[{index}] must be an object")
        reported = _finite_number(item.get("reported"), f"reported_values[{index}].reported")
        measured = _finite_number(item.get("measured"), f"reported_values[{index}].measured")
        tolerance = _finite_number(item.get("tolerance", 0), f"reported_values[{index}].tolerance")
        if tolerance < 0:
            raise InputError("reported-value tolerance cannot be negative")
        difference = reported - measured
        results.append({"name": item.get("name", f"reported-value-{index+1}"), "reported": reported, "measured": measured, "difference": difference, "tolerance": tolerance, "match": abs(difference) <= tolerance, "unit": item.get("unit")})
    return results


def analyze(document: dict[str, Any]) -> dict[str, Any]:
    document = _validate_document(document)
    summaries, source_runs = _summarize_runs(document.get("runs", []))
    histograms = _histograms(document.get("histograms", []))
    return {
        "schema_version": 1,
        "run_summaries": summaries,
        "slo_checks": _slo_results(document.get("slos", []), summaries, source_runs),
        "config_differences": _config_differences(summaries),
        "comparisons": _comparisons(document.get("comparisons", []), summaries),
        "reconciliations": _reconcile(document),
        "histograms": histograms,
        "reported_value_checks": _reported_checks(document.get("reported_values", [])),
        "limitations": [
            "Run-level percentiles are not pooled across runs.",
            "Summary-only SLO checks do not provide event-level SLI ratios.",
            "Observed differences and config changes do not prove causality.",
            "No missing samples, events, or metrics are imputed.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="schema-v1 JSON input")
    parser.add_argument("--csv", action="store_true", help="interpret input as raw-sample CSV")
    parser.add_argument("--config", type=Path, help="optional JSON settings for CSV input (SLOs, run_configs, reconciliations)")
    args = parser.parse_args(argv)
    try:
        document = _load_csv(args.input, args.config) if args.csv else _load_json(args.input)
        result = analyze(document)
    except InputError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if any(not h["valid"] for h in result["histograms"]) or any(not c.get("match", True) for c in result["reconciliations"]) or any(not c["match"] for c in result["reported_value_checks"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
