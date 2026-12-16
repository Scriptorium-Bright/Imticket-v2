# V3 Fault Tolerance

## F01 seat Redis outage/restart

Three 50-seat single-booking probes passed. All outage and post-restart map reads returned `LOCKED`; Queue Redis returned PONG; the MySQL reservation stayed `PENDING_PAYMENT`. In one repetition the pre-fault physical projection was `AVAILABLE` with one pending job; while Redis was down the worker applied `LOCKED` and removed the job. All final job queues were empty and fixtures were reconciled.

This shows Redis is not required for the worker to project state and the public map uses the ledger overlay. It does not prove that a committed job survives application/database crash or uncertain worker commit. Long drain under the 1,000/1,500 workload is still a performance/availability concern.

## F01-Q Queue Redis stop/restart

Under RC, 3/3 runs returned HTTP 503 for a new entrant and Nginx auth-request HTTP 500 for a previously admitted booking request while Queue Redis was stopped. The outage produced no idempotency row, reservation or seat link. After Redis process restart, the admitted permit remained active; a new member joined; and same-key booking retry/replay reached one `PENDING_PAYMENT` reservation and `LOCKED` seat/map. Projection jobs drained to zero. Redis volume/AOF were kept.

## F02 committed response loss

Under RC, 3/3 runs had the relay receive upstream HTTP 200 and discard it. The client did not read a response; DB retained one `SUCCEEDED` idempotency row, one `PENDING_PAYMENT` reservation and one `LOCKED` seat link. Two same-key retries returned the same reservation ID, the public map was `LOCKED`, and the projection job drained to zero. App SIGKILL between commit and response, confirmed payment and PG reconciliation remain untested.

## F07 MySQL SIGKILL/restart

Under RC, 3/3 outages returned HTTP 503 for a new reservation after it reached the endpoint. An earlier committed hold survived MySQL restart. After DB recovery the same idempotency key retry/replay created one reservation and one seat link in 3/3; write-back jobs drained to zero. The MySQL volume remained. Confirmed-payment, booking writes under delay, Queue Redis data loss/failover, DB-volume loss and PG reconciliation remain untested; read-only one-way delay probes are summarized below.


## F06 cold/warm burst

RC, 50-seat fixture, 64 simultaneous requests per wave, three runs per version: 192/192 valid cold maps and 192/192 valid warm maps. Median p95 was 215.3ms cold / 198.0ms warm; `Innodb_rows_read` median was 50/0. Seat-cache metrics showed one miss/fill plus 63 hits in the cold wave and 64 hits in the warm wave. This verifies cache-fill convergence only at the tested small concurrency; 1,500-user stampede, CPU/memory peaks and attributed storage I/O remain unverified.

## F09 explicit seat Redis keyspace loss

RC, 3/3: `FLUSHDB` changed seat-cache key count 3–4→0; the first DB-backed map read recreated two map keys. The `PENDING_PAYMENT` ledger and physical `LOCKED` seat survived; map returned `LOCKED`. Projection jobs drained to zero. MySQL, Queue Redis, the Redis volume and app remained running, so this proves DB-backed cache rebuild only. It does not test Redis volume loss or a service RTO.

## F08 seat Redis network partition

RC, 3/3: the seat Redis endpoint was removed from the dedicated Compose network while the Redis process stayed alive (`PING` from `docker exec` returned PONG). Queue Redis stayed available. The map returned `LOCKED` during partition and after reconnect, matching the surviving `PENDING_PAYMENT` / physical `LOCKED` state. Disconnect-to-map/DB-snapshot probe elapsed median/range was 0.621 s (0.606–0.637 s); this is not handler latency or service RTO. Prometheus `read_fallback` cumulative counter delta was 2 per probe. This seat-Redis-only probe did not test DB network, packet delay, blackhole timeout, pool exhaustion or sustained traffic. Queue Redis endpoint partition is covered by the separate F08 cell below.
## F05 duplicate projection job replay and ID ordering

RC, 3/3: two normal jobs for one seat were duplicated to four, and their `created_at` ordering was reversed against ID ordering. The worker drains by ID; all four jobs cleared in every run. Reservation/payment ended `CONFIRMED`/`APPLIED`, physical seat/map were `RESERVED`, and payment attempts/seat links remained 1/1. A separate controlled SQLSTATE 45000 failure at the job-delete boundary also passed 3/3: projection UPDATE and job deletion rolled back together, leaving physical seat `AVAILABLE` and two jobs pending; after trigger removal the scheduler retried and reconciled the map to `RESERVED`. The job schema has no state/version payload, so semantic old/new state reversal cannot be tested. SIGKILL and uncertain commit acknowledgement remain untested.

## F08 MySQL endpoint network partition

RC, 40-second target window, 3/3: MySQL process stayed alive, and the ledger-backed warm map remained available in all repeats. A new reservation failed during isolation; after reconnect, the app's DB-backed read recovered automatically in median 0.069 seconds (0.024–0.079), with no app restart. Existing pending booking and same-key replay produced one reservation/link, final map matched DB, and projection jobs drained to zero in all runs. [Processed F08 summary](../../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-network-partition-summary.csv).

## F08 Queue Redis endpoint network partition

RC, 40-second target window, 3/3: Queue Redis process PING remained PONG while only its endpoint was detached. Queue join, existing status and reservation preflight returned HTTP 503; outage idempotency row/reservation/seat link remained 0 and the target seat stayed `AVAILABLE`. An existing `PENDING_PAYMENT` booking and active queue permit survived. After reconnect, the old permit remained admitted, a new entrant was admitted, same-key retry/replay returned one reservation/link, final map matched both `LOCKED` seats, and projection queue drained. Partition command-window median/range was 40.033 seconds (40.031–40.034), not a wire-level outage or service RTO. Queue Redis data loss/failover remains untested. [Processed Queue Redis F08](../../../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv).

## F08 MySQL egress delay and Hikari observation

RC, 50-seat fixture, 64 cold GETs and 100ms one-way egress delay, 3/3: all reads succeeded; delayed p95 median was 490.6ms and acquisition timeout delta 0. Under 200 GET/1000ms stress, only 29/200 requests returned valid maps in each of 3 runs; the other 171 per run hit the probe's 60-second client read timeout (no HTTP status was received). Delayed p95 was 60,216.4ms median, sampled Hikari pending and acquisition timeouts were 0, and `Innodb_rows_read` was 1,450–1,500. After qdisc removal, all 200 recovery reads succeeded in 3/3 (p95 median 1,179.7ms); DB seats, projection queue and qdisc gates also passed. The cold loader uses both physical seat-map and reservation-ledger queries before cache fill, within the 2-second TTL and synchronized miss path; this is consistent with repeated cold scans under the injected delay, but lock wait was not directly traced. [200/1000 raw](../../../../experiments/cache-fault-tolerance/raw-results/f08-mysql-latency-pool/primary/v3/RC/delay-1000ms/) · [CSV](../../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv).

## F10 durable provider approval and app SIGKILL

RC, 50-seat fixture, 3/3: an isolated PortOne-shaped provider durably stored PAID; its first lookup was blocked while the app received SIGKILL (container exit 137). The first verify returned HTTP 502 in each run, and DB stayed READY / PENDING_PAYMENT / LOCKED. After app restart, retry re-read the same provider transaction and committed APPLIED / CONFIRMED / RESERVED, with one verified attempt, one confirmation outbox row and zero pending projection jobs. Seat map was RESERVED in 3/3. App start to Nginx health UP median was 15.851s (range 15.700–16.714s); this is a narrow readiness interval, not service RTO.

This verifies recovery when the app dies before its first provider response reaches application code. It does not test a crash after receiving PAID but before local DB commit, real PG behavior, provider storage loss or MySQL volume loss. [Raw V3 runs](../../../../experiments/cache-fault-tolerance/raw-results/f10-payment-reconciliation/v3/RC/) · [Processed summary](../../../../experiments/cache-fault-tolerance/processed-results/f10-payment-reconciliation-summary.csv).

## F11 post-commit invalidation and write-back job

RC, 50-seat fixture, 20-second cache TTL, 3/3: denying seat Redis EVAL/EVALSHA made the cache callback fail after booking commit and the map still returned stale `AVAILABLE`, with 18.782–19.097 seconds of TTL remaining. A competing account received HTTP 409 `SEAT_UNAVAILABLE`; active reservation/link counts stayed 1/1. In one run the immediate DB snapshot had physical `AVAILABLE` plus one pending projection job; the worker later projected `LOCKED` and drained the job. After TTL expiry (18.565–18.754 seconds from the stale read), the public map was `LOCKED`; all 11 assertions passed each run, with the stock ACL restored exactly. This establishes the DB ledger protection under one callback failure mode; it does not test a 2-second production TTL, worker crash, Redis network loss, or multi-instance race. [F11 raw](../../../../experiments/cache-fault-tolerance/raw-results/f11-cache-invalidation-failure/v3/RC/) · [summary CSV](../../../../experiments/cache-fault-tolerance/processed-results/f11-cache-invalidation-failure-summary.csv).

## F12 delayed duplicate transition-job replay

RC, 50-seat fixture, 3/3: the probe created a pending reservation, advanced only its disposable expiry timestamp so the real scheduler expired it, re-held the same seat, and confirmed payment through the local FAKE gateway. Four seat-ID-only projection jobs accumulated across EXPIRED/re-hold/CONFIRMED transitions. Four duplicate jobs were added and created_at was made descending against job ID. The worker restarted at 500ms polling and batch size 1. All three runs reached EXPIRED / CONFIRMED / APPLIED, one active reservation/link, one verified attempt, one confirmation outbox row, physical/map RESERVED, and zero pending jobs.

App restart request to empty queue had a median of 23.540s (23.110–23.789); from the first observed completion to empty queue was 3.581s (3.546–3.587). The first completed job moved the physical seat from AVAILABLE to RESERVED; later jobs kept it RESERVED by reading the current ledger. The first interval includes container recreation/startup, not just SQL processing. Because jobs contain only seat IDs, this does not verify payload-bearing stale-state rejection, concurrent workers, RR, process crash or uncertain commit. [F12 raw](../../../../experiments/cache-fault-tolerance/raw-results/f12-writeback-transition-order/v3/RC/) · [summary CSV](../../../../experiments/cache-fault-tolerance/processed-results/f12-writeback-transition-order-summary.csv).

## Conclusion

The bounded F01/F02/F03/F04/F05/F06/F07/F08/F09/F10/F11/F12/F13 integrity and recovery gates passed for their tested boundaries. F10 used an independent durable test provider and recovered 3/3 after pre-response app SIGKILL; real PG and response-received/DB-commit behavior remain open. F11 returned a stale `AVAILABLE` map after a failed callback, rejected a competing reservation through the ledger, and converged after TTL; the 20-second profile is not the normal 2-second TTL. F12's delayed duplicate ID-only jobs converged to the current ledger in 3/3, but status-bearing event ordering, concurrent workers and uncertain commit remain open. The 200-GET/1000ms F08 stress exposed a V3 cold-read availability failure: 171/200 client requests timed out at 60 seconds in each run despite zero sampled Hikari acquisition timeouts; the path recovered after delay removal. MySQL volume loss, worker commit uncertainty, booking writes under delay and remaining hard gates remain open. Overall candidate: `HOLD / Unverified`.

Evidence: [raw V3 F01 runs](../../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v3/), [raw V3 F01-Q runs](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v3/RC/), [raw V3 F02 runs](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v3/RC/), [raw V3 F05 replay](../../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-job-order/v3/RC/), [raw V3 F05 rollback](../../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/v3/RC/), [F05 rollback CSV](../../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-rollback-summary.csv), [raw V3 F07 runs](../../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v3/RC/), [F03/F04 recovery](../../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v3/), [comparison](../../comparison/fault-tolerance-comparison.md).
