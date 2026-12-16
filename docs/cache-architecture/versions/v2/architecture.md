# V2 Write-Through · Architecture and Verification Record

## 1. Architecture Overview

V2 reads a versioned seat map from Redis with DB fill on miss. Reservation, confirmation and expiry update MySQL in the existing transaction. After a successful DB commit, a Redis Lua script conditionally updates cached seat statuses and version metadata.

## 2. Design Objective

Keep MySQL as the business authority while changing a warm cache in the same request flow after DB commit. The intended benefit is fewer cache invalidations and lower read/query volume; Redis is not part of DB atomic commit.

## 3. Architecture Diagram

```mermaid
flowchart LR
  U[User] --> N[Nginx] --> A[Spring App]
  A -->|versioned map hit/miss| R[(Seat Redis)]
  A -->|map miss + business transaction| DB[(MySQL)]
  A -. after-commit Lua status + version update .-> R
  N --> Q[Queue API / Queue Redis]
```

## 4. Read / Write Sequence Diagram

```mermaid
sequenceDiagram
  participant U as User
  participant A as App
  participant DB as MySQL
  participant R as Seat Redis
  U->>A: GET seat map
  A->>R: GET versioned map
  alt miss
    A->>R: current generation
    A->>DB: SELECT seats with version
    DB-->>A: current map
    A->>R: conditional fill
  end
  A-->>U: seat map
  U->>A: reservation/payment/expiry
  A->>DB: synchronous ledger + physical seat transaction
  DB-->>A: COMMIT
  A->>R: version-conditional Lua write-through
  A-->>U: business response
```

## 5. Source of Truth

MySQL seat row plus reservation/payment ledger are authoritative. Redis map and change-version hash are projections. External PG state remains separately authoritative for approval/cancellation.

## 6. Consistency Model

The write-through Lua script checks per-seat version and applies only a newer version. DB commit is not atomic with Redis update. The app catches Redis exception and records `write_through_failure`; business DB commit remains successful. A stale cached status can persist until retry, cache expiry, or later fill. Reservation creation still checks DB under row locks.

## 7. Transaction Boundary

Business writes commit synchronously in MySQL. `seatsChangedAfterCommit` queues a transaction synchronization; it merges changed seat IDs in the callback and invokes Redis only after commit. Native bulk seat update adjusts the `Seat.version` passed to Lua by one. Redis failure is outside the transaction and is not retried through a durable DB outbox.

## 8. Existing Performance Results

[V2 current results](../../../seat-cache/P1_Rerun_1000_1500_V2_Exec.md): median seat-map p95 7.16s RR / 7.76s RC; completed booking p95 17.78s / 14.39s. Redis hit ratio median 77.1% / 77.2%; MySQL `Innodb_rows_read` 152k / 144k. Some runs had seat-map timeout. These are normal-load results only.

## 9. Fault Model

Applicable: Redis down/restart, stale/corrupt cache, post-commit update failure, app crash between DB commit and Redis callback, version reordering, cold cache/stampede, DB/PG/network failures, and eviction. Write-back job/worker faults are N/A.

## 10. Fault Injection Scenarios

F01 seat Redis outage/restart, F01-Q Queue Redis process stop/restart, F02 committed response loss/replay, F06 cold/warm burst, F07 MySQL SIGKILL/restart, F08 Redis/MySQL partitions and both MySQL egress-delay cells, F09 keyspace loss, F10 durable test-provider reconciliation, F11 callback-failure/stale-map probe, and F13 pressure were measured 3/3 under RC where applicable. The separate single-request V2 booking-write probe also passed 3/3 at both 100ms and 1,000ms MySQL egress delay. F11's 20-second-TTL Lua ACL case is bounded and the DB rejected a competing booking; stale-fill/multi-instance races, callback-boundary process crash, real PG behavior, crash after provider response/before DB commit, concurrent booking capacity under MySQL delay, Queue Redis data loss/failover, and workload-scale F13 pressure remain unmeasured. F12 is N/A because V2 has no write-back worker. Distinguish DB commit success with cache callback not run, Lua returns superseded/cold, and Lua command error.

## 11. Experiment Environment

Use only dedicated OCI `imticket-seat-cache` and its seat Redis. The performance profile is TTL 2s, seat Redis 128MiB `allkeys-lru`, AOF off. Record actual Redis config, app image, DB isolation, volume and resource limit in the fault artifact.

## 12. Experiment Procedure

Warm one map, stage a DB seat status change, then inject Redis unavailable immediately after DB commit and before callback completion where the runtime allows. Independently test a stale-version write and a cold map. Reconcile cached versions/status with MySQL, retry safe requests, and report cache stale interval and DB fallback load.

## 13. Experiment Results

F01 seat Redis stop/restart was exercised 3/3. The API returned the target `LOCKED` map status while Redis was down and after cold-cache rebuild; `read_fallback` increased once per outage. Queue Redis stayed available, MySQL seat/reservation remained `LOCKED` / `PENDING_PAYMENT`, and each fixture was cleaned after reconciliation. The booking before the outage recorded one `write_through_updated` event. F07 also passed 3/3: outage `/pre-reserve` returned 503, an earlier hold survived, and same-key retry/replay after MySQL restart yielded one reservation/seat link. Callback loss between DB commit and Redis update or stale-version ordering remains untested.

F02 under RC passed 3/3: the relay received upstream HTTP 200 and dropped it. Each DB snapshot retained one `SUCCEEDED` idempotency row, one `PENDING_PAYMENT` reservation and one `LOCKED` seat link; two same-key replays returned the same reservation. The app was not killed and the post-commit Lua failure boundary remains untested.

F01-Q under RC passed 3/3: new queue joins returned 503 and the admitted API request returned Nginx auth-request 500 while Queue Redis was stopped. DB was unchanged. Process restart restored the permit and new entry; same-key retry/replay produced one reservation and map `LOCKED`.


F06 cold/warm burst (RC, 50-seat fixture): three runs per wave returned valid `AVAILABLE` maps for 64/64 requests (192/192 total per wave). Median p95 was 172.7ms cold / 154.1ms warm; median MySQL `Innodb_rows_read` was 50/0. Cache metrics were one miss/fill plus 63 hits cold and 64 hits warm. F09 cleared the entire seat Redis keyspace (`FLUSHDB`) in 3/3 runs: 3–5 keys before, zero immediately after, then two map keys after the DB-backed read; reservation stayed `PENDING_PAYMENT`, DB seat and returned map were both `LOCKED`. These tests retained MySQL, Queue Redis, Redis storage and the application; they do not establish storage-loss recovery or service RTO. See [F06/F09 Exec](../../experiments/P3_Fault_Injection_Exec.md#f06--v0v4-cold-cache-and-warm-cache-burst), [F06 raw](../../../../experiments/cache-fault-tolerance/raw-results/f06-cold-cache/v2/RC/), and [F09 raw](../../../../experiments/cache-fault-tolerance/raw-results/f09-seat-redis-full-loss/v2/RC/).
F13 RC pressure probe passed 3/3 for both policies. With `allkeys-lru` (4 MiB) the seat-map data key was evicted before its 2-second TTL in every run (161–163 total Redis evictions); the post-booking and post-TTL map was `LOCKED`, matching `PENDING_PAYMENT`/physical `LOCKED`, with no immediate stale map. With `noeviction`, 160–162 pressure writes were rejected and no key was evicted; a deterministic 1-byte-cap cache miss recorded `read_fallback` +1 and returned DB-backed `LOCKED`. This is a 30-seat, one-booking memory-limit probe, not host OOM. See [F13 CSV](../../../../experiments/cache-fault-tolerance/processed-results/f13-seat-redis-eviction-summary.csv), [LRU raw](../../../../experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/allkeys-lru/v2/RC/), and [noeviction raw](../../../../experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/noeviction/v2/RC/).

## 14. Resource Utilization

Redis hit ratio is higher than V1 in the current workload, while median seat-map p95 is not lower than V0 and successful booking p95 varies. MySQL rows-read median is lower than V0. See [V2 Exec](../../../seat-cache/P1_Rerun_1000_1500_V2_Exec.md) for per-run Counter deltas, Tomcat/Hikari and Redis memory.

## 15. Data Integrity Verification

Normal-load inventory snapshots had all 1,000 seats `RESERVED`, no locked remainder, zero duplicate oversell and zero duplicate seat mapping. F01 preserved one pending reservation and matching locked seat through seat Redis outage/restart in 3/3 runs. F01-Q preserved no DB writes while the Queue Redis validator was unavailable and restored admission after restart. F02 preserved one reservation and seat link after the client response was dropped; replay returned the same ID in 3/3. F07 preserved its preexisting committed hold and one retried reservation in 3/3. F10 recovered a durable lab-provider approval after app SIGKILL during the first provider lookup. Missing verification: cache stale duration after failed Lua; version monotonicity after restart; async callback loss across process crash; real PG and post-response/DB-commit crash.

## 16. Failure Timeline

F01 partial timeline: DB commit and write-through update → seat Redis stop → fallback map in 0.250–0.291s including queue admission → Redis readiness in 0.407–0.412s → cold map reload → DB/API reconciliation. F01-Q: Queue Redis stop → join 503 and reservation auth 500 → DB unchanged → Queue Redis restart → admitted permit/new join restored → retry. F02: request → DB commit/upstream HTTP 200 → relay drops response → same-key replay → DB/map reconciliation. F07: MySQL SIGKILL → outage booking 503 → SQL readiness 3.685–3.759s → same-key retry/replay and map/DB reconciliation. These are single-probe observations, not RTO targets. A process crash between DB commit and cache callback remains unmeasured.

## 17. Recovery Analysis

F01 confirmed an R2 rebuild for one map: after Redis stopped and restarted empty, the next request rebuilt the map from the current DB row. There is no durable MySQL cache-update intent, so R1 replay is not implemented. After DB commit + Redis update loss, safe repair relies on cache expiry/invalidation or explicit rebuild; exact automation must be tested.

## 18. Identified Failure Modes

- Redis update failure after commit leaves old cached status; exception is swallowed and no durable repair record is written.
- A cache map can be cold when the after-commit Lua runs; it updates version metadata but cannot directly mutate a map that is absent.
- Version hash and data key are Redis state; loss resets cache metadata, so generation/version behavior after restart must be verified.
- Redis latency occurs on both reads and after-commit work; response timing versus commit timing must be measured separately.

## 19. Strengths and Weaknesses

Strengths: DB remains authoritative; the warm map can be changed without invalidating the whole map; version comparisons guard stale updates. Weaknesses: cross-store atomicity is absent; repair is not durable; the measured cache hit ratio did not produce a consistent map latency win.

## 20. Quality Attribute Trade-offs

V2 spends Redis commands and post-commit complexity to lower DB row reads. The integrity gate depends on booking never trusting Redis status. Recovery and availability of the map after Redis failure remain unverified.

## 21. Operational Complexity

Additional Redis, Lua, version hash, generation TTL, update-failure metric/alert, and reconciliation action. No write-back worker or pending SQL queue.

## 22. Limitations

F01, F01-Q, F02, F07 and F08 have bounded fault evidence (three RC repetitions each); a single-request booking-write delay cell is also complete at 100ms and 1,000ms, while concurrent booking capacity under delay, Queue Redis data loss/failover, MySQL volume loss, callback crash, service disk I/O attribution and Redis write-failure timeline remain unmeasured. Seat-map timeout and Prometheus collector gaps remain.

## 23. Conclusion

V2 F01, F01-Q Queue Redis process recovery, F02 committed response-loss replay, F07 MySQL restart, F08 endpoint/delay cells, F09 keyspace loss, F10 test-provider reconciliation and F13 pressure passed their bounded gates. V2 returned 200/200 maps in each 200-GET/1000ms read-only run. Its separate single-request booking-write delay probe reconciled DB and cache state 6/6; the 1,000ms cell took 13.05–14.14s and did not include concurrency. Redis/DB update divergence, real PG, app crash after provider response, Queue Redis data loss/failover, concurrent booking capacity under delay, MySQL volume failure and the remaining recovery matrix still prevent a reliability claim. Its performance evidence shows lower row reads and high hit ratio but no consistent p95 improvement. Candidate status: `HOLD / Unverified`.

## 24. Reproduction Guide

Performance: `bash docs/seat-cache/lab/run-rerun-1000-1500.sh WRITE_THROUGH RR baseline 3` and RC. Booking-write delay: `bash experiments/cache-fault-tolerance/scripts/run-v2-booking-delay.sh 3 RC 100` and `bash experiments/cache-fault-tolerance/scripts/run-v2-booking-delay.sh 3 RC 1000`. F01: `bash experiments/cache-fault-tolerance/scripts/run-f01-seat-redis.sh WRITE_THROUGH 3`. F01-Q: `bash experiments/cache-fault-tolerance/scripts/run-f01q-queue-redis.sh WRITE_THROUGH 3 RC`. F02: `bash experiments/cache-fault-tolerance/scripts/run-f02-response-loss.sh WRITE_THROUGH 3 RC`. F07: `bash experiments/cache-fault-tolerance/scripts/run-f07-mysql-outage.sh WRITE_THROUGH 3 RC`. Raw: [V2 booking-write runs](../../../../experiments/cache-fault-tolerance/raw-results/v2-booking-write-delay/v2/RC/) · [booking-write Exec](booking-write-delay-exec.md) · [V2 F01](../../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v2/) · [V2 F01-Q](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v2/RC/) · [V2 F02](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v2/RC/) · [V2 F07](../../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v2/RC/).

## 25. References

- [SeatMapCache implementation](../../../../src/main/java/org/example/ticket/seat/cache/SeatMapCache.java)
- [Spring TransactionSynchronization](https://docs.spring.io/spring-framework/docs/6.2.x/javadoc-api/org/springframework/transaction/support/TransactionSynchronization.html)
- [Redis Lua scripting](https://redis.io/docs/latest/develop/programmability/eval-intro/)
- [MySQL transaction isolation](https://dev.mysql.com/doc/refman/8.4/en/innodb-transaction-isolation-levels.html)
