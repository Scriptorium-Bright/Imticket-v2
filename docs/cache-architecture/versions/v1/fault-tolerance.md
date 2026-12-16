# V1 Fault Tolerance

## F01 seat Redis outage/restart

Three 50-seat single-booking probes passed. All outage and post-restart map reads returned `LOCKED`; each run incremented `read_fallback` once; Queue Redis returned PONG; MySQL retained the `PENDING_PAYMENT` reservation and `LOCKED` seat. Redis was ready in 0.405–0.436s, and all test fixtures were reconciled and removed.

This validates a narrow read fallback and DB-based cache rebuild. It does not validate cold-cache stampede, cache-fill/invalidation races, application crash, DB outage, eviction, or payment result ambiguity. RTO target was not defined; the measured readiness is not application RTO.

## F01-Q Queue Redis stop/restart

Under RC, 3/3 runs returned HTTP 503 for a new Queue join and HTTP 500 from Nginx auth_request for an admitted booking attempt while Queue Redis was stopped. No idempotency claim, reservation or seat link was written; the seat stayed `AVAILABLE`. After process restart, the existing permit remained admitted, a new entrant could join, and same-key retry/replay reconciled one `PENDING_PAYMENT` booking and `LOCKED` map. Queue data volume/AOF were retained; this is not full Redis loss recovery.

## F02 committed response loss

Under RC, 3/3 runs had the relay receive upstream HTTP 200 and drop it before the client read a response. DB retained one `SUCCEEDED` idempotency row, one `PENDING_PAYMENT` reservation and one `LOCKED` seat link; two same-key retries returned the original reservation ID, and the seat map returned `LOCKED`. This does not test app SIGKILL between commit and response, cache invalidation loss, confirmed payment or PG reconciliation.

## F07 MySQL SIGKILL/restart

Under RC, 3/3 outages returned HTTP 503 for a new reservation after the request reached the reservation endpoint. A previously committed `PENDING_PAYMENT` reservation and `LOCKED` seat survived MySQL container SIGKILL/restart. After SQL readiness, the failed request's same idempotency key was retried and replayed to the same single reservation/seat link in 3/3. The MySQL volume remained. Volume loss, PG reconciliation and booking writes under delay remain untested; read-only one-way delay behavior is summarized below.


## F06 cold/warm burst

RC, 50-seat fixture, 64 simultaneous requests per wave, three runs per version: 192/192 valid cold maps and 192/192 valid warm maps. Median p95 was 172.2ms cold / 184.4ms warm; `Innodb_rows_read` median was 50/0. Seat-cache metrics showed one miss/fill plus 63 hits in the cold wave and 64 hits in the warm wave. This verifies cache-fill convergence only at the tested small concurrency; 1,500-VU stampede, CPU/memory peaks and attributed storage I/O remain unverified.

## F09 explicit seat Redis keyspace loss

RC, 3/3: `FLUSHDB` changed seat-cache key count 2–3→0; the first DB-backed map read recreated two map keys. The `PENDING_PAYMENT` ledger and physical `LOCKED` seat survived; map returned `LOCKED`. MySQL, Queue Redis, the Redis volume and app remained running, so this proves DB-backed cache rebuild only. It does not test Redis volume loss or a service RTO.

## F08 seat Redis network partition

RC, 3/3: the seat Redis endpoint was removed from the dedicated Compose network while the Redis process stayed alive (`PING` from `docker exec` returned PONG). Queue Redis stayed available. The map returned `LOCKED` during partition and after reconnect, matching the surviving `PENDING_PAYMENT` / physical `LOCKED` state. Disconnect-to-map/DB-snapshot probe elapsed median/range was 0.445 s (0.444–0.465 s); this is not handler latency or service RTO. Prometheus `read_fallback` cumulative counter delta was 1 per probe. This seat-Redis-only probe did not test DB network, packet delay, blackhole timeout, pool exhaustion or sustained traffic. Queue Redis endpoint partition is covered by the separate F08 cell below.
## F08 MySQL endpoint network partition

RC, 40-second target window, 3/3: MySQL process stayed alive and the warmed seat map returned during the DB partition in all runs. A new reservation request failed; after endpoint reconnect, the app's queue-admitted DB read recovered automatically in median 8.540 seconds (6.872–9.236) without app restart. Existing pending booking, same-key retry as one reservation/link, final map and DB reconciliation passed 3/3. [Processed F08 summary](../../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-network-partition-summary.csv).

## F08 Queue Redis endpoint network partition

RC, 40-second target window, 3/3: Queue Redis process PING remained PONG while only its endpoint was detached. Queue join, existing status and reservation preflight returned HTTP 503; outage idempotency row/reservation/seat link remained 0 and the target seat stayed `AVAILABLE`. An existing `PENDING_PAYMENT` booking and active queue permit survived. After reconnect, the old permit remained admitted, a new entrant was admitted, same-key retry/replay returned one reservation/link, final map matched both `LOCKED` seats, and projection queue drained. Partition command-window median/range was 40.033 seconds (40.031–40.034), not a wire-level outage or service RTO. Queue Redis data loss/failover remains untested. [Processed Queue Redis F08](../../../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv).

## F08 MySQL egress delay and Hikari observation

RC, 50-seat fixture, 64 cold GETs and 100ms one-way egress delay, 3/3: all reads succeeded; delayed p95 median was 363.0ms and acquisition timeout delta 0. The adaptive 200-GET/1000ms cell also returned 200/200 valid maps in all 3 runs, with p95 median 3,395.1ms (range 3,330.7–3,567.1ms), sampled pending 0, timeout delta 0, and 100 InnoDB rows read per burst. After removing delay, recovery was 200/200 in 3/3 (p95 median 397.3ms). DB seats, empty projection queue and qdisc cleanup gates passed 3/3. This is read-only behavior on a 50-seat fixture; it does not establish booking-write capacity or a production SLO. [200/1000 raw](../../../../experiments/cache-fault-tolerance/raw-results/f08-mysql-latency-pool/primary/v1/RC/delay-1000ms/) · [CSV](../../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv).

## F10 durable provider approval and app SIGKILL

RC, 50-seat fixture, 3/3: an isolated PortOne-shaped provider durably stored PAID; its first lookup was blocked while the app received SIGKILL (container exit 137). The first verify returned HTTP 502 in each run, and DB stayed READY / PENDING_PAYMENT / LOCKED. After app restart, retry re-read the same provider transaction and committed APPLIED / CONFIRMED / RESERVED, with one verified attempt, one confirmation outbox row and zero pending projection jobs. Seat map was RESERVED in 3/3. App start to Nginx health UP median was 15.774s (range 15.770–15.845s); this is a narrow readiness interval, not service RTO.

This verifies recovery when the app dies before its first provider response reaches application code. It does not test a crash after receiving PAID but before local DB commit, real PG behavior, provider storage loss or MySQL volume loss. [Raw V1 runs](../../../../experiments/cache-fault-tolerance/raw-results/f10-payment-reconciliation/v1/RC/) · [Processed summary](../../../../experiments/cache-fault-tolerance/processed-results/f10-payment-reconciliation-summary.csv).

## F11 post-commit invalidation failure

RC, 50-seat fixture, 20-second cache TTL, 3/3: EVAL/EVALSHA were denied after an `AVAILABLE` map was cached. The booking DB transaction committed, `invalidate_failure` increased once, and the next map read still returned `AVAILABLE` with 18.871–19.113 seconds of cache TTL remaining. A second account's reservation was rejected with HTTP 409 `SEAT_UNAVAILABLE`; active reservation/link counts stayed 1/1. After TTL expiry (18.488–18.835 seconds waiting from the stale read), the map returned `LOCKED`. All 11 assertions passed in each run and the baseline Redis ACL was restored exactly. This is a Lua permission error under a 20-second TTL, not network/process loss or the normal 2-second stale interval. [F11 raw](../../../../experiments/cache-fault-tolerance/raw-results/f11-cache-invalidation-failure/v1/RC/) · [summary CSV](../../../../experiments/cache-fault-tolerance/processed-results/f11-cache-invalidation-failure-summary.csv).

## Conclusion

The bounded F01/F02/F07/F08/F09/F10/F11/F13 gates passed for their tested cases. F10 used a durable test provider and recovered 3/3 after app SIGKILL before the first provider response; real PG and response-received/DB-commit behavior remain unverified. F11 observed a stale available map after callback failure, while the DB authority blocked a competing reservation and the map converged after TTL. V1 also returned 200/200 maps through the 200-GET/1000ms MySQL egress stress in 3/3, while remaining a GET-only 50-seat test. Cache-fill races, multi-instance behavior, booking writes under delay and the remaining hard gates are unverified. Overall candidate: `HOLD / Unverified`.

Evidence: [raw V1 F01 runs](../../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v1/), [raw V1 F01-Q runs](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v1/RC/), [raw V1 F02 runs](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v1/RC/), [raw V1 F07 runs](../../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v1/RC/), [comparison](../../comparison/fault-tolerance-comparison.md).
