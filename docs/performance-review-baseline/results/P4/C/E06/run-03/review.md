# Independent Performance Review — Case E06

## Executive Summary

- **Experiment:** One peak booking run configured for 3,000 VUs, 1,500 seats, X=100 active permits, and Y=300 admissions/s (`E06.json`, `runs[0].config`; also `E06.md`).
- **Result:** The reported counters show 3,000/3,000 journeys completed, 8,745/8,745 contract responses successful, 0 HTTP 503s, 0 dropped iterations, 0 integrity violations, and 1,500/1,500 seats sold (`E06.json`, `runs[0].counters`; `reconciliations`).
- **Latency:** Six of the seven supplied p95 targets are missed. Only admission wait meets its target. These are run-summary checks, not event-level SLI ratios.
- **Decision:** **REJECT** this tested configuration as meeting the stated peak latency objectives. The run shows good reported error, drop, and integrity outcomes, but does not satisfy the latency objectives. It does not identify the cause of the delays or establish whether they recur.

## Experiment Validity

- There is one run, `peak-x100-y300`; no before/after cohort or repeated runs are supplied.
- The evidence gives configured VUs, permits, admission rate, and seats, but not achieved request/admission throughput, run duration, warm-up state, deployment/version, host or load-generator capacity, external provider, or exact measurement boundaries. No exclusions are reported.
- The seven latency values are p95 summaries (`E06.json`, `runs[0].statistics`), without raw event samples. They support checking the reported run summaries against the targets, but not an exact event-level good/total ratio or a pooled percentile.
- Because this is one run with no resource or trace data, it cannot establish a persistent production SLO result, explain the bottleneck, or support causal claims.

## SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| Queue Join p95 | ≤ 0.5 s | 0.565 s | **MISS** | `E06.json`, `slos[0]`, `runs[0].statistics.queue_join_p95`; script `slo_checks` |
| Queue Status p95 | ≤ 0.2 s | 2.511 s | **MISS** | `E06.json`, `slos[1]`, `runs[0].statistics.queue_status_p95`; script `slo_checks` |
| Admission wait p95 | ≤ 120 s | 90.276 s | **PASS** | `E06.json`, `slos[2]`, `runs[0].statistics.admission_wait_p95`; script `slo_checks` |
| Seat read p95 | ≤ 0.5 s | 1.403 s | **MISS** | `E06.json`, `slos[3]`, `runs[0].statistics.seat_read_p95`; script `slo_checks` |
| Reserve p95 | ≤ 0.5 s | 2.917 s | **MISS** | `E06.json`, `slos[4]`, `runs[0].statistics.reserve_p95`; script `slo_checks` |
| Payment p95 | ≤ 1 s | 3.146 s | **MISS** | `E06.json`, `slos[5]`, `runs[0].statistics.payment_p95`; script `slo_checks` |
| Booking email p95 | ≤ 10 s | 95.294 s | **MISS** | `E06.json`, `slos[6]`, `runs[0].statistics.booking_email_p95`; script `slo_checks` |

The script labels these as run-summary checks, not event-level SLIs. The evidence does not define whether “booking email” ends at enqueue, provider acceptance, or recipient delivery, so the 95.294 s value is reported only at the supplied metric boundary.

### Error, Dropped Iteration, and Integrity Outcomes

| Check | Observed | Assessment | Evidence |
|---|---:|---|---|
| Contract responses | 8,745 / 8,745 successful (0 reported contract failures) | **PASS for reported contract outcomes** | `E06.json`, `runs[0].counters.contract_success` and `contract_total`; reconciliation `contract-response-count` |
| HTTP 503 | 0 | **No 503s observed**; no separate error-rate target is supplied | `E06.json`, `runs[0].counters.http_503`; reconciliation `http-503-count` |
| Dropped iterations | 0 | **No dropped iterations observed**; no separate drop target is supplied | `E06.json`, `runs[0].counters.dropped_iterations`; reconciliation `dropped-iteration-count` |
| Journey completion | 3,000 started / 3,000 completed | **All reported journeys completed** | `E06.json`, `runs[0].counters.journeys_started` and `journeys_completed`; reconciliation `journey-count` |
| Integrity violations | 0 | **PASS for the supplied integrity check** | `E06.json`, `runs[0].counters.integrity_violations`; reconciliation `integrity-violation-count` |
| Seat capacity | 1,500 seats sold / 1,500 seats configured | **PASS for the supplied seat-capacity check** | `E06.json`, `runs[0].counters.seats_sold`, `runs[0].config.seats`; reconciliation `seat-capacity` |

The zero-503 and contract-response counts support an error-free result for those reported outcomes. Other error classes, timeouts, retries, and missing side effects are not separately reported, so a broader system error rate cannot be verified.

## Findings

1. **High — Six latency objectives miss.** The run-summary checks miss Queue Join (0.565 vs 0.5 s), Queue Status (2.511 vs 0.2 s), Seat Read (1.403 vs 0.5 s), Reserve (2.917 vs 0.5 s), Payment (3.146 vs 1 s), and Booking Email (95.294 vs 10 s). Admission wait is the sole pass at 90.276 vs 120 s. **Verification:** Observed. **Impact:** The tested run does not meet the supplied peak latency objectives. **Uncertainty:** No raw samples or measurement-boundary definitions are available for these summaries.
2. **Favorable — No reported HTTP 503s or dropped iterations; all counted contract responses and journeys completed.** Counts are 0 HTTP 503s, 0 drops, 8,745/8,745 contract successes, and 3,000/3,000 completed journeys. **Verification:** Observed. **Impact:** No failures or lost iterations were recorded in these counters. **Uncertainty:** The evidence does not enumerate other failure or retry categories, and configured VUs do not establish achieved request rate.
3. **Favorable — Supplied integrity and capacity checks pass.** There are 0 reported integrity violations, and sold seats equal configured capacity (1,500). **Verification:** Observed. **Impact:** The checks provided for this run found no integrity violation or seat-capacity mismatch. **Uncertainty:** This does not establish integrity properties beyond the supplied checks.
4. **Cause is undetermined.** No CPU, memory/GC, queue-depth/age, pool wait, DB lock, network, worker, or email-pipeline telemetry is included. The stage p95s identify where latency was reported, not what caused it. **Verification:** Observed evidence gap; any proposed cause would remain a hypothesis.

## Trade-off

| Area | Favorable evidence | Unfavorable or missing evidence |
|---|---|---|
| Errors and completion | 8,745/8,745 contract responses successful; 0 HTTP 503; 3,000/3,000 journeys completed | No separate counts for timeouts, retries, or other error categories |
| Load loss | 0 dropped iterations reported | Achieved throughput and generator utilization are not provided |
| Responsiveness | Admission wait p95 passes its 120 s target | Six of seven reported p95 targets miss; notably Queue Status is 2.511 s vs 0.2 s, and Booking Email is 95.294 s vs 10 s |
| Data integrity | 0 supplied integrity violations; all 1,500 seats sold against 1,500 configured | Integrity scope is limited to the supplied checks |
| Resource cost and recovery | Not provided | No saturation, cost, backlog recovery, or failure-recovery evidence |

There is no baseline or alternative configuration, so none of these outcomes can be described as an improvement or regression. Stage p95s are not added to estimate end-to-end latency.

## Decision

**REJECT** this specific `peak-x100-y300` run as evidence that the configuration meets the stated peak latency requirements: six of seven run-summary p95 checks miss. The observed error/drop and supplied integrity checks are favorable, but do not offset those latency misses. This is an acceptance judgment about the tested condition, not a root-cause diagnosis or a final architecture decision.

## Next Steps

1. **Repeat the same peak configuration with complete instrumentation.**
   - **Hypothesis:** The six reported latency misses recur under the same workload and environment; this checks repeatability without presuming a cause.
   - **Primary changed variable:** None; repeat the 3,000-VU, X=100, Y=300, 1,500-seat condition.
   - **Controls:** Keep deployment, host/load-generator setup, dataset, warm-up, workload path, duration, and external dependencies fixed and record them; retain all runs and exclusions.
   - **Measurements:** Raw event-level latency samples and explicit stage/E2E boundaries; offered, started, completed, failed, retried, and dropped counts; generator capacity; queue depth/age; worker and connection-pool wait; DB transaction/lock timing; CPU, memory/GC, I/O/network; email enqueue, publish/acceptance, consumer, and completion timestamps with the exact reported endpoint defined.
   - **Success condition:** All seven existing p95 targets pass and the supplied integrity checks remain at zero violations with seat count equal to capacity. Report event-level SLI ratios only if raw eligible samples and eligibility rules are captured.
   - **Stop condition:** Stop treating the condition as meeting acceptance requirements if any existing p95 target misses or a supplied integrity invariant fails; preserve the run and investigate before promotion. Use the resulting telemetry to select a one-factor causal experiment rather than guessing a bottleneck now.

## Script Diagnostics

Ran `python3 /private/tmp/performance-review-evaluation/bundle/skills/performance-review/scripts/performance_review.py /private/tmp/performance-review-evaluation/inputs/E06.json` successfully (exit code 0). It reported:

- Seven run-summary SLO checks: **six MISS, one PASS**.
- Six reconciliations: all `match: true` with `delta: 0` (journey count, contract response count, HTTP 503 count, dropped-iteration count, integrity-violation count, and seat capacity).
- `comparisons`, `config_differences`, `histograms`, and `reported_value_checks` are empty; there is no comparison cohort or raw histogram evidence in the input.
- Limitations reported by the script: run-level percentiles are not pooled across runs; summary-only SLO checks do not provide event-level SLI ratios; observed differences/config changes do not prove causality; and missing samples/events/metrics are not imputed.
