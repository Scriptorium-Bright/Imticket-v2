# SLI and SLO evaluation

An SLI is a measured service-quality indicator; an SLO is a target for that indicator over a stated population and window. Start with the user need and exact event boundary. A local load-test threshold is not an operating-period SLO, and a proposed project target is not a universal recommendation.

For event-count SLIs, show:

`SLI = good events / eligible total events`

Also report the numerator, denominator, and bad-event count. Define eligibility and whether timeouts, retries, business rejections, or missing telemetry count as good/bad. If the user gives a latency objective such as “95% of eligible requests <= T”, count raw eligible request samples at or below T when available. A run-level p95 can only support a run-summary check; it does not reveal the exact good-event ratio unless the raw distribution is available.

Error budget for a count-based objective is `eligible_total × (1 - target_fraction)` over that objective's stated evaluation window. Keep fractional expected budget explicit; do not round away a failure. A finite load test can report the test objective's count-based budget only when its event population is defined. Do not present it as rolling production SLO compliance.

## Percentiles and histograms

Never average separate run percentiles and label the result a pooled percentile. Never add stage percentiles to infer an E2E percentile. Use raw samples or mergeable histogram bucket counts covering the same interval and labels. Prometheus summaries generally cannot be aggregated across instances for a quantile; classic histograms can be aggregated by bucket before `histogram_quantile`, which interpolates within a bucket. Report bucket resolution and resulting uncertainty. A bucket's upper bound is a bound, not an exact sample quantile.

Separate performance SLOs from integrity invariants (for example, duplicate sale count = 0) and availability/error objectives. Passing one does not imply passing another.

Primary references: [Google SRE SLOs](https://sre.google/sre-book/service-level-objectives/), [SRE Workbook: Implementing SLOs](https://sre.google/workbook/implementing-slos/), [Prometheus histograms and summaries](https://prometheus.io/docs/practices/histograms/), [Prometheus histogram_quantile](https://prometheus.io/docs/prometheus/latest/querying/functions/), [k6 thresholds](https://grafana.com/docs/k6/latest/using-k6/thresholds/).
