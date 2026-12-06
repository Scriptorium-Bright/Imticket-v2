# Performance metric map

## Four Golden Signals

Use Google's latency, traffic, errors, and saturation as the top-level service view. Separate latency for successful and failed requests if failure paths may be faster. Include user-visible end-to-end timing and internal stage timing with explicit start/end boundaries.

- **Latency:** p50/p95/p99, timeout distribution, E2E and stage duration.
- **Traffic:** offered arrival rate, started/completed work, RPS/TPS/EPS, backlog inflow/outflow.
- **Errors:** HTTP/system errors, timeout, retry, dropped iteration, missing/duplicate side effect. Separate expected business outcomes from system failures.
- **Saturation:** CPU, memory/GC, disk/network, threads, connection pools, DB locks, queue ready/unacked, and the wait time of each constrained resource.

## RED and USE

Use RED for request-oriented services: rate, errors, duration. Use USE for each resource: utilization, saturation/queueing, errors. The methods complement each other; neither is a causal diagnosis by itself. For asynchronous work, add enqueue-to-completion age, enqueue/dequeue rates, retry counts, and backlog recovery time.

## Measurement cautions

- `p95` is not a mean. A median of run-level p95 values describes the run summaries; it is not a pooled request p95.
- Do not sum p95 values from independent stage populations. Compute E2E from per-request/event timestamps or raw E2E samples.
- Record units and endpoint. `Gateway accepted`, `delivery row committed`, and `recipient received` are different events.
- Distinguish `offered`, `started`, `completed`, `failed`, `retried`, and `dropped` work.
- A queue count sample maximum is not necessarily the true time-series maximum unless sampling covers the interval at adequate resolution.

Primary references: [Google SRE Four Golden Signals](https://sre.google/sre-book/monitoring-distributed-systems/), [Grafana RED method](https://grafana.com/blog/the-red-method-how-to-instrument-your-services/), [Brendan Gregg USE method](https://www.brendangregg.com/usemethod.html), [k6 metrics](https://grafana.com/docs/k6/latest/using-k6/metrics/).
