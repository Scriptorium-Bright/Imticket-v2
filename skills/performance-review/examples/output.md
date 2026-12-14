# Example Output (synthetic)

### Executive Summary
- Increasing workers improved bulk completion p95 in the supplied run summaries, while booking latency approached and once exceeded the project-defined 100 ms target.
- The comparison is directionally useful because workload and host are reported as equal, but worker count is the only stated changed setting and other controls are missing.
- **Decision: NEEDS_MORE_EVIDENCE** before making the higher setting the default; test an intermediate setting with resource and raw request data.

### Experiment Validity
- Three runs per setting; same stated 5-minute workload and host.
- Raw samples, resource metrics, warm-up/cache details, and other worker settings were not provided. The result is a comparison of reported run-level p95 values, not pooled request percentiles.

### SLO Evaluation
| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Booking API p95 | Project target <=100 ms | 2 workers: 72, 74, 75 ms; 4 workers: 86, 95, 103 ms | MISS for one 4-worker run; run summaries only | Synthetic input |
| Bulk completion p95 | No target provided | 290s → 180s reported | NO TARGET | Synthetic input |
| Integrity violations | 0 | 0 in all six runs | PASS for tested runs | Synthetic input |

### Findings
- **Observed:** bulk completion p95 fell by 110 seconds (37.9% using the given run-summary endpoints), while booking API p95 rose in each reported 4-worker value relative to the corresponding position only if these run pairs are intended pairs; pairing is not specified, so do not claim a paired effect.
- **Hypothesis:** additional workers may increase resource contention for booking. CPU, DB, pool wait, and transaction metrics are absent, so the cause is unverified.

### Trade-off
- Bulk jobs completed faster; booking latency used more of its target and exceeded it once. No resource or recovery cost is measured.

### Decision
- **NEEDS_MORE_EVIDENCE**, limited to the tested worker-pool choice. An acceptable alternative is to retain 2 workers until a controlled intermediate run is available.

### Next Steps
- Hypothesis: an intermediate worker count may reduce bulk delay without missing booking p95.
- Change: worker count only. Controls: same host, workload, data, run length, warm-up, and endpoint. Measure raw booking latencies, bulk end-to-end completion, CPU/GC, DB pool acquisition/hold time, and errors. Success: every required project target and integrity invariant passes. Stop: if 2 or 3 workers meet requirements with no agreed need for further gains, retain the simpler setting.
