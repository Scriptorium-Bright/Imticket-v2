# E06 Performance Review

## Validity and workload

The case reports a peak run at 3,000 VUs, 1,500 seats, 100 active permits, and an admission rate of 300/s. The supplied counters reconcile: all 3,000 journeys completed, all 8,745 contract responses were successful, there were no HTTP 503s or dropped iterations, and no integrity violations. All 1,500 seats were sold, matching capacity.

On the reported contract-response denominator, the error rate is 0% (0 failures out of 8,745); the HTTP 503 count is also zero. The run is internally consistent with the supplied reconciliations. The evidence does not include run duration, raw samples, or repeated runs, so it cannot establish measurement-method validity or repeatability independently.

## SLO results

| Metric | Target p95 | Observed p95 | Result |
|---|---:|---:|---|
| Queue Join | 0.5 s | 0.565 s | Fail (1.13× target) |
| Queue Status | 0.2 s | 2.511 s | Fail (12.56× target) |
| Admission wait | 120 s | 90.276 s | Pass |
| Seat read | 0.5 s | 1.403 s | Fail (2.81× target) |
| Seat reserve | 0.5 s | 2.917 s | Fail (5.83× target) |
| Payment confirmation | 1 s | 3.146 s | Fail (3.15× target) |
| Booking email confirmation | 10 s | 95.294 s | Fail (9.53× target) |

Response latency SLOs fail overall: six of seven measured p95 targets are missed. Admission wait is within its target.

## Trade-offs and system assessment

The system completed every reported journey, returned every contract response successfully, sold the full seat inventory, and reported no integrity violations. Those results show successful completion and capacity accounting at this workload. They do not offset the latency failures: queue status, seat reservation, payment confirmation, and email confirmation are substantially slower than their stated targets. The data identifies slow measured stages but does not establish their underlying causes.

## Decision

Mark error rate, dropped iterations, and data integrity as pass based on the reported counts. Mark response latency as fail. This run does not meet the project’s peak response-latency SLOs and should not be recorded as peak-SLO compliant.

## Next steps

1. Investigate the measured latency distributions and dependency timings, starting with Queue Status (12.56× target) and booking email confirmation (9.53×), then reservation, payment, seat read, and Queue Join.
2. Use traces and service-level timing breakdowns to locate where time accumulates; the current evidence is insufficient to assign a cause.
3. Repeat the same peak workload after changes. Confirm all seven p95 targets pass while preserving the zero-error, zero-drop, integrity, and seat-capacity results; use repeated runs to assess consistency.
