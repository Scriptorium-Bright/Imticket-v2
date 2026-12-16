# Pareto Analysis · partial evidence only

## Dimensions

The intended comparison dimensions are booking/map performance, integrity, fault behavior, recovery, total resource use and operational complexity. A candidate is dominated only when evidence makes it no worse on every comparable dimension and strictly better on at least one.

## Current evidence

- V1/V2 reduced MySQL rows-read counters relative to V0 in the P1 workload; neither consistently improved the end-to-end latency distribution.
- V3/V4 reduced MySQL update counts in the measured runs, while adding projection jobs, worker load and drain time. V3 took 72–80 seconds to drain the P1 tail.
- V4 has repeated RR worker deadlocks under the normal 1,000-seat / 1,500-user workload. The low-contention crash-recovery fixture does not represent that workload.
- F06 cold/warm burst is a 50-seat, 64-request probe, not an equivalent full workload vector. F09 verifies cache reconstruction while MySQL remains healthy.
- F11 verifies DB-ledger booking rejection during one stale-map callback-failure path; F12 verifies delayed duplicate ID-only jobs re-project from the current ledger. Neither supplies comparable performance/resource vectors or proves payload-bearing semantic order under concurrency.
- CPU/memory peak, service-attributed storage/network I/O and multiple hard-gate dimensions are unavailable. F10 adds bounded evidence from a durable lab provider, but real PG behavior and the post-response/pre-DB-commit boundary remain unverified and are not scored as independent PG evidence.

## Result

No complete Pareto frontier or domination claim is supportable. The partial vectors point to plausible trade-offs: V0 has the smallest seat-cache failure surface; V1/V2 reduce selected DB reads; V3/V4 reduce selected DB updates while adding worker and queue complexity. Their values are not measured on a complete common vector, and none has cleared the hard gate. The current frontier status is `INDETERMINATE`; do not infer that a version is Pareto-optimal from the available subset.

Recompute only after eligible versions pass the gate and comparable resource, fault, recovery and performance data exist.
