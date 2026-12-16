# Scripts

Fault controller and deterministic probes are checked in here. Scripts require the exact Compose project and verify its container labels before stop/kill/network actions. Probe result JSON files retain no auth tokens or payment credentials; F08 Queue Redis application container logs are excluded from the local archive after a credential-marker scan.

- `run-f01-seat-redis.sh`: F01 seat Redis stop/restart and map/DB reconciliation.
- `run-f03-writeback-recovery.sh`: F03/F04 committed V3/V4 job recovery after app+seat Redis SIGKILL.
- `run-f07-mysql-outage.sh`: F07 MySQL SIGKILL/restart, outage rejection, preexisting reservation survival, and same-key retry.
- `run-f06-cold-cache.sh`: synchronized 64-request cold/warm seat-map burst for V0–V4; Nginx rate, MySQL counters, Redis counters, cache outcome metrics and seat-map latency are recorded.
- `run-f09-seat-redis-full-loss.sh`: explicit seat Redis `FLUSHDB`, immediate empty-keyspace check, DB-backed seat-map/cache rebuild and ledger reconciliation for V1–V4.
- `run-f10-payment-reconciliation.sh` / `payment_reconciliation_probe.py`: use a durable, PortOne-shaped lab provider; hold its first PAID lookup, SIGKILL only the app, restart, retry verification, and reconcile payment/reservation/seat/outbox state. Runner shuts down the dedicated Compose project on exit while retaining named data volumes.
- `run-f11-cache-invalidation-failure.sh` / `cache_invalidation_failure_probe.py`: deny only EVAL/EVALSHA in the dedicated seat Redis after warming an AVAILABLE map; commit a booking; observe the stale cached map, reject a competing reservation through the DB ledger, restore the exact baseline ACL, and verify TTL convergence. V1–V4 RC, three primary repetitions; uses a 20-second cache TTL to leave a measurable window.
- `summarize-f11-cache-invalidation-failure.py`: regenerate the F11 CSV from each immutable `result.json`; keeps the initial V1 pilot separate from the latest three primary runs.
- `run-f12-writeback-transition-order.sh` / `writeback_transition_order_probe.py`: for V3/V4 RC, use the application expiry scheduler to release a disposable seat, re-hold and confirm it, pause then restart the worker, reverse job timestamps relative to IDs, add duplicate ID-only jobs, and verify final ledger/seat/map reconciliation. Three primary repetitions per version; no status-bearing stale-event payload is representable by the current job schema.
- `summarize-f12-writeback-transition-order.py`: regenerate the six-row F12 summary from retained result JSON; app-restart-to-empty timing includes container recreation/startup.
- `run-f08-seat-redis-partition.sh`: detach only the dedicated seat Redis network endpoint, verify process liveness and DB-backed map fallback, reconnect the original aliases, and reconcile; DB/Queue network faults are outside this probe.
- `run-f08-mysql-partition.sh`: disconnect only the dedicated MySQL network endpoint for a fixed 40-second window, then verify app DB-read recovery, booking idempotency, map reconciliation and write-back drain across V0–V4.
- `run-f08-queue-redis-partition.sh`: detach only the dedicated Queue Redis endpoint for a fixed 40-second target, verify fail-closed admission, preserve an existing permit/hold, restore network aliases and reconcile bookings/maps across V0–V4.
- `run-f08-mysql-latency-pool.sh` / `mysql_latency_pool_probe.py`: parameterize concurrency and one-way egress delay on the dedicated MySQL host-veth. Compare cold baseline/delayed/recovery GET bursts, sample Hikari gauges, reconcile seat state and restore `noqueue` in a cleanup guard. The default cell is 64 requests/100ms; the stress cell is 200 requests/1000ms.
- `summarize-f08-mysql-latency-pool.py`: regenerate the stage-level CSV from the 100ms and 1000ms primary matrices, separate pilots and preserved harness-failure evidence; raw data remains unchanged.
- `queue_redis_network_partition_probe.py`: keep Queue Redis process alive, measure its detached command window, attempt gated booking/join/status requests, reconnect in `finally`, and verify admission and idempotent booking recovery.
- `summarize-f08-queue-redis-partition.py`: regenerate the 16-row F08 Queue Redis table; it asserts three passing primary runs per V0–V4 and keeps the pilot distinct.
- `mysql_network_partition_probe.py`: create a 50-seat fixture, preserve MySQL process/volume state, record map and reservation behavior during partition, restore the original network aliases in a `finally` guard, then retry the same idempotency key and reconcile.
- `summarize-f08-mysql-network-partition.py`: regenerate the fixed-duration F08 CSV from protocol-v4 result JSON; older exploratory protocols remain preserved but are excluded from the primary comparison.
- `seat_redis_network_probe.py`: disposable booking fixture, partition/reconnect probe, and finally-guarded endpoint reconnection.
- `summarize-f08-seat-redis-partition.py`: regenerate F08 CSV from immutable run JSON.
- `run-f05-writeback-job-order.sh`: create duplicate V3/V4 projection jobs, reverse their `created_at` order relative to IDs, wait for drain, and reconcile reservation/payment/seat/map state.
- `writeback_job_order_probe.py`: F05 disposable fixture and read-only post-run invariant snapshot; transient credentials are removed by the runner.
- `summarize-f05-writeback-job-order.py`: regenerate F05 CSV from per-run injection and verification JSON.
- `run-f05-writeback-rollback.sh`: inject a MySQL `BEFORE DELETE` trigger that forces the worker transaction to fail after seat projection update, verify rollback leaves jobs/seat unchanged, then remove the fault and verify recovery; V3/V4 RC 3/3.
- `writeback_job_rollback_probe.py`: install/remove the scoped lab trigger and capture pre-fault, rollback and post-recovery database invariants.
- `summarize-f05-writeback-rollback.py`: regenerate the controlled F05 transaction rollback summary CSV from six sanitized run records.
- `run-f13-redis-eviction.sh` / `redis_eviction_probe.py`: apply 4 MiB Redis `allkeys-lru` eviction or `noeviction` write rejection to the dedicated seat Redis; verify the targeted map key, booking ledger, DB-backed fallback, TTL convergence, write-back drain, and restore Redis settings.
- `summarize-f13-redis-eviction.py`: regenerate the 24-run F13 comparison CSV from retained result JSON.
- Python probes remove short-lived test tokens/account pools when finished; raw result files contain IDs and outcomes only.
- run-v2-booking-delay.sh / v2_booking_delay_probe.py: V2-only baseline and reservation-write requests under 100ms or 1000ms one-way MySQL response delay; records Hikari and write-through callback metrics, then reconciles the same idempotency key, DB seat/ledger, public map, and qdisc state.
- summarize-v2-booking-delay.py: regenerate the 8-record V2 CSV from retained JSON, separating six qualified runs from two preserved harness failures.
