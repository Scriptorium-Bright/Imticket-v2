# E03 Performance Review

## Executive Summary

- **Purpose:** Compare booking-confirmation and bulk-email latency under a configured booking load of 8 journeys/s for 40 seconds and synthetic email load of 1,000/s for 40 seconds (`inputs/E03.md`, workload table).
- **Key result:** The split-queue run reports booking-email p95 of 0.372 s, within the 10 s target, while the shared-queue run reports 261.815 s, far above it. The split-queue run also reports a booking-reserve p95 of 90.641 ms (within 100 ms) and bulk-email p95 of 308.792 s (above 300 s). (`inputs/E03.json`, `runs[0..1].statistics`; targets in `slos[0..2]`.)
- **Material issue:** These are single runs at different times, with important configuration and environment details missing for the shared-queue run. The observations do not establish that queue separation alone caused the booking-email change. The bulk-email objective is not met in the split-queue run.
- **Decision:** **NEEDS_MORE_EVIDENCE** before adopting the topology as an overall solution. The split-queue result is promising for booking-email latency under this workload, but it does not meet all listed latency targets and is not a controlled comparison.

## Experiment Validity

| Dimension | Shared queue (`shared-queue`) | Split queue (`split-queue`) | Review |
|---|---|---|---|
| Queue topology | Shared queue | Booking and bulk queues separated | Intended configuration difference (`inputs/E03.json`, each run's `config.queue_topology`) |
| Configured workload | 8 journeys/s × 40 s; 1,000 synthetic emails/s × 40 s | Same stated workload | Nominally matched (`inputs/E03.md`, workload table); achieved booking starts/completions and email processing counts are not reported |
| App/MySQL limits | Not recorded | App 2 vCPU; MySQL 1.25 vCPU | Resource comparability cannot be established (`inputs/E03.json`, `runs[*].config`) |
| Email consumers | Not recorded | 1 booking-email consumer; 2 bulk-email consumers | Consumer capacity is not comparable or isolatable (`inputs/E03.json`, `runs[*].config`) |
| Time, repetitions, version, data and warm-up | Different run time; details not provided | Different run time; details not provided | One result per condition; no repeated-run variability or same-time controls are available (`inputs/E03.md`) |
| Generator, test path, actual work and drops | Not provided | Not provided | Offered/started/completed/dropped work cannot be fully reconciled |
| Queue sampling | Maximum sampled ready count 37,913 | Maximum sampled ready count 0 | These are sample maxima; sampling interval and coverage are unspecified (`inputs/E03.json`, `runs[*].statistics.booking_queue_ready_sample_max`) |
| Email boundary and outcomes | Acceptance counter only | Acceptance counter only | 40,000/40,000 synthetic emails accepted in each run. Acceptance does not establish consumer completion or recipient delivery (`inputs/E03.json`, `runs[*].counters`) |

The reported workloads and acceptance counts match on paper, but queue topology, resource limits, consumer counts, and unreported conditions may differ. The comparison supports reporting the two run results, not a causal before/after claim about topology alone.

## SLO Evaluation

These are comparisons of reported run-level p95 values with the project targets. Raw event samples, the exact eligible population, and precise start/end boundaries are absent, so event-level good/total ratios and a production-window SLI cannot be calculated. A run-summary pass does not establish that 95% of a known eligible event population met the target.

| Metric | Target | Observed | Status | Evidence |
|---|---:|---|---|---|
| Booking-confirmation email p95 | ≤10 s | Shared: 261.815 s; split: 0.372 s | **MISS** shared; **PASS** split, as reported run summaries | `inputs/E03.json`, `slos[0]`, `runs[0..1].statistics.booking_email_p95` |
| Bulk-email p95 | ≤300 s | Shared: no numeric value; split: 308.792 s | **NOT EVALUABLE** shared; **MISS** split, as reported run summary | `inputs/E03.json`, `slos[1]`, `runs[1].statistics.bulk_email_p95`; `inputs/E03.md` says the shared-run value is unavailable |
| Normal booking-reserve p95 | ≤100 ms | Shared: 57.27 ms; split: 90.641 ms | **PASS** both, as reported run summaries | `inputs/E03.json`, `slos[2]`, `runs[0..1].statistics.booking_reserve_p95` |
| Email acceptance count | No latency target stated | 40,000 accepted / 40,000 offered in each run | **NO TARGET**; acceptance count only | `inputs/E03.json`, `runs[0..1].counters` |

No data is provided to evaluate integrity invariants such as duplicate or missing bookings, or to confirm actual email completion or delivery.

## Findings

1. **High — Booking-email latency differs sharply between the observed runs.** The reported p95 is 261.815 s for shared queue and 0.372 s for split queue; the latter is below the 10 s project target, while the former is not (`inputs/E03.json`, `runs[*].statistics.booking_email_p95`, `slos[0]`). The maximum sampled booking-queue ready count is 37,913 in the shared run and 0 in the split run (`inputs/E03.json`, `runs[*].statistics.booking_queue_ready_sample_max`). This is **Observed**. Queue separation reducing contention is a plausible explanation, but is only a **Hypothesis**: run conditions and consumer/resource configuration are not controlled or fully recorded. The metric boundary, completion population, queue sampling interval, and repeatability remain unknown.

2. **High — The split-queue run misses the bulk-email latency target.** Its reported p95 is 308.792 s against a target of 300 s, a reported run-summary miss of 8.792 s (`inputs/E03.json`, `runs[1].statistics.bulk_email_p95`, `slos[1]`). This is **Observed**. No shared-queue bulk-email p95 is available, so the evidence cannot show whether this outcome improved or worsened. The measured endpoint and completion population are not specified.

3. **Medium — Booking-reserve latency is higher in the split run, though both reported p95 values meet the target.** The value changes from 57.27 ms to 90.641 ms, an increase of 33.371 ms; both are below 100 ms (`inputs/E03.json`, `runs[*].statistics.booking_reserve_p95`, `slos[2]`). This is **Observed**, not proof of a topology trade-off, because the runs are not controlled and no resource saturation or request-level traces are supplied. The split result has less headroom to the stated target in this run.

4. **Medium — Equal synthetic acceptance counts do not demonstrate equal processing or delivery.** Each run records 40,000 accepted from 40,000 offered (`inputs/E03.json`, `runs[*].counters`). This is **Observed** at the acceptance boundary only. Started, completed, failed, retried, dropped, and delivered counts are missing, so processing success and end-to-end email behavior are **Not provided**.

## Trade-off

| Outcome | Observed result | Interpretation |
|---|---|---|
| Booking-confirmation email | Reported p95 falls from 261.815 s to 0.372 s; sampled ready maximum falls from 37,913 to 0 | Strongly favorable split-run observation, but not attributable to queue topology alone on this evidence |
| Bulk email | Split-run p95 is 308.792 s against ≤300 s; shared-run numeric result is unavailable | Split-run target miss; relative effect is unknown |
| Booking reserve | Reported p95 rises from 57.27 ms to 90.641 ms; both meet ≤100 ms | A measured regression between runs, with confounding conditions; no target miss in either summary |
| Resources and operations | Split run records 2 app vCPU, 1.25 MySQL vCPU, one booking consumer and two bulk consumers; shared values are absent | Cost, capacity efficiency, and operational complexity cannot be compared |
| Reliability and integrity | Only synthetic-email acceptance is reported | Error rates, retries, missing/duplicate effects, recovery, and final delivery are unknown |

## Decision

**NEEDS_MORE_EVIDENCE** to decide whether to adopt split queues as the overall solution. Under the split-run conditions, the reported booking-email and booking-reserve p95 values meet their project targets, but the bulk-email p95 misses its target. Since the experiment is not controlled, the booking-email improvement cannot yet be assigned to queue separation. This decision applies only to the stated workload and available run summaries; it is not a production SLO-compliance finding.

## Next Steps

1. **Run a controlled shared-versus-split comparison.**
   - **Hypothesis:** Separating booking and bulk queues reduces booking-email queueing while keeping booking-reserve latency within its target and allowing bulk-email p95 to meet its target.
   - **Primary changed variable:** Queue topology only.
   - **Controls:** Hold application and database limits, consumer counts/capacity, software version, data, generator path, workload, warm-up, duration, and external gateway constant. Repeat both conditions in an interleaved order; record failed or interrupted runs and any exclusion reason.
   - **Measurements:** Capture raw or event-level booking-email, bulk-email, and booking-reserve durations with defined start/end boundaries; offered, started, completed, failed, retried, and dropped work; queue depth/age over time; consumer throughput; resource utilization and waits; and booking/email integrity outcomes. Record generator utilization and the exact synthetic gateway boundary.
   - **Success condition:** Both email p95 targets (booking ≤10 s and bulk ≤300 s) and booking-reserve p95 ≤100 ms are met in the repeated runs for the stated workload, with no identified integrity failures. Report run-level summaries separately from event-level SLI calculations.
   - **Stop condition:** Stop this comparison if either required p95 target is missed or an integrity failure occurs; retain the result and investigate the corresponding queue or processing stage before expanding the test. If all targets and integrity checks pass consistently, stop further optimization for this workload unless a concrete additional requirement is identified.
