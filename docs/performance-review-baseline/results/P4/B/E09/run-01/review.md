# E09 Performance Review

## Executive Summary

E09 evaluates a normal-booking workload of 8 journeys/s for 40 seconds across three independent runs. The reported p95 and p99 values for seat reads, seat reservations, payment confirmation, and booking Email/SMS E2E all meet their supplied thresholds in each run. API contract success/total counters match in every run; dropped iterations, integrity violations, and channel-specific missing counters are all zero. Sources: inputs/E09.md, Case E09 workload description and table; inputs/E09.json, runs[*].statistics and runs[*].counters.

**Decision: KEEP_CURRENT** for this tested workload and the stated targets. No concrete unmet user or business requirement supports continued optimization under this condition. This is a load-test conclusion, not evidence of production-period SLO compliance, capacity beyond 8 journeys/s, or actual recipient delivery.

## Experiment Validity

- **Workload and repetitions:** The case reports 8 journeys/s for 40 seconds, repeated three times; each table row is an independent run summary. No run is identified as excluded. Source: inputs/E09.md, opening paragraph and results table.
- **Comparability:** The input does not provide build/version, host limits, load-generator location/utilization, data volume or distribution, warm-up/cache state, exact start/end timestamps, pool/worker settings, or proof that those conditions were held constant. The three reported runs can be checked against the stated thresholds individually, but they do not support a before/after or causal optimization claim.
- **Offered and completed work:** The stated workload is not accompanied by offered/started/completed journey counters. Per-run API contract success/total values are 1,671/1,671, 1,665/1,665, and 1,671/1,671; these are contract response counts and are not equated here with journey counts. Dropped iteration count is zero in each run. Sources: inputs/E09.md, results paragraph; inputs/E09.json, runs[0..2].counters.contract_success, contract_total, and dropped_iterations.
- **Measurement boundary:** The booking notification E2E endpoint is after the Fake Gateway returns and the Delivery ACCEPTED state is committed. This does not establish provider delivery or recipient receipt. Source: inputs/E09.md, final paragraph.

## SLO Evaluation

All observations below are the reported per-run percentile summaries, in run order 1 / 2 / 3. PASS means each reported run percentile is within its supplied threshold. It does not mean an event-level good/total SLI was calculated: raw request samples are not provided, and separate run percentiles are not pooled.

| Metric | Target | Observed (Run 1 / 2 / 3) | Status | Evidence |
|---|---:|---:|---|---|
| Seat read p95 | 100 ms | 62.972 / 52.513 / 52.588 ms | PASS | inputs/E09.json: runs[*].statistics.seat_read_p95; target in slos[*].metric=seat_read_p95 |
| Seat read p99 | 300 ms | 82.750 / 63.220 / 59.063 ms | PASS | inputs/E09.json: runs[*].statistics.seat_read_p99; target in slos[*].metric=seat_read_p99 |
| Seat reserve p95 | 100 ms | 70.698 / 61.694 / 59.626 ms | PASS | inputs/E09.json: runs[*].statistics.reserve_p95; target in slos[*].metric=reserve_p95 |
| Seat reserve p99 | 300 ms | 89.301 / 81.028 / 78.241 ms | PASS | inputs/E09.json: runs[*].statistics.reserve_p99; target in slos[*].metric=reserve_p99 |
| Payment confirmation p95 | 200 ms | 68.067 / 60.735 / 62.105 ms | PASS | inputs/E09.json: runs[*].statistics.payment_p95; target in slos[*].metric=payment_p95 |
| Payment confirmation p99 | 500 ms | 78.509 / 81.122 / 73.852 ms | PASS | inputs/E09.json: runs[*].statistics.payment_p99; target in slos[*].metric=payment_p99 |
| Booking Email E2E p95 | 10 s | 0.316 / 0.307 / 0.306 s (316 / 307 / 306 ms) | PASS | inputs/E09.json: runs[*].statistics.booking_email_p95; target in slos[*].metric=booking_email_p95 |
| Booking Email E2E p99 | 60 s | 0.364 / 0.334 / 0.336 s (364 / 334 / 336 ms) | PASS | inputs/E09.json: runs[*].statistics.booking_email_p99; target in slos[*].metric=booking_email_p99 |
| Booking SMS E2E p95 | 10 s | 0.314 / 0.308 / 0.305 s (314 / 308 / 305 ms) | PASS | inputs/E09.json: runs[*].statistics.booking_sms_p95; target in slos[*].metric=booking_sms_p95 |
| Booking SMS E2E p99 | 60 s | 0.355 / 0.337 / 0.338 s (355 / 337 / 338 ms) | PASS | inputs/E09.json: runs[*].statistics.booking_sms_p99; target in slos[*].metric=booking_sms_p99 |

### Integrity and delivery-related counters (separate from latency SLOs)

- The test reports 0 integrity violations in all three runs. This is evidence that the supplied counter observed none; the input does not define a broader integrity population or evaluation window. Source: inputs/E09.json, runs[*].counters.integrity_violations.
- Email missing and SMS missing counters are each 0 in all three runs. These counters do not extend the E2E boundary beyond Fake Gateway return and Delivery ACCEPTED commit. Source: inputs/E09.json, runs[*].counters.email_missing, sms_missing; endpoint in inputs/E09.md.
- Contract success equals contract total in each run (1,671/1,671; 1,665/1,665; 1,671/1,671). The input does not separately report HTTP/system error classes, timeouts, retries, or semantics for the contract counter beyond its name. Source: inputs/E09.json, runs[*].counters.contract_success, contract_total.

## Findings

1. **Low severity — stated percentile objectives met.**  
   **Observed:** All 30 reported run-level percentile observations (10 metrics across three runs) are below or equal to their respective targets; exact values and fields are listed above.  
   **Impact:** No latency miss is demonstrated for the tested workload and measurement boundaries.  
   **Verification level:** Observed.  
   **Remaining uncertainty:** No raw request samples or production evaluation window are supplied, so this is a run-summary check rather than event-level or operating-period SLI compliance.

2. **Low severity — no reported dropped work or counter-recorded integrity/channel omissions.**  
   **Observed:** Each run reports zero dropped iterations, zero integrity violations, zero Email missing, and zero SMS missing; the API contract success/total counters match. Source: inputs/E09.json, runs[*].counters; counts also summarized in inputs/E09.md.  
   **Impact:** The supplied test counters show no such issue in these runs.  
   **Verification level:** Observed.  
   **Remaining uncertainty:** Offered/started/completed journey reconciliation, error and retry breakdowns, and the definitions/coverage of the counters are not supplied.

3. **No bottleneck is established.**  
   **Observed:** The evidence contains run-level stage percentiles and counters, but no time-aligned CPU, memory/GC, network, database lock, connection-pool, worker, queue, or external-call telemetry.  
   **Impact:** It is not possible to identify a bottleneck or substantiate a mechanism for further optimization.  
   **Verification level:** Observed (missing telemetry); any proposed bottleneck would be a hypothesis.  
   **Remaining uncertainty:** Resource utilization, saturation, queueing, recovery behavior, and cost are unmeasured.

## Trade-off

- **User-facing outcomes:** The reported seat, payment, and notification percentiles meet the supplied limits for all three runs. No before/after cohort is present, so no improvement attributable to a change can be claimed.
- **Errors and correctness:** The supplied contract, dropped-work, integrity, and missing-channel counters show no adverse event in these runs. Counter definitions and broader error classes are not provided.
- **Resource and operational cost:** No CPU, memory, database, network, provider cost, configuration complexity, or recovery data is supplied. There is no evidence to claim that a faster alternative would be cheaper or safer.
- **Notification boundary:** Email/SMS timing ends at Fake Gateway return plus Delivery ACCEPTED commit; actual provider acceptance or recipient delivery is outside the observed result.

## Decision

**KEEP_CURRENT**, scoped to the stated normal-booking workload of 8 journeys/s for 40 seconds and the provided test boundaries.

The run-level p95/p99 results meet all stated thresholds, and the reported integrity and omission counters are zero. The evidence identifies no unmet target or concrete user/business need that warrants more optimization under this condition. Keep the scope narrow: it does not establish production-period SLO compliance, higher-load capacity, external delivery, resource efficiency, or recovery behavior. A new requirement or observed production issue would justify a new, targeted review.

## Next Steps

None are required to decide whether to continue optimization for the stated test condition. Stop additional optimization for this scope. Reopen with a specific unmet requirement (for example, a defined higher offered load or a delivery guarantee beyond the Fake Gateway boundary); only then define a controlled experiment around that requirement, with the existing target and corresponding measurements.
