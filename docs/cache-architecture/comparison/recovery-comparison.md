# Recovery Comparison · F01 and F03/F04 probes

## What was restored

For V1–V4, the dedicated non-persistent seat Redis process was stopped and started. On the next map request, the application returned the current `LOCKED` state and the Redis cache was repopulated (`filled` metric increased). The MySQL reservation ledger remained the authority. Queue Redis and MySQL were not stopped.

| Recovery aspect | V0 | V1 | V2 | V3 | V4 |
|---|---|---|---|---|---|
| Seat-map cache rebuild | N/A | 3/3 | 3/3 | 3/3 | 3/3 |
| Queue Redis restart; old permit and new join recovered (F01-Q) | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| DB ledger survived | Yes by architecture; not fault-tested here | 3/3 | 3/3 | 3/3 | 3/3 |
| Projection queue after reconciliation | N/A | N/A | N/A | 0 | 0 |
| Single Redis container readiness | N/A | 0.405–0.436 s | 0.407–0.412 s | 0.400–0.419 s | 0.389–0.413 s |
| RTO / RPO claim | Not measured | Not measured | Not measured | Not measured | Not measured |

## Committed projection job recovery (F03/F04)

The app and seat Redis were SIGKILLed after confirmed reservation/payment and two projection-job commits. The seat Redis was restarted empty; the MySQL container/volume remained available. Following app restart, the worker drained the DB jobs and the API rebuilt the seat map.

| Recovery aspect | V0 | V1 | V2 | V3 | V4 |
|---|---|---|---|---|---|
| App + seat Redis crash after commit | N/A to projection worker | Not tested | Not tested | RR/RC 3/3 | RR/RC 3/3 |
| Reservation/payment/attempt preserved | Not tested | Not tested | Not tested | RR/RC 3/3 | RR/RC 3/3 |
| Projection jobs 2→0; DB seat + API map RESERVED | N/A | N/A | N/A | RR/RC 3/3 | RR/RC 3/3 |
| Fault timestamp→DB/map reconcile | N/A | N/A | N/A | RC 18.588–20.807 s; RR 18.636–18.756 s | RC 18.683–20.642 s; RR 18.618–20.429 s |
| MySQL SIGKILL/restart (F07, RC) | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Successful commit, client response dropped, same-key replay (F02, RC) | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| RR / MySQL volume loss / F10 provider reconciliation | Not tested / Not tested / 3/3 test provider | Not tested / Not tested / 3/3 test provider | Not tested / Not tested / 3/3 test provider | Not tested / Not tested / 3/3 test provider | Not tested / Not tested / 3/3 test provider |

These durations are single-run probe times, not declared RTOs. The confirmed DB rows were observed before and after app+Redis failure; MySQL storage itself was not faulted. F07 killed the MySQL process but retained its volume.

## Cold cache and full seat-cache keyspace rebuild (F06/F09)

F06 exercised 64 concurrent cold map reads followed by 64 warm reads in a 50-seat fixture, three times per version. Every wave returned 192/192 valid responses per version. The measured cold/warm p95 medians were V0 277.3/203.9 ms, V1 172.2/184.4 ms, V2 172.7/154.1 ms, V3 215.3/198.0 ms, and V4 233.6/212.9 ms. They are bounded probe timings, not RTO or a 1,500-user recovery throughput result.

F09 applies only to V1–V4: full seat-cache keyspace `FLUSHDB` reached zero keys and the first DB-backed map read recreated two keys in 3/3 runs per version. The sampled pending reservation and `LOCKED` seat/map agreed; V3/V4 jobs drained to zero. F13 added `allkeys-lru` eviction and `noeviction` write rejection, each 3/3 per version: evicted map keys rebuilt and forced noeviction misses fell back to DB while the ledger stayed `PENDING_PAYMENT` and map/seat `LOCKED`. MySQL and its volume stayed online, as did the app and Queue Redis. These support only cache reconstruction from a surviving DB. They do not test R1 durable-log recovery, MySQL storage loss, selective repair, fail-closed payment reconciliation, or an agreed RTO/RPO target.

## MySQL network reconnect (F08)

MySQL stayed alive while its only project-network endpoint was disconnected for a controlled 40 seconds. V0–V4 RC each passed three runs. MySQL was reattached to its original aliases; the app then performed a queue-admitted reservation-detail read to measure when its DB path was usable again. All 15 runs recovered without restarting the app, and all booking/idempotency/map/job reconciliation gates passed.

| Recovery measurement | V0 | V1 | V2 | V3 | V4 |
|---|---:|---:|---:|---:|---:|
| Automatic app DB-read recovery | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Recovery median (range) after DB reattach | 9.008 s (8.384–9.395) | 8.540 s (6.872–9.236) | 8.158 s (0.024–9.220) | 0.069 s (0.024–0.079) | 0.064 s (0.025–9.233) |
| App restart required | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 |
| Existing booking and same-key replay reconcile | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |

The measured intervals vary materially and the sample is only three per version; they are descriptive, not a recovery ranking or RTO claim. This endpoint-reconnect cell does not cover booking traffic under delay, throughput, or durable DB restore. The separate F08 egress-delay GET probes below report response failures and cold-read recovery but do not measure booking-write or sustained recovery throughput. See the [processed CSV](../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-network-partition-summary.csv) and [raw F08 records](../../../experiments/cache-fault-tolerance/raw-results/f08-mysql-network-partition/).

### MySQL delay removal and cold-read recovery (F08)

Under 200 simultaneous map GETs and a 1000ms one-way MySQL egress delay, each of the 15 primary runs returned 200/200 valid maps after the qdisc was removed. Run-level p95 medians were V0 437.2ms, V1 397.3ms, V2 404.7ms, V3 1,179.7ms, and V4 1,372.0ms. Recovery-burst p95 includes the cold read after the cache flush; this is neither service RTO nor an outage-recovery target. In V3/V4, requests left waiting from the delayed stage may still have been processing after their clients hit the 60-second read timeout; the probe did not measure server-side cancellation or drain. DB seats remained AVAILABLE and write-back queue stayed empty in all runs, and the qdisc returned to `noqueue`. The result establishes recovery of this read-only fixture after removing the injected delay, not booking-write or sustained recovery throughput. See [F08 MySQL latency summary](../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv).

## Queue Redis endpoint recovery

V0–V4 RC each passed three 40-second target-window partitions. Queue Redis remained process-live (`PING` returned PONG), while join, status and booking preflight returned HTTP 503. No outage booking/seat write occurred; the pre-existing pending hold and admitted permit remained in Redis. After the endpoint was reattached, the old permit and a new entrant both became admitted, and same-key retry, final map/ledger and write-back drain reconciled in all 15 runs. This verifies only endpoint reconnect while Redis memory survives; it is not Redis data-loss recovery, failover, throughput or an RTO measure.

| Recovery gate | V0 | V1 | V2 | V3 | V4 |
|---|---:|---:|---:|---:|---:|
| Queue API and booking preflight return after reconnect | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Existing admission permit survives network isolation | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| New entrant admitted after reconnect | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Existing/new booking and map reconcile | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |

See the [Queue Redis F08 CSV](../../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv) and [raw records](../../../experiments/cache-fault-tolerance/raw-results/f08-queue-redis-network-partition/).

## Duplicate projection replay (F05)

V3/V4 RC each passed 3/3 duplicate replay runs with four jobs. Despite `created_at` being reversed against job ID ordering, all drained; the DB ended at `CONFIRMED`/`APPLIED`, physical seat/map were `RESERVED`, and one attempt/link remained. A separate controlled DELETE-trigger failure passed 3/3 per version: physical seat stayed `AVAILABLE`, two jobs remained, and ledger/payment survived while the worker transaction failed; removing the trigger let retry drain the jobs and reconcile the map. This proves retry after a deterministic SQL failure, not process crash, uncertain COMMIT acknowledgement or durable-storage recovery. The job schema stores only seat IDs, so semantic old/new status reversal was not expressible.

The readiness number is Redis `PING`/Compose service readiness, not application or whole-service recovery time. The one map probe elapsed includes queue admission. There is no agreed absolute RTO target in the repository.

## Provider approval reconciliation after app crash (F10)

V0–V4 RC each passed 3/3 with a durable PortOne-shaped test provider. `PAID` was stored independently before the first verify call; the app was SIGKILLed while its provider lookup was blocked. After restart, verify retried the provider read and reconciled one `VERIFIED` attempt, `APPLIED` payment, `CONFIRMED` reservation, `RESERVED` seat and one outbox row. Projection jobs drained to zero. App start-to-Nginx-health medians ranged from 15.738 to 16.691 seconds across versions, with all primary runs between 15.680 and 16.813 seconds. These are startup/readiness observations, not RTOs or service-recovery durations.

The first request received HTTP 502 while the app was down. The app was killed before the provider response reached application code, so this does not test a crash after `PAID` response and before local DB commit. The deterministic provider is not the real PG; provider/DB storage loss is also untested. [F10 summary](../../../experiments/cache-fault-tolerance/processed-results/f10-payment-reconciliation-summary.csv) · [Raw results](../../../experiments/cache-fault-tolerance/raw-results/f10-payment-reconciliation/).

## Cache callback and delayed job recovery (F11/F12)

F11 V1–V4 RC passed 3/3 per version after a seat Redis Lua permission failure prevented the post-commit callback from updating the cache. The public map remained stale `AVAILABLE` until its deliberately configured 20-second TTL expired; the next read rebuilt as `LOCKED`. MySQL rejected a competing booking in all 12 runs, and the final active reservation/link counts remained one. This is TTL-based cache convergence with the database intact, not a process-recovery duration or an RTO measurement.

F12 V3/V4 RC passed 3/3 per version. Four durable jobs from expiry, re-hold and confirmation plus four duplicate ID-only jobs were replayed after app restart with timestamps reversed relative to IDs. All six runs ended with the old reservation `EXPIRED`, current reservation/payment `CONFIRMED`/`APPLIED`, one active link and attempt, physical/map `RESERVED`, and zero jobs. Restart-request→empty medians were 23.540 s (V3) and 23.950 s (V4), including container recreation/startup; first observed completion→empty medians were 3.581 s and 3.762 s. These are descriptive single-seat RC timings, not RTO or throughput. The schema cannot express a stale status-bearing job, so this does not prove semantic event-version rejection; concurrent worker, SIGKILL during batch, uncertain commit, RR and DB storage loss remain untested. See [F12 summary](../../../experiments/cache-fault-tolerance/processed-results/f12-writeback-transition-order-summary.csv) and [raw runs](../../../experiments/cache-fault-tolerance/raw-results/f12-writeback-transition-order/).

## Unverified recovery paths

- V1/V2 post-commit process crash; MySQL volume loss and restore; worker replay after uncertain commit.
- V1/V2 process crash after MySQL commit but before cache invalidate/write-through callback. F11 tests a Lua permission error with the process alive, not this crash boundary.
- Queue Redis data-loss recovery, failover, or admission-state reconstruction after losing Redis memory; F01-Q and F08 only verified restart with persisted process data and endpoint reconnect.
- App SIGKILL after receiving provider `PAID` but before local DB commit, uncertain DB commit and real PG reconciliation. F10 only covered the earlier in-flight provider-lookup boundary with a deterministic test provider.
- Selective recovery and fail-closed during unknown PG outcomes.
- F12 status/version-bearing stale-job rejection, concurrent workers, process SIGKILL or uncertain commit during a batch; sustained booking traffic during MySQL delay; Queue Redis data-loss/failover; 1,000-seat/1,500-user cold-cache burst; rebuild throughput; database amplification; and server-side request drain after client timeout. The 200-GET F08 read cell observed Hikari acquisition timeouts in V0 and client response timeouts in V3/V4, but does not establish application-wide recovery.

F01 supports a narrow R2 cache rebuild from a surviving database. F03/F04 supports narrow V3/V4 DB-job replay and cache rebuild while MySQL stays up. Neither demonstrates DB restore, R1 log recovery, R3 selective recovery or R4 fail-closed recovery. Final recovery ranking remains `HOLD`.

The seat-Redis F08 cell restored its endpoint and re-read the map; it does not measure Redis readiness under packet loss or service RTO. The separate MySQL F08 cells measured app-read recovery after endpoint reconnect and after egress-delay removal, but not backlog throughput or a declared RTO target.

## Evidence

- [Per-run F01 results](../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/)
- [F07 processed summary](../../../experiments/cache-fault-tolerance/processed-results/f07-mysql-outage-summary.csv)
- [F07 raw results](../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/)
- [F02 processed summary](../../../experiments/cache-fault-tolerance/processed-results/f02-response-loss-summary.csv)
- [F02 raw results](../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/)
- [F01-Q processed summary](../../../experiments/cache-fault-tolerance/processed-results/f01q-queue-redis-summary.csv)
- [F01-Q raw results](../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/)
- [V3 RC F03/F04 raw results](../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v3/RC/)
- [V3 RR F03/F04 raw results](../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v3/RR/)
- [V4 RC F03/F04 raw results](../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v4/RC/)
- [V4 RR F03/F04 raw results](../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v4/RR/)
- [F05 duplicate replay CSV](../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-job-order-summary.csv)
- [F05 duplicate replay raw](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-job-order/)
- [F05 controlled rollback CSV](../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-rollback-summary.csv)
- [F05 controlled rollback raw](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/)
- [Recovery plan](../experiments/P4_Recovery_Plan.md)
- [Environment and Redis persistence settings](../experiment-environment.md)
