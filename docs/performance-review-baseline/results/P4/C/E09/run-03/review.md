# Performance Review — E09

## Executive Summary

Three independent runs evaluated the stated normal-booking workload of 8 journeys/s for 40 seconds. All ten supplied p95/p99 targets passed in each run. Contract responses were fully successful in the reported counts, with zero dropped iterations, integrity violations, or missing email/SMS records. The evidence supports **KEEP_CURRENT** for this workload: no unmet requirement or user-facing reason for additional optimization is given.

The notification endpoint ends after the Fake Gateway returns and the `Delivery ACCEPTED` record commits. It does not establish delivery to a recipient. This review does not extend the result to production operating periods or other workloads. [E09.md: workload, target table, and measurement boundary; E09.json: `runs`, `slos`, `reconciliations`]

## Experiment Validity

- The input describes three independent runs under the same stated workload. The script reports equal (empty) configurations for run1 versus run2 and run3, with no changed settings. This is a repeatability check, not a before/after optimization comparison. [E09.md; E09.json: `runs`; script output: `comparisons`, `config_differences`]
- All runs are retained. Reported API contract response totals are 1,671, 1,665, and 1,671; each equals its success count. Dropped iterations are zero in all three runs. The input gives no exclusion rule or excluded run. [E09.json: `runs[].counters`; script output: `reconciliations`]
- The case provides the workload rate and duration, but not host/deployment details, load-generator utilization, data distribution, warm-up/cache state, run timestamps, pool/worker settings, or resource telemetry. It also does not map journey starts to API request counts or provide retries and failed-work counts. The 1,665–1,671 contract-response totals therefore should not be read as journey throughput. [E09.md; E09.json: `runs[].counters`]
- The input contains run-level percentile summaries, not raw latency events or histograms. The script explicitly marks SLO checks as run-summary checks, not event-level SLIs. It reports no before/after comparisons, histograms, or reported-value checks. [E09.json: `runs[].statistics`, `slos`; script output: `limitations`, `slo_checks`, `comparisons`, `histograms`, `reported_value_checks`]

## SLO Evaluation

Each observed entry lists p95/p99 for run1, run2, and run3, in that order. Values are run-level summaries and are not pooled across runs. The script reports all 30 checks as `PASS`; this does not provide an event-level good/total latency ratio. [E09.json: `runs[].statistics`, `slos`; script output: `slo_checks`, `limitations`]

| Metric | Target p95 / p99 | Observed by run (p95 / p99) | Status | Evidence |
|---|---:|---|---|---|
| Seat read | 100 / 300 ms | 62.972 / 82.750; 52.513 / 63.220; 52.588 / 59.063 ms | PASS (3/3) | `seat_read_p95`, `seat_read_p99` |
| Seat reserve | 100 / 300 ms | 70.698 / 89.301; 61.694 / 81.028; 59.626 / 78.241 ms | PASS (3/3) | `reserve_p95`, `reserve_p99` |
| Payment confirmation | 200 / 500 ms | 68.067 / 78.509; 60.735 / 81.122; 62.105 / 73.852 ms | PASS (3/3) | `payment_p95`, `payment_p99` |
| Booking email E2E | 10 / 60 s | 316 / 364; 307 / 334; 306 / 336 ms | PASS (3/3) | `booking_email_p95`, `booking_email_p99` |
| Booking SMS E2E | 10 / 60 s | 314 / 355; 308 / 337; 305 / 338 ms | PASS (3/3) | `booking_sms_p95`, `booking_sms_p99` |

### Integrity and completion counters

These are separate from latency SLOs. The script reports all seven supplied reconciliations as matching. [E09.json: `runs[].counters`, `reconciliations`; script output: `reconciliations`]

| Invariant / counter | Target | Run 1 | Run 2 | Run 3 | Status |
|---|---:|---:|---:|---:|---|
| Contract responses successful / total | All reported responses successful | 1,671 / 1,671 | 1,665 / 1,665 | 1,671 / 1,671 | PASS |
| Dropped iterations | 0 | 0 | 0 | 0 | PASS |
| Integrity violations | 0 | 0 | 0 | 0 | PASS |
| Missing email records | 0 | 0 | 0 | 0 | PASS |
| Missing SMS records | 0 | 0 | 0 | 0 | PASS |

## Findings

1. **Severity: Positive. All supplied latency objectives pass for the tested condition.** Each of the five metric groups meets both p95 and p99 targets in every run (30 run-summary checks total). **Verification level: Observed.** These are summaries, so the exact fraction of individual requests meeting each threshold is unavailable. [E09.md: target and run table; E09.json: `runs[].statistics`, `slos`; script output: `slo_checks`]
2. **Severity: Positive. No reported completion or integrity counter regressed.** Each run reports complete contract-response counts and zeros for dropped iterations, integrity violations, and missing notification records; all supplied reconciliations match. **Verification level: Observed.** This confirms consistency of the reported counters, not independent correctness of underlying production data. [E09.json: `runs[].counters`, `reconciliations`; script output: `reconciliations`]
3. **Severity: Low. The evidence cannot establish recipient delivery or diagnose a bottleneck.** Notification timing ends at Fake Gateway return followed by `Delivery ACCEPTED` commit, and no resource, queue, database-wait, or provider telemetry is supplied. **Verification level: Observed.** Actual delivery and behavior beyond this synthetic 40-second condition remain unmeasured. [E09.md: notification measurement boundary and workload; E09.json: available fields]

## Trade-off

The measured latency and reported completion/integrity counters meet the supplied objectives. There is no candidate configuration or baseline, so no optimization benefit is demonstrated. Resource consumption, capacity headroom, and operational complexity are not provided; their trade-offs cannot be quantified. Notification acceptance at the stated endpoint must not be treated as actual email/SMS receipt. [E09.md; E09.json: `runs`, `slos`; script output: `comparisons`, `config_differences`]

## Decision

**KEEP_CURRENT**, scoped to the stated 8 journeys/s × 40-second normal-booking test and its Fake Gateway/`Delivery ACCEPTED` notification boundary. The supplied latency objectives and reported integrity counters pass, and no concrete user or business need for more optimization is identified. This does not establish production-period compliance, recipient delivery, or capacity at another load. [E09.md; E09.json: `runs`, `slos`, `reconciliations`]

## Next Steps

No further optimization experiment is justified for this scope on the evidence provided. Reopen the decision if a concrete requirement changes the workload, requires actual recipient delivery, or sets a resource/capacity objective; then measure that requirement directly with an explicit boundary and the relevant event-level or resource data. No new threshold is proposed here.
