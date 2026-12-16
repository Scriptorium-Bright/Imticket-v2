# Cache fault tolerance experiment artifacts

This directory stores executable artifacts and raw evidence for `docs/cache-architecture/` Phase 3–4. Plans, analysis, per-version documents and decision records remain under `docs/cache-architecture/`.

## Artifact tree

- `scripts/`: fault controller, fixture probe, validators; target must be pinned to `imticket-seat-cache` project labels.
- `configs/`: isolated Compose override, Redis persistence/memory profiles, fault duration and workload settings.
- `workloads/`: deterministic seat, reservation and payment scenarios.
- `raw-results/`: immutable per-run logs, JSON, metrics, SQL snapshots and fault timeline.
- `processed-results/`: derived per-run summaries and comparison data. Never overwrite raw results.
- `verification/`: read-only reconciliation SQL and invariant results.

Current fault probes target only the dedicated OCI Compose project `imticket-seat-cache`. Each run stores a dedicated fault-run ID, image/container metadata, raw JSON and service logs here; tokens/account credentials are removed by the runner. The earlier performance matrix remains under `k6/results/` and is not overwritten.

The [V4 RR diagnostic](raw-results/v4-rr-diagnostic/20261215T122403Z/) is a normal-load diagnostic, not a fault injection. It captured recurring InnoDB deadlocks in `SeatProjectionWorker` over three 1,000-seat/1,500-user repeats. It is preserved separately from the original 30-run performance matrix.

F01 seat Redis outage/rebuild completed three times each for V1–V4. F01-Q Queue Redis stop/restart, F02 committed response loss/idempotent replay, and F07 MySQL SIGKILL/restart each completed three times for V0–V4 under RC. F03/F04 write-back job recovery completed three times under both RR and RC for V3/V4. F05 duplicate job replay/ID ordering and controlled SQL-failure rollback/retry completed three times under RC for V3/V4; semantic state reversal remains untested because jobs contain seat IDs without state versions. F06 cold/warm concurrent seat-map bursts completed three times for V0–V4. F08 seat Redis endpoint partition completed three times per V1–V4; MySQL endpoint partition completed three times per V0–V4 under a matched 40-second RC window, with app DB-read recovery and booking/map reconciliation passing 15/15. The F08 MySQL egress-delay cells (100ms/64 GET and 1000ms/200 GET) and Queue Redis endpoint partition also completed three times per V0–V4. F09 explicit seat Redis `FLUSHDB`/DB-based rebuild, F10 durable test-provider reconciliation, F11 callback-failure/stale-map, and F13 `allkeys-lru` eviction plus `noeviction` write rejection completed in their applicable matrices. F11 passed 12/12 primary assertions; F12 delayed duplicate ID-only transition replay passed 6/6 gates for V3/V4. F13 covered V1–V4 with 24 qualified runs and no immediate stale map; it used a 30-seat fixture, not host OOM. Each probe uses disposable data in the OCI lab and retains sanitized raw artifacts; temporary account/token files are removed. Remaining boundaries include booking writes under MySQL delay, Queue Redis memory-loss/failover, real PG and response-received/DB-commit crash, multi-instance stale-fill and payload-bearing worker order/concurrency, and DB/Redis durable-storage recovery.

The first direct-disconnect F02 harness attempt is preserved as `INCONCLUSIVE_INITIAL_HARNESS`: Nginx returned 499 and the application did not create an idempotency row. It is excluded from the qualified 3-run comparison. The later loopback response-drop relay waited for upstream HTTP 200 before discarding the client response. The initial F01-Q runner attempt omitted `K6_QUEUE_ENABLED=true`; its fixture GET returned 403 before Redis fault injection and it is excluded from the 3-run matrix.
