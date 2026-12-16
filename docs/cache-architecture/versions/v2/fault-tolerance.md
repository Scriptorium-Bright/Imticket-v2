# V2 Fault Tolerance

## F01 seat Redis outage/restart

Three 50-seat single-booking probes passed. All outage and post-restart map reads returned `LOCKED`; each run incremented `read_fallback` once; Queue Redis returned PONG; MySQL retained the `PENDING_PAYMENT` reservation and `LOCKED` seat. The booking also incremented `write_through_updated`. Redis was ready in 0.407–0.412s, and fixtures were reconciled and removed.

This validates a narrow read fallback and cache rebuild. F13 also passed `allkeys-lru` eviction and `noeviction` write-rejection probes 3/3 each in RC; forced cache misses returned DB-backed `LOCKED`. Redis update failure after MySQL commit, callback crash, stale version ordering, and payment result ambiguity remain untested. A bounded single-request booking-write delay cell is now recorded below; it does not cover sustained traffic or Redis failure during the callback. F13 was a 30-seat Redis dataset probe, not host OOM or high-load eviction. RTO target was not defined.

## F01-Q Queue Redis stop/restart

Under RC, 3/3 runs returned HTTP 503 for a new Queue join and Nginx auth-request HTTP 500 for an admitted booking attempt during Queue Redis outage. There was no idempotency/reservation/seat write; the physical seat remained `AVAILABLE`. After restart, the prior permit remained admitted, a new join succeeded, and same-key retry/replay returned one `PENDING_PAYMENT` reservation with seat/map `LOCKED`. Queue Redis AOF/volume were kept.

## F02 committed response loss

Under RC, 3/3 runs had the relay receive upstream HTTP 200 and drop it before the client read a response. DB retained one `SUCCEEDED` idempotency row, one `PENDING_PAYMENT` reservation and one `LOCKED` seat link; two same-key retries returned the original reservation ID, and the map returned `LOCKED`. This does not test app SIGKILL between commit and response, after-commit Lua failure, confirmed payment or PG reconciliation.

## F07 MySQL SIGKILL/restart

Under RC, 3/3 outages returned HTTP 503 for a new reservation after it reached the reservation endpoint. A committed `PENDING_PAYMENT` reservation and `LOCKED` seat survived MySQL container SIGKILL/restart. After SQL readiness, the same-key retry and replay returned one reservation/seat link in 3/3. The MySQL volume remained; volume loss and PG reconciliation remain untested. Read-only delay probes are summarized below; a separate single-request booking-write delay result is linked below.


## F06 cold/warm burst

RC, 50-seat fixture, 64 simultaneous requests per wave, three runs per version: 192/192 valid cold maps and 192/192 valid warm maps. Median p95 was 172.7ms cold / 154.1ms warm; `Innodb_rows_read` median was 50/0. Seat-cache metrics showed one miss/fill plus 63 hits in the cold wave and 64 hits in the warm wave. This verifies cache-fill convergence only at the tested small concurrency; 1,500-VU stampede, CPU/memory peaks and attributed storage I/O remain unverified.

## F09 explicit seat Redis keyspace loss

RC, 3/3: `FLUSHDB` changed seat-cache key count 3–5→0; the first DB-backed map read recreated two map keys. The `PENDING_PAYMENT` ledger and physical `LOCKED` seat survived; map returned `LOCKED`. MySQL, Queue Redis, the Redis volume and app remained running, so this proves DB-backed cache rebuild only. It does not test Redis volume loss or a service RTO.

## F08 seat Redis network partition

RC, 3/3: the seat Redis endpoint was removed from the dedicated Compose network while the Redis process stayed alive (`PING` from `docker exec` returned PONG). Queue Redis stayed available. The map returned `LOCKED` during partition and after reconnect, matching the surviving `PENDING_PAYMENT` / physical `LOCKED` state. Disconnect-to-map/DB-snapshot probe elapsed median/range was 0.470 s (0.467–0.482 s); this is not handler latency or service RTO. Prometheus `read_fallback` cumulative counter delta was 1 per probe. This seat-Redis-only probe did not test DB network, packet delay, blackhole timeout, pool exhaustion or sustained traffic. Queue Redis endpoint partition is covered by the separate F08 cell below.
## F08 MySQL endpoint network partition

RC, 40-second target window, 3/3: the warmed map remained available during MySQL network isolation. The new reservation request failed; after reattaching MySQL, a queue-admitted DB read recovered automatically in median 8.158 seconds (0.024–9.220), with no app restart. Existing pending booking, same-key replay, final map/DB and empty projection queue reconciled 3/3. One repeat recovered quickly while two were near 9 seconds, so this three-run median/range is descriptive only. [Processed F08 summary](../../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-network-partition-summary.csv).

## F08 Queue Redis endpoint network partition

RC, 40-second target window, 3/3: Queue Redis process PING remained PONG while only its endpoint was detached. Queue join, existing status and reservation preflight returned HTTP 503; outage idempotency row/reservation/seat link remained 0 and the target seat stayed `AVAILABLE`. An existing `PENDING_PAYMENT` booking and active queue permit survived. After reconnect, the old permit remained admitted, a new entrant was admitted, same-key retry/replay returned one reservation/link, final map matched both `LOCKED` seats, and projection queue drained. Partition command-window median/range was 40.033 seconds (40.032–40.033), not a wire-level outage or service RTO. Queue Redis data loss/failover remains untested. [Processed Queue Redis F08](../../../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv).

## F08 MySQL egress delay and Hikari observation

RC, 50-seat fixture, 64 cold GETs and 100ms one-way egress delay, 3/3: all reads succeeded; delayed p95 median was 424.3ms and acquisition timeout delta 0. The adaptive 200-GET/1000ms cell returned 200/200 valid maps in all 3 runs, with p95 median 3,440.4ms (range 3,309.7–3,479.3ms), sampled pending 0, timeout delta 0, and 100 InnoDB rows read per burst. After removing delay, recovery was 200/200 in 3/3 (p95 median 404.7ms). DB seats, empty projection queue and qdisc cleanup gates passed 3/3. This is a read-only 50-seat cell; it does not establish workload-wide capacity or a production SLO. [200/1000 raw](../../../../experiments/cache-fault-tolerance/raw-results/f08-mysql-latency-pool/primary/v2/RC/delay-1000ms/) · [CSV](../../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv).

## F08 V2 booking writes under MySQL egress delay

RC, one request at a time, 1,000-seat disposable fixture, 3 repeats per delay: the single pre-reserve completed in all six runs and reconciled to one `PENDING_PAYMENT` reservation, one idempotency row, one seat link, and a physical `LOCKED` seat. Same-key replay returned the original reservation; public map state matched the DB; qdisc cleanup and fixture deletion passed 6/6. At 100ms, delayed pre-reserve median/range was 1,349.3ms / 1,346.6–1,351.7ms and the warm-map write-through callback updated the map. At 1,000ms, median/range was 13,055.3ms / 13,054.7–14,136.1ms; the 2-second TTL had expired, so the callback cold path repopulated from MySQL. Hikari timeout delta and sampled pending peak were both 0 in all six runs. The probe used a 120-second one-off request timeout and no concurrency; proximity to the separate 15-second load-client deadline is a latency risk signal, not an observed 15-second timeout rate or capacity result. The two initial harness failures are retained but excluded from the six qualified runs. [Plan](booking-write-delay-plan.md) · [Exec](booking-write-delay-exec.md) · [raw RC runs](../../../../experiments/cache-fault-tolerance/raw-results/v2-booking-write-delay/v2/RC/) · [CSV](../../../../experiments/cache-fault-tolerance/processed-results/v2-booking-write-delay.csv).

## F10 durable provider approval and app SIGKILL

RC, 50-seat fixture, 3/3: an isolated PortOne-shaped provider durably stored PAID; its first lookup was blocked while the app received SIGKILL (container exit 137). The first verify returned HTTP 502 in each run, and DB stayed READY / PENDING_PAYMENT / LOCKED. After app restart, retry re-read the same provider transaction and committed APPLIED / CONFIRMED / RESERVED, with one verified attempt, one confirmation outbox row and zero pending projection jobs. Seat map was RESERVED in 3/3. App start to Nginx health UP median was 15.738s (range 15.722–16.714s); this is a narrow readiness interval, not service RTO.

This verifies recovery when the app dies before its first provider response reaches application code. It does not test a crash after receiving PAID but before local DB commit, real PG behavior, provider storage loss or MySQL volume loss. [Raw V2 runs](../../../../experiments/cache-fault-tolerance/raw-results/f10-payment-reconciliation/v2/RC/) · [Processed summary](../../../../experiments/cache-fault-tolerance/processed-results/f10-payment-reconciliation-summary.csv).

## F11 post-commit write-through failure

RC, 50-seat fixture, 20-second cache TTL, 3/3: EVAL/EVALSHA were denied after an `AVAILABLE` map was cached. The booking transaction committed, `write_through_failure` increased once, and the cached map still returned `AVAILABLE` with 18.846–19.068 seconds of TTL remaining. A second account's reservation returned HTTP 409 `SEAT_UNAVAILABLE`; active reservation/link counts stayed 1/1. After TTL expiry (18.474–18.760 seconds waiting from the stale read), the map returned `LOCKED`. All 11 assertions passed each run and the baseline ACL was restored exactly. This is a Lua permission-error cell with a 20-second TTL, not network/process loss, stale-version ordering or the normal 2-second interval. [F11 raw](../../../../experiments/cache-fault-tolerance/raw-results/f11-cache-invalidation-failure/v2/RC/) · [summary CSV](../../../../experiments/cache-fault-tolerance/processed-results/f11-cache-invalidation-failure-summary.csv).

## Conclusion

The bounded F01/F02/F07/F08/F09/F10/F11/F13 gates passed for their tested cases. F10 used a durable test provider and recovered 3/3 after app SIGKILL before the first provider response; real PG and response-received/DB-commit behavior remain unverified. F11 demonstrated stale map data after post-commit Lua failure, while DB ledger validation prevented the second reservation and TTL expiry rebuilt the map. V2 returned 200/200 maps through the 200-GET/1000ms MySQL egress stress in 3/3, and the separate single-request booking-write probe reconciled 6/6 at 100ms and 1,000ms delay. At 1,000ms the request took 13.05–14.14s and used the cold callback path after TTL expiry. Stale-version ordering, concurrent booking capacity, callback crash, and the remaining hard gates are unverified. Overall candidate: `HOLD / Unverified`.

Evidence: [raw V2 F01 runs](../../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v2/), [raw V2 F01-Q runs](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v2/RC/), [raw V2 F02 runs](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v2/RC/), [raw V2 F07 runs](../../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v2/RC/), [comparison](../../comparison/fault-tolerance-comparison.md).

## V2-only follow-up

The bounded booking-write follow-up is complete: [plan](booking-write-delay-plan.md), [Exec](booking-write-delay-exec.md), and [raw/processed results](../../../../experiments/cache-fault-tolerance/processed-results/v2-booking-write-delay.csv). Sustained traffic and crash-boundary cases remain open.
