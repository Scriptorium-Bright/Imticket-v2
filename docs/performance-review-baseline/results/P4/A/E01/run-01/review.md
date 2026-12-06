# E01 Performance Review

## Decision

The results support a descriptive conclusion: under the reported configurations, run B had lower p95 latency than run A for all six reported operations. They do not establish that any single setting caused the improvement. Admission rate and both application and MySQL CPU limits changed together, so this is a comparison of configuration bundles, not an isolated change. No SLO thresholds are supplied, so neither run can be classified as meeting or missing an SLO from this evidence.

## Comparability and validity

The case reports both runs at 3,000 VU with the same code, 1,500 seats, active permit cap of 200, and 12 SSH tunnels. Those are useful common conditions, but they do not make the runs controlled comparisons:

- Admission increased from 25/s in A to 300/s in B (12×).
- The application CPU limit changed from 2 vCPU to no configured limit.
- The MySQL CPU limit changed from 1.25 vCPU to no configured limit.

These changes are confounded. The evidence cannot separate the effect of admission rate from either CPU limit, or from interactions among them. “No limit” records a configuration, not the amount of CPU capacity actually available. Equal VU counts also do not demonstrate equal offered request rates or completed work, especially when admission differs. The common SSH tunnel count establishes the same reported load path, but not that the load generators or tunnels were unsaturated.

The input provides no run duration, arrival profile, completed request counts, throughput, errors, resource utilization/throttling, run order, repetitions, or variability. Without these, the p95 differences cannot be assessed for repeatability, workload equivalence, or whether lower latency came with acceptable completion and error behavior.

## Observed results

B’s reported p95 is lower for every metric:

| Metric | A p95 | B p95 | B reduction vs. A |
|---|---:|---:|---:|
| Join | 21.533 s | 0.323 s | 98.5% |
| Status | 8.661 s | 1.128 s | 87.0% |
| Admission queue wait | 153.974 s | 74.183 s | 51.8% |
| Seat read | 6.011 s | 3.271 s | 45.6% |
| Seat reserve | 9.634 s | 4.439 s | 53.9% |
| Payment confirmation | 10.677 s | 4.606 s | 56.9% |

These are observed p95 comparisons only. The particularly large join difference and the lower queue-wait p95 are consistent with a benefit from changing admission and/or available CPU, but they do not identify which change mattered. No causal root cause is confirmed by the supplied data.

## SLO assessment

No numeric SLO target, measurement window, or success-rate requirement is included. Therefore, report the p95 values as measurements and leave SLO status undetermined. Latency alone also does not establish service success: error rate, timeouts, and completed throughput are not given.

## Trade-offs and risks

A higher admission rate may reduce time spent waiting in the queue, as observed here, while sending work into the application faster and potentially increasing contention or failures. Removing CPU limits may allow more compute use if the host has capacity, but can also change resource contention with other workloads. The evidence contains no CPU, host-capacity, error, or throughput data to quantify these trade-offs. B’s latency advantage should therefore be treated as a result for this tested bundle, not as proof that an unconstrained production deployment will behave the same way.

## Next steps

1. Define the p95 SLOs and any error-rate and throughput requirements before judging either run.
2. Repeat the workload with the same code, data state, 3,000 VU profile, active permit cap, load path, duration, and host capacity. Randomize run order and repeat each configuration; record request arrivals and completions, errors/timeouts, throughput, p50/p95/p99, CPU use and throttling for the app and MySQL, and load-generator utilization.
3. Isolate the three changed factors: admission rate (25/s vs. 300/s), application CPU limit (2 vCPU vs. no configured limit), and MySQL CPU limit (1.25 vCPU vs. no configured limit). A 2×2×2 factorial test, keeping the other reported settings fixed, can estimate each factor and reveal interactions. Verify actual CPU capacity when testing “no limit.”
4. Compare each repeated run against the predefined SLOs and check that latency gains are not accompanied by unacceptable errors or reduced completed throughput.
