# E01 performance review

## Validity and comparability

The two runs provide a useful descriptive comparison under the reported setup: both used 3,000 VU, the same code and 1,500 seats, 200 active permits, and 12 SSH tunnels. The reported p95 values are lower in B for all six listed timings.

They are not a controlled comparison for attributing that difference to one setting. Two material settings changed together: admission rose from 25/s to 300/s (12×), and the application and MySQL CPU limits were removed. The evidence does not isolate either change, or their interaction. It also does not report run order, repeated-run variation, arrival profile, duration, warm-up, achieved throughput, error rates, or host CPU capacity. The reported setup is therefore only partly comparable, and the size and repeatability of the observed difference are uncertain.

## Findings and SLOs

| p95 metric | A | B | Observed change |
|---|---:|---:|---:|
| Join | 21.533 s | 0.323 s | 21.210 s lower |
| Status | 8.661 s | 1.128 s | 7.533 s lower |
| Queue wait | 153.974 s | 74.183 s | 79.791 s lower |
| Seat read | 6.011 s | 3.271 s | 2.740 s lower |
| Seat reserve | 9.634 s | 4.439 s | 5.195 s lower |
| Payment confirmation | 10.677 s | 4.606 s | 6.071 s lower |

These are observed p95 differences, not evidence of statistical significance or a causal effect. No SLO thresholds are supplied, so neither run can be classified as meeting or missing its SLOs from this material.

## Cause hypotheses and trade-offs

Removing the CPU limits could have allowed the application or MySQL to use more compute and reduced CPU throttling. Raising admission could have filled the 200 active permits faster and changed the timing and intensity of database and application work. Either change, or their interaction, could explain some of the lower p95s. The available evidence contains no CPU throttling, utilization, queue-depth, throughput, or database-wait measurements to distinguish these explanations.

The higher admission setting may improve ramp-up and queue delay, while also creating a sharper workload burst and more contention. Removing CPU limits may improve latency when capacity is available, while consuming more host resources and potentially affecting other workloads. These are plausible trade-offs, not measured outcomes in this comparison.

## Decision

B was faster on every reported p95 in these runs. The evidence does not establish that a particular setting change caused the improvement, and it is insufficient to determine SLO compliance. Treat B as a promising result that needs a controlled follow-up, not as a validated configuration decision.

## Next steps

1. Repeat runs with the same workload shape, data, software, infrastructure, and run duration; alternate run order and collect multiple repetitions to quantify variation.
2. Isolate the two changed factors with a 2×2 comparison: admission at 25/s versus 300/s, crossed with the original CPU limits versus no limits. Keep active permits and all other settings fixed.
3. Record achieved throughput, errors, admission/queue depth, app and MySQL CPU utilization and throttling, and relevant database waits alongside the p95s.
4. State the SLO thresholds and evaluate each run against them, including error rate and throughput requirements if those are part of the service target.
