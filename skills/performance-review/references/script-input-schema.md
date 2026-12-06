# Deterministic helper input schema

The script `scripts/performance_review.py` uses Python standard library only. It never infers missing samples or makes causal judgments. It emits a JSON report and a nonzero exit for malformed input, invalid histograms, unmatched reconciliation, or reported-value checks outside the stated tolerance.

## JSON schema version 1

Minimal raw-sample input:

```json
{
  "schema_version": 1,
  "runs": [
    {"id": "run-1", "config": {"workers": 2},
     "samples": {"http_req_duration": {"unit": "ms", "values": [12, 20, 100]}}}
  ],
  "slos": [{"metric": "http_req_duration", "statistic": "p95", "operator": "<=", "value": 100, "unit": "ms"}]
}
```

Run summary input can use `statistics` instead of `samples`, for example `{"latency":{"statistic":"p95","value":95,"unit":"ms"}}`. Output explicitly marks this as a run-summary check and does not invent good/total event counts. For event ratio objectives, use `mode: "ratio"`, `good_counter`, and `total_counter` referring to the run's `counters` object.

Optional fields:

- `comparisons`: an explicit baseline/candidate run pair; reports absolute and relative changes for supplied summaries or raw-sample percentiles. Direction and causality are not inferred.
- `reconciliations`: numeric expected/actual count checks.
- `event_reconciliations`: `expected_ids` and `actual_ids` to report missing, unexpected, and duplicated IDs. Input IDs are retained in output; avoid putting personal or secret identifiers in a review bundle.
- `histograms`: cumulative `buckets` with `le` and `count`, optional declared `count`, unit, and percentiles. Buckets must be cumulative and ordered; output is an upper bucket bound, not an exact request percentile.
- `reported_values`: independently reported/measured value pairs and an explicitly supplied tolerance.

Time units ns, us, µs, μs, ms, s, sec, seconds, min, and m normalize to milliseconds. Other units remain unchanged and must match to compare. No percent/fraction conversion is assumed.

## CSV

Use `--csv samples.csv` for one raw sample per row with columns `run_id,metric,value,unit`. An optional `--config config.json` supplies `slos`, `run_configs`, reconciliations, histograms, and reported-value checks. Every row's values are treated as raw samples; do not feed a CSV of already-computed percentiles as if they were raw observations.

## Limits

- Percentiles use the nearest-rank method over the provided raw samples.
- Raw test samples are only as representative as the supplied population and labels.
- Summary-only checks cannot reconstruct the underlying distribution.
- Config differences, value deltas, and passing thresholds do not prove causes.
- Histogram quantiles are bucket upper bounds and lose within-bucket detail.
