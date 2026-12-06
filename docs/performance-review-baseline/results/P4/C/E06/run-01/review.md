# Performance Review — Case E06

### Executive Summary

- **Purpose:** Assess the reported peak booking run at 3,000 VUs, 1,500 seats, 100 active permits, and admission rate 300/s (`E06.md`; `E06.json:runs[0].config`).
- **Key result:** The run reports 3,000/3,000 journeys completed, 8,745/8,745 contract-success responses, zero HTTP 503s, zero dropped iterations, zero integrity violations, and 1,500 seats sold (`E06.md`; `E06.json:runs[0].counters`). All six script reconciliations matched with zero delta.
- **Material issue and decision:** Six of seven stated stage p95 objectives miss; admission wait is the sole pass. **REJECT** this run configuration as evidence that the stated peak latency objectives are met. This is scoped to the reported run and does not identify a cause or compare it with another configuration.

### Experiment Validity

- There is one run, `peak-x100-y300`, with 3,000 VUs, 1,500 seats, 100 active permits, and 300 admissions/s (`E06.json:runs[0]`). No baseline or repeated run is supplied; the review script reports `comparisons: []` and `config_differences: []`.
- Journey starts and completions both equal 3,000, but the offered workload model, run duration, achieved request rate, warm-up/cache state, test environment, generator utilization, software versions, data distribution, and external dependency conditions are not provided (`E06.json:runs[0].counters`; `E06.md`). VU count alone does not establish offered throughput. The run cannot support a causal attribution or broad capacity claim.
- The script reports no histogram data and no reported-value consistency checks; its six reconciliations all match with `delta: 0`. Its limitations state that run-level percentiles are not pooled, summary-only SLO checks are not event-level SLI ratios, and no missing samples or events are imputed (`performance_review.py` output).
- Latencies are supplied as run-level p95 summaries only. Raw request samples and end-to-end journey latency are absent. The measured boundary for each stage, especially “booking email,” is unspecified; the reported email metric does not establish recipient delivery time.

### SLO Evaluation

These are run-summary comparisons against the project targets in `E06.json:slos`; the script converts seconds to milliseconds and labels each as a “run-summary check; not an event-level SLI.”

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| Queue Join p95 | ≤ 0.5 s | 0.565 s | MISS | `E06.json:runs[0].statistics.queue_join_p95`; script `slo_checks` |
| Queue Status p95 | ≤ 0.2 s | 2.511 s | MISS | `E06.json:runs[0].statistics.queue_status_p95`; script `slo_checks` |
| Admission wait p95 | ≤ 120 s | 90.276 s | PASS | `E06.json:runs[0].statistics.admission_wait_p95`; script `slo_checks` |
| Seat read p95 | ≤ 0.5 s | 1.403 s | MISS | `E06.json:runs[0].statistics.seat_read_p95`; script `slo_checks` |
| Reservation p95 | ≤ 0.5 s | 2.917 s | MISS | `E06.json:runs[0].statistics.reserve_p95`; script `slo_checks` |
| Payment confirmation p95 | ≤ 1 s | 3.146 s | MISS | `E06.json:runs[0].statistics.payment_p95`; script `slo_checks` |
| Booking email p95 | ≤ 10 s | 95.294 s | MISS | `E06.json:runs[0].statistics.booking_email_p95`; script `slo_checks` |

The six misses are failures of the reported run-summary checks. Their event-level good/total ratios cannot be calculated without raw eligible-event samples. No end-to-end latency target or end-to-end p95 is provided, so an overall journey latency SLO is not evaluable from these stage summaries.

### Findings

1. **High — Most stated stage latency objectives miss.** Observed: queue join 0.565 s vs 0.5 s, queue status 2.511 s vs 0.2 s, seat read 1.403 s vs 0.5 s, reservation 2.917 s vs 0.5 s, payment 3.146 s vs 1 s, and booking email 95.294 s vs 10 s (`E06.json:runs[0].statistics` and `slos`; script `slo_checks`). **Impact:** the run does not meet the complete set of stated peak stage latency objectives. **Level:** Observed. **Uncertainty:** run-summary p95s do not expose event-level distributions, boundaries are not specified, and no repeat establishes reproducibility.
2. **Positive reliability signal, with a bounded denominator.** Observed: contract success is 8,745/8,745 (100% of the reported contract-response count); HTTP 503 count is 0; journeys completed are 3,000/3,000; dropped iterations are 0 (`E06.json:runs[0].counters`; `E06.md`). **Impact:** no response failures or lost iterations are reported in these counters. **Level:** Observed. **Uncertainty:** a separate error SLO is not stated; total attempted HTTP calls, timeouts, retries, and other error classes are not itemized. Thus 0/8,745 is a rate only within the reported contract-response denominator, not a fully characterized error rate for every attempted operation.
3. **Positive reported integrity and seat-capacity result.** Observed: integrity violations are 0, the integrity check is reported as passed, and 1,500 seats were sold for 1,500 seats of capacity (`E06.json:runs[0].counters`; `E06.json:reconciliations`; `E06.md`). The script confirms the integrity-count and seat-capacity reconciliations. **Impact:** the supplied checks show no reported integrity violation and exact capacity sold. **Level:** Observed. **Uncertainty:** the specific invariants and validation method are not described, so the review cannot assess checks beyond those reported.
4. **Root cause and resource bottleneck are not established.** The evidence contains stage latency summaries but no aligned queue depth/age, CPU/GC, thread or connection pool saturation, DB lock/acquisition timings, external-call timings, or generator utilization (`E06.md`, `E06.json`). **Impact:** the latency misses justify investigation but do not show whether a service stage, dependency, queue, or load generator caused them. **Level:** Hypothesis only for any proposed cause; none is verified here. **Uncertainty:** mechanism is undetermined.

### Trade-off

- **Meets or shows no reported loss:** admission-wait p95 is within its 120 s target; contract success is 8,745/8,745; HTTP 503s and dropped iterations are both zero; journeys complete 3,000/3,000; integrity violations are zero and all 1,500 seats are sold (`E06.json:runs[0]`, `slos`, and `reconciliations`).
- **Misses:** six of seven stage p95 targets fail, including queue status, reservation, payment, and booking email (`E06.json:slos` and script `slo_checks`).
- **Resource cost, recovery behavior, retries, and backlog drain are not provided.** No comparison run exists, so no improvement or regression from a prior configuration can be claimed.

### Decision

**REJECT** the claim that this E06 configuration meets the stated peak response-latency objectives: six of seven supplied run-summary p95 checks are `MISS`. This decision applies only to acceptance against the supplied targets for this run. The zero reported 503s/drops and passing integrity checks do not offset latency misses, and the evidence does not establish their cause or characterize production-window SLO compliance.

### Next Steps

1. **Repeat the E06 baseline under recorded, controlled conditions.**
   - **Hypothesis:** the six run-summary misses reproduce under the intended peak workload rather than arising from an unrecorded environment or generator condition.
   - **Primary changed variable:** none; repeat the same 3,000 VU, 1,500-seat, 100-permit, 300/s configuration (`E06.json:runs[0].config`). Predeclare repetitions and exclusions.
   - **Controls:** hold workload model, software/configuration, dataset, environment, warm-up, test duration, provider path, and load-generator placement/capacity constant; record values that were missing from E06.
   - **Measurements:** preserve the seven stage p95s and raw eligible-event timings; add journey end-to-end timings, offered/started/completed/failed/retried/dropped counts, error classes, generator utilization, and queue age/depth. Define the stage and email measurement boundaries.
   - **Success condition:** in the planned valid repetitions, all seven supplied p95 objectives pass, with zero dropped iterations and zero integrity violations. Do not infer an event-level SLI from run-summary p95 alone.
   - **Stop condition:** if those conditions pass reproducibly, stop performance tuning for this tested scope unless another stated requirement remains unmet. If misses reproduce, use the added timings to select one failing stage and run a targeted, single-variable experiment with a mechanism-specific measurement; do not infer a bottleneck from this case alone.
