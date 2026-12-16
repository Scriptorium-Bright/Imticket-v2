# V1 Cache-Aside · Architecture and Verification Record

## 1. Architecture Overview

V1은 전체 좌석 지도를 Redis에서 먼저 읽는다. key miss에서는 MySQL 전체 좌석을 읽어 TTL cache에 넣는다. 예매·결제·만료 쓰기는 V0처럼 MySQL transaction에서 실행하고, DB commit 뒤 좌석 지도 cache generation을 바꾸고 data key를 삭제한다.

## 2. Design Objective

반복 좌석 지도 조회의 DB 읽기와 응답 지연을 줄이되, DB를 업무 source of truth로 유지한다. Cache miss 경쟁과 commit 전후 invalidate/fill 순서를 관찰한다.

## 3. Architecture Diagram

```mermaid
flowchart LR
  U[User] --> N[Nginx]
  N --> A[Spring App]
  A -->|GET / cache hit| R[(Seat Redis)]
  A -->|miss/fallback| DB[(MySQL seat + ledger)]
  A -->|reserve/payment/expiry transaction| DB
  A -. after DB commit: generation + DEL .-> R
  N --> Q[Queue API / Queue Redis]
```

## 4. Read / Write Sequence Diagram

```mermaid
sequenceDiagram
  participant U as User
  participant A as Spring App
  participant R as Seat Redis
  participant DB as MySQL
  U->>A: GET seat map
  A->>R: GET data key
  alt hit
    R-->>A: cached seat response list
  else miss
    A->>R: GET_OR_CREATE_GENERATION
    A->>DB: SELECT all seats
    DB-->>A: current rows
    A->>R: FILL_IF_CURRENT(generation, TTL)
  end
  A-->>U: seat map
  U->>A: reserve / confirm / expire
  A->>DB: same synchronous business TX as V0
  DB-->>A: COMMIT
  A->>R: after-commit generation advance + DEL data
```

## 5. Source of Truth

MySQL seat and reservation/payment ledger remain authoritative. Redis contains a short-lived read projection. Redis outage or stale cache must not grant a booking.

## 6. Consistency Model

After successful invalidation, the next map load reflects DB state. Before invalidation or when invalidation fails, a stale value may remain until TTL (2s in the comparison). The Lua generation check rejects a cache fill from a loader whose generation changed while it was reading MySQL. Cache update is not atomic with MySQL commit.

## 7. Transaction Boundary

All reservation, payment, expiry, seat state and Outbox transaction boundaries are the same as V0. `SeatMapCache.invalidateAfterCommit` registers a Spring `TransactionSynchronization`; Redis invalidate is attempted only in `afterCommit`. Redis exception is caught and counted. Thus a DB success is not rolled back by a cache update failure, but the cache can be stale.

## 8. Existing Performance Results

[V1 current results](../../../seat-cache/P1_Rerun_1000_1500_V1_Exec.md): median seat-map p95 10.13s RR / 13.18s RC; completed booking p95 16.97s / 14.25s. Median Redis hit ratio 63.3% / 62.0%; median `Innodb_rows_read` 430k / 470k. System failures ranged 0–273 and 4–212 across three runs. No final ranking follows from this data.

## 9. Fault Model

Applicable: Redis down/restart/data loss, DB failure, app crash around commit/afterCommit, cold cache/stampede, cache-fill/invalidation ordering, network timeout, eviction. Not applicable: write-back queue or worker failure. Shared Queue Redis failures remain separate.

## 10. Fault Injection Scenarios

F01 seat Redis outage/restart, F01-Q Queue Redis process stop/restart, F02 committed response loss/replay, F06 cold/warm burst, F07 MySQL SIGKILL/restart, F08 Redis/MySQL partitions and both MySQL egress-delay cells, F09 keyspace loss, F10 durable test-provider reconciliation, F11 callback-failure/stale-map probe, and F13 pressure were measured 3/3 under RC where applicable. F11's 20-second-TTL Lua ACL case is bounded; stale-fill/multi-instance races, real PG behavior, crash after provider response/before DB commit, booking writes under MySQL delay, Queue Redis data loss/failover, and workload-scale F13 pressure remain unmeasured. F12 is N/A because V1 has no write-back worker.

## 11. Experiment Environment

The dedicated OCI Compose environment uses separate queue and seat Redis services. The normal remeasurement seat Redis profile is 128MiB `allkeys-lru`, AOF off, TTL 2s. Fault profile actual values, image digest and data volume mapping are recorded per run in [environment notes](../../experiment-environment.md).

## 12. Experiment Procedure

Compare the returned map against the MySQL snapshot during each fault window; record hit/miss/fallback, HTTP result, DB query increase, p95, and recovery time. For stale-fill race, pause loader A after DB read, commit a seat change and invalidate from B, then resume A and verify generation rejection. Do not emulate this race with timing alone.

## 13. Experiment Results

F01 seat Redis process stop/restart was exercised three times. All three requests returned the target `LOCKED` map status during Redis outage and after cache rebuild; Redis `read_fallback` increased once per repeat. Queue Redis answered PONG throughout. MySQL physical seat and pending reservation remained `LOCKED` / `PENDING_PAYMENT`; no projection job was pending. The recreated Redis contained two map/generation keys after the recovery read. F07 separately passed MySQL SIGKILL/restart 3/3: outage `/pre-reserve` returned 503, a prior pending hold survived, and a post-restart same-key retry/replay reconciled to one reservation/seat link. Each disposable fixture was deleted after reconciliation.

F02 under RC passed 3/3: the relay dropped an upstream HTTP 200, while DB retained one idempotency row, one pending reservation and one locked seat link. Two same-key retries returned the original ID, and the map returned `LOCKED`. The app was not killed.

F01-Q under RC passed 3/3: Queue Redis outage caused 503 for a new join and auth-request 500 for an admitted booking attempt; DB stayed unchanged. On process restart, both the existing permit and a new entrant worked, followed by one same-key booking and a `LOCKED` map.


F06 cold/warm burst (RC, 50-seat fixture): three runs per wave returned valid `AVAILABLE` maps for 64/64 requests (192/192 total per wave). Median p95 was 172.2ms cold / 184.4ms warm; median MySQL `Innodb_rows_read` was 50/0. Cache metrics were one miss/fill plus 63 hits cold and 64 hits warm. F09 cleared the entire seat Redis keyspace (`FLUSHDB`) in 3/3 runs: 2–3 keys before, zero immediately after, then two map keys after the DB-backed read; reservation stayed `PENDING_PAYMENT`, DB seat and returned map were both `LOCKED`. These tests retained MySQL, Queue Redis, Redis storage and the application; they do not establish storage-loss recovery or service RTO. See [F06/F09 Exec](../../experiments/P3_Fault_Injection_Exec.md#f06--v0v4-cold-cache-and-warm-cache-burst), [F06 raw](../../../../experiments/cache-fault-tolerance/raw-results/f06-cold-cache/v1/RC/), and [F09 raw](../../../../experiments/cache-fault-tolerance/raw-results/f09-seat-redis-full-loss/v1/RC/).
F13 RC pressure probe passed 3/3 for both policies. With `allkeys-lru` (4 MiB) the seat-map data key was evicted before its 2-second TTL in every run (161–162 total Redis evictions); the post-booking and post-TTL map was `LOCKED`, matching `PENDING_PAYMENT`/physical `LOCKED`, with no immediate stale map. With `noeviction`, 160 pressure writes were rejected and no key was evicted; a deterministic 1-byte-cap cache miss recorded `read_fallback` +1 and returned DB-backed `LOCKED`. This is a 30-seat, one-booking memory-limit probe, not host OOM. See [F13 CSV](../../../../experiments/cache-fault-tolerance/processed-results/f13-seat-redis-eviction-summary.csv), [LRU raw](../../../../experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/allkeys-lru/v1/RC/), and [noeviction raw](../../../../experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/noeviction/v1/RC/).

## 14. Resource Utilization

The performance run had no seat Redis eviction. MySQL row read delta median fell versus V0, while seat-map p95 increased. Memory and Redis usage details are in the linked V1 Exec. OCI host I/O is shared and not service-attributed.

## 15. Data Integrity Verification

V1 F01 reconciled the single pending hold to its DB seat status before and after recovery in 3/3 runs. F01-Q created no booking during Queue Redis outage and recovered the existing permit; F02 produced one booking across response loss and replay in 3/3; F07 reconciled the prior committed hold and recovered idempotent request in 3/3. F11 also passed 3/3 in its bounded callback-failure cell: a stale map did not allow a second reservation, and the map converged after the configured 20-second TTL. Existing V1 normal-load inventory snapshots had 0 duplicate oversold seats and no post-load locked seats. Stale-fill/multi-instance races, callback-boundary process crash and confirmed-payment consistency remain unverified.

## 16. Failure Timeline

F01 partial timeline: DB reservation/seat commit → seat Redis process stop → seat-map fallback (0.251–0.280s including queue admission) → Redis start/readiness (0.405–0.436s) → cold-map fill → MySQL/response reconciliation. F01-Q: Queue Redis stop → new join 503/admitted booking auth 500 → no DB change → Redis restart → admitted permit/new join restore → retry. F02: request → DB commit/upstream HTTP 200 → relay drops client response → same-key replay → DB/map reconciliation. F07: MySQL SIGKILL → new booking 503 → restart and SQL readiness (3.715–3.796s) → same-key retry/replay → DB/map reconciliation. F11: DB booking commit → Lua cache callback permission error → stale map and rejected competing booking → TTL expiry → DB-backed `LOCKED` map. These are probe times, not agreed RTO targets. Callback-boundary process crash and stale-fill race remain unmeasured.

## 17. Recovery Analysis

F01 confirmed R2 rebuild for one map: an empty Redis process restarted, the next request loaded from DB, and the resulting map matched the row. No write-back log replay exists. During wider recovery traffic, cold map reads can increase MySQL load; local striped miss locks are only process-local, not cluster-wide.

## 18. Identified Failure Modes

- DB commit succeeds but Redis invalidation fails: old map remains until expiry/reload.
- Cache key expires while multiple app instances miss: each process has local striped locks; cross-process stampede remains possible.
- Generation TTL expires while an old loader is still active: test whether an old generation can be recreated and fill stale data.
- Redis returns corrupt/unreadable value: code falls back to DB; DB saturation and fallback amplification are unknown.

## 19. Strengths and Weaknesses

Strengths: DB remains authoritative; Redis loss is reconstructible; no async write queue. Weaknesses: cache invalidation is best effort, misses still read the full map, and cache reduces some MySQL rows read without consistently lowering seat-map p95 in this workload.

## 20. Quality Attribute Trade-offs

This strategy adds a read cache and invalidation race without changing business write durability. Performance and fault tolerance must be scored separately; hit ratio alone is not a performance outcome.

## 21. Operational Complexity

Additional seat Redis, TTL/generation settings, hit/miss/fallback metrics and cache clear/rebuild behavior. No worker or durable change queue.

## 22. Limitations

F01, F01-Q, F02, F07 and F10 bounded probes have been run with three qualified repeats each. F10 used a durable PortOne-shaped test provider and covered app SIGKILL before the first provider response; real PG and the response-received/DB-commit boundary remain untested. Host and load generator share OCI resources; API post-run inventory GET was 403 so DB snapshots were used; no multi-app cache-fill race or MySQL volume loss has been run.

## 23. Conclusion

V1 F01, F01-Q Queue Redis process recovery, F02 response-loss replay, F07 MySQL restart, F08 endpoint/delay cells, F09 keyspace loss, F10 test-provider reconciliation, F11 bounded callback-failure guard and F13 pressure passed their specified gates. The 200-GET/1000ms read-only cell returned 200/200 maps in each run. Stale-fill/multi-instance races, Queue Redis data loss/failover, booking writes under delay, MySQL volume loss, real PG behavior and the response-received/DB-commit crash remain untested; V1 has no consistent p95 improvement. Candidate status: `HOLD / Unverified` pending the remaining fault matrix and full data-integrity evaluation.

## 24. Reproduction Guide

Performance: `bash docs/seat-cache/lab/run-rerun-1000-1500.sh CACHE_ASIDE RR baseline 3` and RC. F01: `bash experiments/cache-fault-tolerance/scripts/run-f01-seat-redis.sh CACHE_ASIDE 3`. F01-Q: `bash experiments/cache-fault-tolerance/scripts/run-f01q-queue-redis.sh CACHE_ASIDE 3 RC`. F02: `bash experiments/cache-fault-tolerance/scripts/run-f02-response-loss.sh CACHE_ASIDE 3 RC`. F07: `bash experiments/cache-fault-tolerance/scripts/run-f07-mysql-outage.sh CACHE_ASIDE 3 RC`. Raw: [V1 F01](../../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v1/) · [V1 F01-Q](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v1/RC/) · [V1 F02](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v1/RC/) · [V1 F07](../../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v1/RC/).

## 25. References

- [V1 source: SeatMapCache](../../../../src/main/java/org/example/ticket/seat/cache/SeatMapCache.java)
- [Spring transaction synchronization](https://docs.spring.io/spring-framework/docs/6.2.x/javadoc-api/org/springframework/transaction/support/TransactionSynchronization.html)
- [Redis Lua scripting](https://redis.io/docs/latest/develop/programmability/eval-intro/)
- [Redis INFO](https://redis.io/docs/latest/commands/info/)
