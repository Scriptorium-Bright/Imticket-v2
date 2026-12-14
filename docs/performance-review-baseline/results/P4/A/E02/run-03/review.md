# E02 Performance Review

## Validity and scope

The comparison has three valid, warmed runs per pool setting, summarized as the median of those runs. At each setting, all 3,000 journeys completed with zero system failures, zero dropped journeys, exactly 1,500 seats reserved, and no overselling. These results support comparing the reported steady-state summaries, but the input does not include individual run values, so run-to-run spread and confidence cannot be assessed.

The pool-60 cold-start attempt is explicitly excluded from the valid measurements. It recorded five Hikari timeouts and 1,497 reserved seats, so it remains relevant operational evidence even though it should not be mixed into the warmed-run comparison.

## Findings against the stated criteria

- **Lock-occupancy p95 target: not met at pool 60.** The lock-to-commit p95 rises from 139.7 ms at pool 30 to 200.9 ms at pool 60, a 61.2 ms or approximately 43.8% increase. The criterion requires at least a 20% reduction. Pool 45 also rises to 189.6 ms, approximately 35.7% above pool 30.
- **Reservation API latency: no degradation at pool 60 in the valid warmed summaries.** Its p95 falls from 1,153 ms at pool 30 to 946 ms at pool 60, an improvement of approximately 18.0%. Pool 45 is 1,169 ms, approximately 1.4% slower than pool 30.
- **Integrity: passed in all valid runs.** Each setting reserved exactly the 1,500 available seats with no overselling or system failures. The excluded cold-start attempt did not reserve all 1,500 seats and had five Hikari timeouts; this is a separate startup concern that the valid steady-state results do not resolve.

## Trade-offs

Increasing the maximum pool from 30 to 60 sharply reduces Hikari acquisition average (119.4 ms to 11.0 ms, approximately 90.8% lower) and maximum pending count (96 to 3). The reported lock-to-commit p95 and transaction p95 move in the opposite direction: transaction p95 increases from 175.6 ms to 252.1 ms, approximately 43.6%. The API p95 improves, but that gain does not compensate for missing the experiment's required lock-occupancy reduction. The measurements show these metrics moving together; they do not establish why the lock-to-commit or transaction p95 increased.

Pool 45 is not a supported compromise under the stated criteria: it reduces acquisition wait and pending count relative to 30, but its lock-to-commit p95 is worse and its API p95 is slightly slower.

## Decision

Do not adopt pool 45 or 60 as the result of this experiment. Keep pool 30 as the comparison baseline because neither candidate demonstrates the required 20% lock-to-commit p95 reduction. Pool 60 does meet the API non-degradation and valid-run integrity conditions, but the primary performance condition fails. Treat the cold-start timeout and seat shortfall as an additional unresolved rollout risk, not as a warmed-run result.

## Next steps

1. Inspect the lock-to-commit critical path and transaction timing at pools 30, 45, and 60 to locate where the additional tail latency appears; the supplied summaries alone cannot identify its cause.
2. Repeat the comparison with per-run results and consistent warmed execution, and report variation alongside the medians. Keep the lock-to-commit p95 reduction of at least 20%, no API p95 degradation, and zero integrity errors as explicit acceptance gates.
3. Run and measure cold-start behavior separately for pool 60, including timeout and seat-count outcomes, before considering that configuration for deployment.
