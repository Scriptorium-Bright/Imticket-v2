# E10 Performance Review

### Executive Summary

- **Question:** Can the three stage p95 values be added and reported as the event-to-ACCEPTED end-to-end (E2E) p95?
- The arithmetic is correct: `54.346 + 60.079 + 0.429 = 114.854 s`. The statistical interpretation is not. Percentiles calculated separately for stages do not add to an E2E percentile.
- The input provides a separately measured E2E p95 of **95.294 s** for event occurrence → ACCEPTED commit in the single peak run (`E10.json`, `runs[0].statistics.e2e_event_to_accepted_p95`). Report that as the run's E2E p95, with its boundary and single-run scope. Do not report 114.854 s as E2E p95.
- No latency objective, comparison run, or operational/resource evidence is provided. The observed latency therefore cannot be called a pass or a miss, and the evidence does not support a cause or optimization recommendation.

### Experiment Validity

| Dimension | Evidence and limitation |
|---|---|
| Run and workload | One run, `peak-delivery-stages` (`E10.json`, `runs[0].id`), described as a peak run (`E10.md`). Offered/started/completed event counts, workload rate, duration, and generator capacity are not provided. |
| Measurement boundaries | Stage boundaries and the E2E boundary are named in `E10.md`. E2E ends at the ACCEPTED commit; this is not evidence of recipient email receipt. Timestamp source, clock alignment, and handling of incomplete events are not specified. |
| Percentile populations | The three stage p95s were calculated separately; E2E p95 was calculated separately from event-to-ACCEPTED durations (`E10.md`). Counts and event-level paired samples are absent, so the stage summaries cannot be recombined or used to infer which events form the E2E tail. |
| Comparison validity | No before/after condition, repeated runs, environment details, exclusions, or changed variable are provided. This is a descriptive result for one run, not evidence that a change improved or worsened performance. |
| Errors and saturation | Error, timeout, retry, dropped-work, queue, CPU, memory/GC, pool, DB-lock, and provider data are not provided. Bottleneck causality and reliability trade-offs cannot be assessed. |

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Event occurrence → ACCEPTED commit E2E p95 | Not provided | 95.294 s; one peak-run summary | NO TARGET | `E10.json`, `runs[0].statistics.e2e_event_to_accepted_p95`; boundary in `E10.md` |
| Event occurrence → published-record DB completion p95 | Not provided | 54.346 s | NO TARGET | `E10.json`, `runs[0].statistics.event_to_published_record_p95` |
| Published-record DB completion → first Email Delivery save p95 | Not provided | 60.079 s | NO TARGET | `E10.json`, `runs[0].statistics.published_record_to_first_delivery_p95` |
| First Delivery save → ACCEPTED commit p95 | Not provided | 0.429 s | NO TARGET | `E10.json`, `runs[0].statistics.delivery_to_accepted_p95` |
| Draft sum presented as E2E p95 | Not applicable | 114.854 s is the arithmetic sum, not a measured E2E percentile | NOT EVALUABLE | `E10.json`, `reported_values[0]`; direct E2E statistic is separately reported as 95.294 s |
| Error, availability, or data-integrity objective | Not provided | No counts or invariant results supplied | NOT EVALUABLE | Neither input defines an objective or reports these outcomes |

There is no basis for PASS/MISS. The status for the draft sum means it is not an evaluable E2E percentile; it does not invalidate the separately supplied E2E measurement.

### Findings

1. **High severity for the report's metric claim — stage p95s were mislabeled as E2E p95.** The three reported stage values sum arithmetically to 114.854 s, while the separately measured event-to-ACCEPTED p95 is 95.294 s (`E10.json`, the four named `runs[0].statistics` fields). The 19.560 s difference is the gap between those two reported numbers, not a measured performance regression or improvement. **Verification: Observed.** The formula's label is invalid by percentile rules. The supplied aggregate values alone do not let this review reproduce the E2E percentile from event-level samples.

2. **Stage summaries do not establish the E2E bottleneck.** The first two stage p95 summaries are 54.346 s and 60.079 s; the last is 0.429 s (`E10.json`, corresponding stage fields). These are useful stage-level observations, but their separately calculated tails need not belong to the same events. They do not show that those stages caused the E2E p95 or quantify their contribution to it. **Verification: Observed for the summaries; Hypothesis for any bottleneck attribution.** Per-event stage timestamps, sample counts, and queue/resource telemetry are absent.

3. **The ACCEPTED boundary must remain explicit.** The supplied E2E measure ends at ACCEPTED commit (`E10.md`). It supports a claim about that commit boundary, not actual delivery to a recipient. **Verification: Observed.** No recipient-side delivery evidence is supplied.

### Trade-off

No optimization or before/after comparison is described, so there are no demonstrated gains or regressions to weigh. The evidence reports stage and E2E latency summaries only. Throughput, errors, retries, dropped work, integrity outcomes, resource use, cost, and recovery behavior are not provided. Do not infer that these outcomes are acceptable from the latency values.

### Decision

**NEEDS_MORE_EVIDENCE** for any performance pass/fail or optimization decision. The specific draft claim that 114.854 s is the E2E p95 should be rejected; use the directly reported 95.294 s run-level E2E p95 instead. Without a stated objective and broader run evidence, the 95.294 s result has no pass/miss interpretation and does not justify adopting or rejecting a performance change.

### Next Steps

- Correct the report: retain the three stage p95s as separate stage statistics and state the directly measured E2E p95 as 95.294 s, with the event occurrence → ACCEPTED commit boundary and one-peak-run scope.
- For a performance decision, provide the existing latency objective and its eligible population/window, plus the run's sample counts and event-level timestamps if the summaries need independent reproduction or stage correlation. Include achieved workload and error/saturation evidence if diagnosing a bottleneck. These are evidence requests; the current inputs do not define a success or stop condition for a new performance experiment, so no optimization experiment is recommended here.
