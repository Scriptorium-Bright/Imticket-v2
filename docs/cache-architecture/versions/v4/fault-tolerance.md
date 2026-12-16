# V4 Fault Tolerance

## F01 seat Redis outage/restart

Three 50-seat single-booking probes passed. All outage and recovery maps returned `LOCKED`; MySQL retained the `PENDING_PAYMENT` reservation; Queue Redis returned PONG; final projection queue was empty. The `filled` metric increased after Redis restart. A later post-probe key count was 0 in two runs because the cache data TTL is 2s; the map request succeeded and this count was not used as a cache-rebuild failure.

## Separate RR worker deadlock diagnostic

In a separate 1,000-seat/1,500-user RR diagnostic, worker failure counters increased 9/7/32 in three repeats. Stack traces showed MySQL deadlock 1213 in `SeatProjectionWorker.drain`. The representative InnoDB graph showed the reservation and worker transactions waiting on seat/job locks in opposite order. Subsequent polls drained the queue, but worker stability remains a risk. F01 uses one seat under RC and does not cover that contention.

## F03/F04 RC app + Redis crash recovery

After committing a confirmed reservation/payment and two projection jobs, the app and seat Redis were SIGKILLed. Redis restarted empty and the app restarted with 100ms polling. Under RC and RR separately, 3/3 runs preserved DB reservation/payment and one payment attempt, drained the job queue from two to zero, and reconciled physical seat and API map to `RESERVED`. Fault-to-reconcile probe time was 18.683–20.642 seconds under RC and 18.618–20.429 seconds under RR. These are not service RTOs; MySQL was not failed, and the Fake PG record was not independently queried. The RR probe had only two jobs and did not reproduce the 1,500-user deadlock workload.

## F07 MySQL SIGKILL/restart

Under RC, 3/3 outages returned HTTP 503 for a new reservation after it reached the endpoint. A previously committed hold survived MySQL restart. After DB recovery, same-key retry/replay produced one reservation and seat link in 3/3, and V4 projection jobs drained to zero. The MySQL volume remained. Confirmed payment, booking writes under delay, Queue Redis data loss/failover, DB-volume loss and PG reconciliation remain untested; read-only one-way delay probes are summarized below.

## F02 committed response loss

Under RC, 3/3 runs had the relay receive upstream HTTP 200 and discard it before client delivery. DB retained one `SUCCEEDED` idempotency row, one `PENDING_PAYMENT` reservation and one `LOCKED` seat link. Two same-key retries returned the same ID, the public map returned `LOCKED`, and projection jobs drained to zero. App SIGKILL at the commit/response boundary, confirmed payment and PG reconciliation remain untested.

## F01-Q Queue Redis stop/restart

Under RC, 3/3 runs blocked a new entrant with HTTP 503 and a previously admitted booking request with Nginx auth-request HTTP 500 while Queue Redis was unavailable. The reservation ledger stayed unchanged during the outage. After process restart, the previous permit remained admitted, a new member entered, and same-key retry/replay yielded one pending reservation and `LOCKED` seat/map; projection jobs drained to zero. The queue data volume/AOF remained intact.


## F06 cold/warm burst

RC, 50-seat fixture, 64 simultaneous requests per wave, three runs per version: 192/192 valid cold maps and 192/192 valid warm maps. Median p95 was 233.6ms cold / 212.9ms warm; `Innodb_rows_read` median was 50/0. Seat-cache metrics showed one miss/fill plus 63 hits in the cold wave and 64 hits in the warm wave. This verifies cache-fill convergence only at the tested small concurrency; 1,500-user stampede, CPU/memory peaks and attributed storage I/O remain unverified.

## F09 explicit seat Redis keyspace loss

RC, 3/3: `FLUSHDB` changed seat-cache key count 3–4→0; the first DB-backed map read recreated two map keys. The `PENDING_PAYMENT` ledger and physical `LOCKED` seat survived; map returned `LOCKED`. Projection jobs drained to zero. MySQL, Queue Redis, the Redis volume and app remained running, so this proves DB-backed cache rebuild only. It does not test Redis volume loss or a service RTO.

## F08 seat Redis network partition

RC, 3/3: the seat Redis endpoint was removed from the dedicated Compose network while the Redis process stayed alive (`PING` from `docker exec` returned PONG). Queue Redis stayed available. The map returned `LOCKED` during partition and after reconnect, matching the surviving `PENDING_PAYMENT` / physical `LOCKED` state. Disconnect-to-map/DB-snapshot probe elapsed median/range was 0.605 s (0.592–0.659 s); this is not handler latency or service RTO. Prometheus `read_fallback` cumulative counter delta was 2 per probe. This seat-Redis-only probe did not test DB network, packet delay, blackhole timeout, pool exhaustion or sustained traffic. Queue Redis endpoint partition is covered by the separate F08 cell below.
## F05 duplicate projection job replay and ID ordering

RC, 3/3: two normal jobs for one seat were duplicated to four, and their `created_at` ordering was reversed against ID ordering. The worker drains by ID; all four jobs cleared in every run. Reservation/payment ended `CONFIRMED`/`APPLIED`, physical seat/map were `RESERVED`, and payment attempts/seat links remained 1/1. A separate controlled SQLSTATE 45000 failure at the job-delete boundary also passed 3/3: projection UPDATE and job deletion rolled back together, leaving physical seat `AVAILABLE` and two jobs pending; after trigger removal the scheduler retried and reconciled the map to `RESERVED`. The job schema has no state/version payload, so semantic old/new state reversal cannot be tested. SIGKILL and uncertain commit acknowledgement remain untested.

## F08 MySQL endpoint network partition

RC, 40-second target window, 3/3: MySQL stayed alive and the ledger-backed warmed map remained available during partition. The new reservation failed; after reconnect, the app DB read recovered automatically in median 0.064 seconds (0.025–9.233) without app restart. Existing pending booking, same-key retry, final map/DB reconciliation and projection drain passed 3/3. The range contains a 9.233-second outlier; this bounded sample does not rank versions or establish an RTO. [Processed F08 summary](../../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-network-partition-summary.csv).

## F08 Queue Redis endpoint network partition

RC, 40-second target window, 3/3: Queue Redis process PING remained PONG while only its endpoint was detached. Queue join, existing status and reservation preflight returned HTTP 503; outage idempotency row/reservation/seat link remained 0 and the target seat stayed `AVAILABLE`. An existing `PENDING_PAYMENT` booking and active queue permit survived. After reconnect, the old permit remained admitted, a new entrant was admitted, same-key retry/replay returned one reservation/link, final map matched both `LOCKED` seats, and projection queue drained. Partition command-window median/range was 40.033 seconds (40.031–40.034), not a wire-level outage or service RTO. Queue Redis data loss/failover remains untested. [Processed Queue Redis F08](../../../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv).

## F08 MySQL egress delay and Hikari observation

RC, 50-seat fixture, 64 cold GETs and 100ms one-way egress delay, 3/3: all reads succeeded; delayed p95 median was 484.1ms and acquisition timeout delta 0. Under 200 GET/1000ms stress, 29, 29 and 28 requests returned valid maps; the remaining 171, 171 and 172 hit the probe's 60-second client read timeout without an HTTP status. Delayed p95 median was 60,213.4ms; sampled Hikari pending maxima were 2, 0 and 0, with no acquisition timeout; `Innodb_rows_read` was 1,400–1,500. After qdisc removal, recovery returned 200/200 in 3/3 (p95 median 1,372.0ms), and DB seats, projection queue and qdisc gates passed. The V3/V4 cold map path includes both the physical map and reservation-ledger queries before cache fill, under a 2-second TTL and synchronized miss path. Repeated cold scans are consistent with the observed rows-read, although lock wait was not directly traced. This does not resolve V4's separate RR worker deadlock. [200/1000 raw](../../../../experiments/cache-fault-tolerance/raw-results/f08-mysql-latency-pool/primary/v4/RC/delay-1000ms/) · [CSV](../../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv).

## F10 durable provider approval and app SIGKILL

RC, 50-seat fixture, 3/3: an isolated PortOne-shaped provider durably stored PAID; its first lookup was blocked while the app received SIGKILL (container exit 137). The first verify returned HTTP 502 in each run, and DB stayed READY / PENDING_PAYMENT / LOCKED. After app restart, retry re-read the same provider transaction and committed APPLIED / CONFIRMED / RESERVED, with one verified attempt, one confirmation outbox row and zero pending projection jobs. Seat map was RESERVED in 3/3. App start to Nginx health UP median was 15.826s (range 15.680–16.813s); this is a narrow readiness interval, not service RTO.

This verifies recovery when the app dies before its first provider response reaches application code. It does not test a crash after receiving PAID but before local DB commit, real PG behavior, provider storage loss or MySQL volume loss. [Raw V4 runs](../../../../experiments/cache-fault-tolerance/raw-results/f10-payment-reconciliation/v4/RC/) · [Processed summary](../../../../experiments/cache-fault-tolerance/processed-results/f10-payment-reconciliation-summary.csv).

## F11 post-commit invalidation and coalescing job

RC, 50-seat fixture, 20-second cache TTL, 3/3: EVAL/EVALSHA denial failed the callback while the MySQL booking transaction succeeded. The map remained stale `AVAILABLE` with 18.819–19.076 seconds of TTL remaining. A second account received HTTP 409 `SEAT_UNAVAILABLE`; active reservation/link counts stayed 1/1. After TTL expiry (18.480–18.774 seconds waiting from the stale read), the map returned `LOCKED`, the physical projection was `LOCKED`, and pending jobs were zero. All 11 assertions passed each run and the ACL text matched its baseline after restoration. This is a Lua permission failure, not worker ordering, network failure, Redis loss, or the normal 2-second TTL. [F11 raw](../../../../experiments/cache-fault-tolerance/raw-results/f11-cache-invalidation-failure/v4/RC/) · [summary CSV](../../../../experiments/cache-fault-tolerance/processed-results/f11-cache-invalidation-failure-summary.csv).

## F12 delayed duplicate transition-job replay

RC, 50-seat fixture, 3/3: the probe created a pending reservation, advanced only its disposable expiry timestamp so the real scheduler expired it, re-held the same seat, and confirmed payment through the local FAKE gateway. Four seat-ID-only projection jobs accumulated across EXPIRED/re-hold/CONFIRMED transitions. Four duplicate jobs were added and created_at was made descending against job ID. The worker restarted at 500ms polling and batch size 1. All three runs reached EXPIRED / CONFIRMED / APPLIED, one active reservation/link, one verified attempt, one confirmation outbox row, physical/map RESERVED, and zero pending jobs.

App restart request to empty queue had a median of 23.950s (23.832–24.023); from the first observed completion to empty queue was 3.762s (3.621–3.814). The first completed job moved the physical seat from AVAILABLE to RESERVED; later jobs kept it RESERVED by reading the current ledger. The first interval includes container recreation/startup, not just SQL processing. Because jobs contain only seat IDs, this does not verify payload-bearing stale-state rejection, concurrent workers, RR, process crash or uncertain commit. [F12 raw](../../../../experiments/cache-fault-tolerance/raw-results/f12-writeback-transition-order/v4/RC/) · [summary CSV](../../../../experiments/cache-fault-tolerance/processed-results/f12-writeback-transition-order-summary.csv).

## Conclusion

The bounded F01/F02/F03/F04/F05/F06/F07/F08/F09/F10/F11/F12/F13 integrity gates passed for their tested boundaries. F10 used an independent durable test provider and recovered 3/3 after pre-response app SIGKILL; real PG and response-received/DB-commit behavior remain open. F11 showed a stale map after callback failure, but MySQL ledger validation rejected the competing reservation and TTL expiry restored `LOCKED`; this used a 20-second TTL. F12's delayed duplicate ID-only jobs converged to the current ledger in 3/3, but status-bearing event ordering, concurrent workers and uncertain commit remain open. The 200-GET/1000ms F08 stress exposed the same V3/V4 cold-read availability failure: 171–172 of 200 requests hit the 60-second client read timeout in all runs, with zero acquisition timeouts. The path recovered after delay removal. Other SIGKILL/uncertain commit, repeated RR worker deadlocks and other crash/recovery gates remain unresolved. Overall candidate: `HOLD / Unverified`.

Evidence: [raw V4 F01](../../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v4/), [raw V4 F01-Q](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v4/RC/), [raw V4 F02](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v4/RC/), [raw V4 F05 replay](../../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-job-order/v4/RC/), [raw V4 F05 rollback](../../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/v4/RC/), [F05 rollback CSV](../../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-rollback-summary.csv), [raw V4 F07](../../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v4/RC/), [raw V4 RC recovery](../../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v4/RC/), [raw V4 RR recovery](../../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v4/RR/), [RR diagnostic](../../../../experiments/cache-fault-tolerance/raw-results/v4-rr-diagnostic/20261215T122403Z/), [comparison](../../comparison/fault-tolerance-comparison.md).
