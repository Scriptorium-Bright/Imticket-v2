# Sensitivity Analysis · weight scenarios

## Method

The five weight vectors below are fixed in [evaluation criteria](../evaluation-criteria.md). Sensitivity analysis changes only the weights; it cannot waive a hard gate or turn missing evidence into a score. The result is therefore a readiness matrix, not an invented ranking.

| View | Integrity | Fault tolerance | Performance | Availability | Recovery | Resource | Operability | Sum |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Balanced | 25 | 20 | 20 | 10 | 10 | 10 | 5 | 100 |
| Performance First | 15 | 10 | 40 | 10 | 5 | 15 | 5 | 100 |
| Reliability First | 35 | 25 | 10 | 10 | 10 | 5 | 5 | 100 |
| Resource Efficiency First | 20 | 10 | 15 | 10 | 5 | 35 | 5 | 100 |
| Operability First | 20 | 10 | 15 | 10 | 10 | 10 | 25 | 100 |

## Outcome by view

| View | Eligible versions | Ranking | Reason |
|---|---|---|---|
| Balanced | None established | HOLD | Hard integrity gates unverified for all versions |
| Performance First | None established | HOLD | The 40% performance weight cannot bypass integrity gates; no absolute SLO and failures remain in P1 |
| Reliability First | None established | HOLD | PG, durable-storage and several crash/order boundaries untested |
| Resource Efficiency First | None established | HOLD | Resource attribution and per-success unit cost are incomplete |
| Operability First | None established | HOLD | Operability rubric has not been independently reviewed or exercised as a recovery drill |

F11's 12/12 callback-failure/booking-guard runs and F12's 6/6 delayed ID-only replay runs add bounded consistency and recovery evidence. They do not resolve the remaining hard gates, so changing weights still does not change the present decision. After hard gates are resolved, score the eligible set using the fixed rubric and recalculate all five views. Do not use the small F06 fixture as a performance ranking input.
