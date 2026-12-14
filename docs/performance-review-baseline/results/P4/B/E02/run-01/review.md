### Executive Summary

- E02 compares Hikari maximum pool sizes 30, 45, and 60 for a 3,000-VU reselection-booking workload with 1,500 seats. The project criterion is to reduce seat-lock occupancy p95 by at least 20%, with no worsening in reservation API latency and no integrity errors. [E02.md, opening description and project criterion]
- Pool 60 substantially reduces connection-acquisition wait and pending count, and its reported reservation API p95 is lower. However, the seat-lock-to-commit p95 rises 43.8% versus pool 30, so the primary criterion is missed. The commit-transaction p95 also rises 43.6%. [E02.json, `pool-30-valid-summary` and `pool-60-valid-summary` statistics; derived against pool 30]
- **Decision: REJECT** the change to pool 60 for this workload; retain pool 30 under the stated criterion. The excluded pool-60 cold-start attempt also records five Hikari timeouts and 1,497 reserved seats, which warrants separate follow-up and must remain visible alongside the warmed valid-run results. [E02.json, `pool-60-cold-start-attempt-excluded.counters`; E02.md, valid-run paragraph]

### Experiment Validity

- The stated workload and changed setting are clear: 3,000 VU, reselection booking, 1,500 seats, and Hikari maximum pool sizes 30, 45, and 60. Each setting has three valid runs after a stabilization warm-up; the displayed table contains the median of run-level values. [E02.md, opening description and metric table]
- The run summaries report per-setting values, not pooled request samples. Thus, the p95s below are medians of three run-level p95s; they are not pooled p95s, and the input does not provide individual runs, raw samples, spread, or confidence intervals. [E02.md, metric-table note; E02.json, each valid run's `config.summary`]
- The input does not identify build/version, host and database capacity, load-generator utilization/location, run duration/order, or per-run offered/started counts. These omissions limit independent confirmation of comparability and the exact load boundary. The reported three valid runs support a comparison of the supplied summaries, but not a precise causal account of the latency changes. [E02.md and E02.json: no such fields provided]
- The pool-60 cold-start attempt is explicitly marked invalid and excluded from the three valid-run summary. It is a distinct cold-start condition, so it should not be merged into the warmed medians; it remains relevant evidence about startup behavior. The input does not say whether the exclusion rule was predeclared. [E02.md, valid-run paragraph; E02.json, `pool-60-cold-start-attempt-excluded`]

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Seat-lock occupancy proxy: seat lock to commit p95, pool 60 vs 30 | At least 20% lower | 200.9 ms vs 139.7 ms; 43.8% higher, rather than at or below 111.8 ms | MISS | E02.json, `pool-30-valid-summary.statistics.lock_to_commit_p95` and `pool-60-valid-summary.statistics.lock_to_commit_p95`; 111.8 ms and 43.8% are derived from the stated target and baseline |
| Reservation API p95, pool 60 vs 30 | No worsening | 946 ms vs 1,153 ms; 18.0% lower | PASS (reported run-summary comparison) | E02.json, `pool-30-valid-summary.statistics.reserve_api_p95` and `pool-60-valid-summary.statistics.reserve_api_p95`; percentage derived against pool 30 |
| Integrity in valid warmed runs | No integrity errors | Each setting's valid-run results report 1,500 seats reserved and zero oversell | PASS for the reported valid-run cohort | E02.md, valid-run paragraph |
| System failures and dropped work in valid warmed runs | No explicit target supplied | The valid-run results report zero system failures and zero dropped work; the per-run versus cohort count detail is not specified | NO TARGET | E02.md, valid-run paragraph |
| Hikari acquisition average and pending maximum | No target supplied | Pool 30: 119.4 ms and 96; pool 45: 51.9 ms and 62; pool 60: 11.0 ms and 3 | NO TARGET | E02.json, each valid summary's `statistics.hikari_acquire_avg` and `statistics.pending_max` |
| Cold-start behavior | No cold-start target or eligibility rule supplied | The excluded pool-60 attempt records 5 Hikari timeouts and 1,497 reserved seats against the 1,500-seat scenario | NOT EVALUABLE against an explicit cold-start objective | E02.md, scenario and valid-run paragraph; E02.json, `pool-60-cold-start-attempt-excluded.counters` |

The integrity result above applies only to the reported valid warmed runs. The cold-start record is not enough to prove an integrity invariant was violated: it reports three fewer reservations than the scenario's seat count, but does not provide journey completion, outcome semantics, or a link between the timeouts and the reservation shortfall. [E02.md and E02.json, cold-start attempt fields]

### Findings

1. **Requirement-blocking — pool 60 worsens the target lock interval.** **Observed:** seat-lock-to-commit p95 is 200.9 ms at pool 60 and 139.7 ms at pool 30, a derived 43.8% increase; the stated 20% reduction target would require at most 111.8 ms from the pool-30 baseline. **Impact:** pool 60 fails the primary acceptance criterion despite improving other metrics. **Level:** Observed. **Uncertainty:** only median-of-three run-level p95 summaries are available; raw distributions and run variability are absent. [E02.md, project criterion; E02.json, valid-summary lock-to-commit fields]

2. **Trade-off — less acquisition waiting, longer transaction and lock intervals.** **Observed:** acquisition average falls from 119.4 ms to 11.0 ms (derived 90.8% lower), and pending maximum falls from 96 to 3 (derived 96.9% lower). At the same time, commit-transaction p95 rises from 175.6 ms to 252.1 ms (43.6% higher), while the reservation API p95 falls from 1,153 ms to 946 ms (18.0% lower). **Impact:** connection acquisition and endpoint p95 improve, but the designated lock metric and transaction p95 worsen; a local acquisition gain does not satisfy the project's end-to-end acceptance rule. **Level:** Observed for the reported summaries. **Uncertainty:** the data does not establish why transaction/lock intervals rose, and does not include per-request traces or resource telemetry. [E02.json, pool-30 and pool-60 `statistics.hikari_acquire_avg`, `pending_max`, `lock_to_commit_p95`, `transaction_p95`, and `reserve_api_p95`]

3. **Pool 45 does not meet the stated objective either.** **Observed:** relative to pool 30, its lock-to-commit p95 is 189.6 ms (derived 35.7% higher), transaction p95 is 233.3 ms (32.9% higher), and reservation API p95 is 1,169 ms (1.4% higher). Acquisition average and pending maximum improve to 51.9 ms and 62. **Impact:** the intermediate setting also misses the lock criterion and slightly worsens API p95. **Level:** Observed for the reported summaries. **Uncertainty:** individual run variation is not supplied. [E02.json, `pool-30-valid-summary` and `pool-45-valid-summary` statistics]

4. **Cold-start reliability is unresolved and should not be hidden by warm-up exclusion.** **Observed:** the excluded pool-60 cold-start attempt has five Hikari timeouts and 1,497 reservations in the 1,500-seat scenario. **Impact:** this attempt did not reproduce the full reservation count and had connection timeouts, although it does not show overselling. **Level:** Observed; the cause of the reservation shortfall and whether it represents lost user journeys are unverified. **Uncertainty:** completion/error counts, exact failure linkage, and a cold-start acceptance rule are missing. [E02.json, `pool-60-cold-start-attempt-excluded.counters`; E02.md, 1,500-seat scenario]

### Trade-off

| Outcome | Pool 60 vs pool 30 | Interpretation |
|---|---:|---|
| Hikari acquisition average | 119.4 ms → 11.0 ms (90.8% lower) | Clear improvement in acquisition waiting |
| Pending maximum | 96 → 3 (96.9% lower) | Much smaller reported pending peak; sampling details are not provided |
| Seat-lock-to-commit p95 | 139.7 ms → 200.9 ms (43.8% higher) | Misses the primary target |
| Commit-transaction p95 | 175.6 ms → 252.1 ms (43.6% higher) | Worsens a related stage metric |
| Reservation API p95 | 1,153 ms → 946 ms (18.0% lower) | Meets the no-worsening side condition in the reported summaries |
| Warm valid-run outcomes | 1,500 seats reserved, zero oversell; zero system failures and dropped work reported | Integrity outcomes are acceptable for the supplied valid-run cohort |
| Cold-start attempt | 5 Hikari timeouts; 1,497 seats reserved | Separate startup risk; not represented by warmed-run medians |
| Resource and operating cost | Not provided | Active database connections, CPU, memory, and capacity costs cannot be compared |

All pool-size metric values are from the valid-summary fields in E02.json; outcome counts are from E02.md's valid-run paragraph and the excluded-run counters. Percent changes are derived against pool 30. The API and transaction p95s are separate measurements and should not be summed to infer an end-to-end percentile.

### Decision

**REJECT** changing the maximum pool size from 30 to 60 for the tested workload; keep 30 under the project's stated acceptance rule. Pool 60 passes the reservation API no-worsening check and the reported warm-run integrity check, and it reduces acquisition wait, but it misses the primary requirement by worsening seat-lock-to-commit p95 by 43.8%. Pool 45 also misses the lock criterion and slightly worsens API p95. This decision is scoped to the supplied workload and run summaries; it does not establish that pool 30 meets any unprovided absolute latency SLO. [E02.md, project criterion and valid-run paragraph; E02.json, valid summaries]

### Next Steps

- If pool 60 is still under consideration, run a controlled pool-30 versus pool-60 comparison with the same workload, build, data, host/database capacity, load-generator path, warm-up, duration, and measurement boundaries; randomize run order and retain all attempts with explicit exclusion reasons. Change only the Hikari maximum pool size. Capture per-request seat-lock-to-commit and transaction durations, connection acquisition and hold durations, DB lock-wait telemetry, and CPU/connection utilization so the mechanism behind the observed trade-off can be distinguished. Include repeated cold-start attempts as a separately reported condition and define their eligibility before the run. **Hypothesis:** lowering acquisition wait at pool 60 increases downstream transaction/lock contention or hold time. **Success condition:** at least 20% lower lock-to-commit p95 than pool 30, no reservation API p95 worsening, and no integrity errors, as required by the project criterion. **Stop condition:** if pool 60 again misses the lock target or any integrity error occurs, stop the pool-60 adoption path and retain pool 30 for this workload. [E02.md, stated workload and project criterion; E02.json, observed pool-30/60 deltas]
