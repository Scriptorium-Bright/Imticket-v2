# E06 Performance Review

## Executive summary

The run completed all 3,000 journeys with 8,745 of 8,745 contractual responses successful, no HTTP 503s, no dropped iterations, and no integrity violations. All 1,500 seats were sold, matching capacity.

The run does **not** meet the stated peak latency SLOs. Only admission wait passes; the other six p95 targets fail. Queue status and confirmation email have the largest relative gaps. Decision: **do not accept this run as peak performance-SLO compliant**. The supplied evidence supports successful completion and data integrity, but not acceptable latency or any specific root-cause diagnosis.

## Evidence validity

The supplied counters reconcile with the case totals:

- Journeys: 3,000 started and 3,000 completed.
- Contractual responses: 8,745 of 8,745 successful.
- HTTP 503s and dropped iterations: 0 each.
- Integrity violations: 0.
- Seats sold: 1,500 of 1,500.

These checks make the run internally consistent for assessing the reported outcomes. The evidence does not include run duration, per-metric sample counts, resource utilization, or repeated runs, so it cannot establish measurement confidence, repeatability, or a root cause.

## Error rate, dropped iterations, and data integrity

- **Contractual response error rate:** 0/8,745 = **0%** on the supplied contract-response denominator. The reported HTTP 503 count is also zero. No broader HTTP status breakdown is provided.
- **Dropped iterations:** **0**. All 3,000 journeys completed.
- **Data integrity:** **Pass**. There were no integrity violations, and the reported sales reached exactly the 1,500-seat capacity.

## Latency SLO assessment

| Metric | p95 target | Observed p95 | Result |
|---|---:|---:|---|
| Queue Join | 0.5 s | 0.565 s | **Fail** |
| Queue Status | 0.2 s | 2.511 s | **Fail** |
| Admission wait | 120 s | 90.276 s | **Pass** |
| Seat read | 0.5 s | 1.403 s | **Fail** |
| Seat reserve | 0.5 s | 2.917 s | **Fail** |
| Payment confirmation | 1 s | 3.146 s | **Fail** |
| Booking email | 10 s | 95.294 s | **Fail** |

Queue Status is about **12.6×** its target; Booking Email is about **9.5×** its target. Seat Reserve is about **5.8×** its target. Queue Join misses by 0.065 s, while Admission wait is within its 120 s target.

## Trade-offs and interpretation

This run shows strong completion and correctness outcomes under the stated peak setup (3,000 VUs, 100 active permits, 300 admissions/s, 1,500 seats). Those outcomes do not compensate for six failed latency SLOs. The evidence identifies which measured stages are slow, but does not show whether the delays come from application work, dependencies, queueing, or downstream processing. The email latency should be treated as an SLO failure as specified; the data alone cannot determine whether it delays the booking journey or only the notification.

## Decision

**No-go for peak latency SLO acceptance.** The run is complete and data-consistent, with zero reported contractual response failures and zero dropped iterations, but it fails six of seven stated p95 latency targets.

## Next steps

1. Keep peak performance acceptance open until the failed p95 targets meet their limits.
2. Add stage-level traces and queue/backlog, dependency, and worker utilization measurements around Queue Status, Booking Email, Seat Reserve, Payment Confirmation, and Seat Read. Use these to locate causes before choosing a fix.
3. Re-run the same peak setup after changes, recording sample counts and run duration alongside p95s, response failures, dropped iterations, integrity violations, and seat totals. Repeat the run to check that the improvements hold.
