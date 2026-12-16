# V3 Write-Back · Architecture and Verification Record

## 1. Architecture Overview

V3 keeps reservation, payment, expiry and Outbox state in synchronous MySQL transactions. It defers the physical `seat.seat_status` projection. Each business transition adds a `seat_projection_job` row in the same DB transaction. A scheduler polls one job at a time and updates the physical seat projection from the current reservation ledger. A short-lived Redis intent can overlay the public seat map.

## 2. Design Objective

Reduce synchronous physical seat status writes and coalesce work over time while preserving a durable MySQL record of bookings and projection intent. End-to-end cost must include queue drain and worker activity; a shorter booking request that merely defers work is not an improvement by itself.

## 3. Architecture Diagram

```mermaid
flowchart LR
  U[User] --> N[Nginx] --> A[Spring App]
  A --> R[(Seat Redis: map + 2s intent)]
  A --> DB[(MySQL: reservation/payment ledger + projection job)]
  W[Projection Scheduler / Worker] --> DB
  A --> DB
  N --> Q[Queue API / Queue Redis]
  DB -. active reservation ledger drives state .-> W
  W -. physical seat projection .-> DB
```

## 4. Read / Write Sequence Diagram

```mermaid
sequenceDiagram
  participant U as User
  participant A as App
  participant R as Seat Redis
  participant DB as MySQL
  participant W as Projection Worker
  U->>A: POST pre-reserve
  A->>DB: claim + seat FOR UPDATE
  A->>DB: read active reservation ledger
  A->>R: stage short-lived LOCKED display intent
  A->>DB: save PENDING_PAYMENT reservation + seat_projection_job
  DB-->>A: COMMIT
  A-->>U: reservation response
  Note over DB: physical seat.status may still be AVAILABLE
  W->>DB: lock one job and associated seat rows
  W->>DB: read current ledger; update physical projection; delete job
  DB-->>W: COMMIT atomically
  U->>A: GET seat map
  A->>R: load map + current 2s intent
  A->>DB: overlay active reservation ledger
  A-->>U: rendered current state
```

## 5. Source of Truth

MySQL reservation/payment ledger is the business authority. MySQL `seat_projection_job` is the durable projection work list. The physical `seat.seat_status` is a projection, not sufficient alone to decide seat availability. Redis map and two-second intent are non-authoritative display state. PG remains authoritative for the outside approval fact.

## 6. Consistency Model

Reservation/ledger writes commit synchronously. The physical seat status can lag until worker projection. `SeatWriteBack.allAvailable` checks active `PENDING_PAYMENT`/`CONFIRMED` reserved-seat ledger rows under seat row locks. Display also overlays ledger status. Redis intents may temporarily disagree with DB if the DB transaction later rolls back or the intent stage races with a newer event; the intent expires after roughly 2s. Strong consistency of business allocation is intended to rely on locked rows plus ledger check, not Redis.

## 7. Transaction Boundary

`SeatWriteBack.enqueue` stages the Redis intent before saving a DB job within the caller's transaction. Job, reservation/expiry/payment and Outbox changes commit together in MySQL. Redis is outside that transaction. The 100ms scheduler calls `worker.drain(1)`. The worker pessimistically locks a job and seat rows, reads ledger state, updates `seat.seat_status`, then deletes the job inside the same transaction. Success response follows the business DB commit, not physical projection commit.

## 8. Existing Performance Results

[V3 current results](../../../seat-cache/P1_Rerun_1000_1500_V3_Exec.md): median seat-map p95 is about 15.00s under both RR and RC; completed-booking p95 is 15.67s RR / 14.70s RC. At k6 exit, 663–732 projection jobs remained; drain took 72–80s. System failures ranged 83–345. This additional tail must be counted in any cost/performance claim.

## 9. Fault Model

Applicable: Redis loss (display intent only), DB/job durable loss, app crash before/after business commit, worker crash while processing, worker commit outcome uncertainty, duplicate/reordered jobs, ledger/physical projection divergence, network partition, cold map and backpressure. Cache-aside stale fill is not this mode's primary update path.

## 10. Fault Injection Scenarios

F01 seat Redis outage/restart, F01-Q Queue Redis process stop/restart, F02 committed response-loss replay, F03/F04 app + seat Redis SIGKILL with two committed projection jobs, F07 MySQL SIGKILL/restart, F10 durable test-provider reconciliation, F11 callback-failure/stale-map probe, and other listed cells were run 3/3 under RC where applicable; F03/F04 were also run 3/3 under RR. F05 duplicate replay/controlled rollback and F12 delayed duplicate current-ledger replay each passed 3/3 under RC. F06 cold/warm burst, F08 partitions/delay, F09 keyspace loss, and F13 eviction/write rejection were measured 3/3 under RC. Payload-bearing semantic reversal, concurrent workers, uncertain commit, real PG, app crash after provider response/before DB commit, Queue Redis data loss/failover, MySQL volume loss, booking writes under delay, host OOM and 1,500-user stampede remain unmeasured.

## 11. Experiment Environment

Dedicated OCI project, seat Redis separated from Queue Redis, MySQL 8.4 image in Compose, fake payment gateway. Performance remeasurement used AOF-off seat Redis and 100ms polling. Record Redis durability and MySQL volume details from actual Compose inspection for each fault run.

## 12. Experiment Procedure

Create a disposable reservation and observe physical seat/job/ledger before projection. Stop the worker or kill the app with a nonempty job queue, restart it, measure pending age and drain, then compare every touched seat with current active ledger. Repeat DB COMMIT ambiguity and Redis intent loss independently. Do not delete pending work to create a clean ending.

## 13. Experiment Results

F01 seat Redis outage/restart was exercised 3/3. Queue Redis stayed available; outage and recovery maps returned `LOCKED` consistent with the pending reservation ledger; DB row and job queue reconciled after restart. In one repeat the pre-fault physical projection was still `AVAILABLE` with one job; while Redis was down, the DB worker changed it to `LOCKED` and deleted the job.

F03/F04 app + seat Redis SIGKILL recovery was exercised 3/3 under RC and 3/3 under RR with two committed projection jobs. Before crash, payment was `APPLIED`, reservation `CONFIRMED`, physical seats `AVAILABLE`, and pending jobs 2. After app/Redis restart, all rows remained, pending jobs drained to 0, physical seats and API map became `RESERVED`, and payment attempts remained 1. RC reconciliation took 18.588–20.807s; RR took 18.636–18.756s from fault timestamp to DB/API check. These are observed probe durations, not a service RTO/SLO. The test does not validate MySQL storage loss or external PG reconciliation. Each fixture was removed after the evidence snapshot.

F07 MySQL SIGKILL/restart under RC passed 3/3: an earlier `PENDING_PAYMENT` reservation survived, a new outage request received HTTP 503, and after restart its same-key retry/replay produced one reservation/seat link. V3 projection jobs drained to zero. The MySQL volume remained.

F02 under RC passed 3/3: the client response was dropped after the relay observed upstream HTTP 200. Each run retained a single reservation, idempotency row and locked seat; same-key replay returned the original reservation twice and write-back jobs drained to zero. This is not the app SIGKILL-at-commit boundary.

F01-Q under RC passed 3/3: while Queue Redis was stopped, new join returned 503 and an admitted booking request failed at Nginx auth_request with 500. No DB booking changed. After restart, the earlier permit was still admitted, a new user could join, and same-key retry/replay completed with map `LOCKED` and worker jobs drained.

F05 duplicate replay with reversed `created_at`/ID ordering passed 3/3 under RC; four jobs drained to zero and ledger/payment, seat/map, attempt and seat-link counts matched. Controlled SQLSTATE 45000 failure at job deletion passed 3/3: transaction rollback kept the physical seat `AVAILABLE` and two jobs pending, and removing the trigger let the worker retry to `RESERVED`. Semantic state-payload ordering, process crash and ambiguous commit acknowledgement remain untested. See [F05 Exec](../../experiments/P3_Fault_Injection_Exec.md#f05--v3v4-controlled-worker-transaction-rollback-and-retry), [rollback CSV](../../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-rollback-summary.csv), [raw V3](../../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/v3/RC/).


F06 cold/warm burst (RC, 50-seat fixture): three runs per wave returned valid `AVAILABLE` maps for 64/64 requests (192/192 total per wave). Median p95 was 215.3ms cold / 198.0ms warm; median MySQL `Innodb_rows_read` was 50/0. Cache metrics were one miss/fill plus 63 hits cold and 64 hits warm. F09 cleared the entire seat Redis keyspace (`FLUSHDB`) in 3/3 runs: 3–4 keys before, zero immediately after, then two map keys after the DB-backed read; reservation stayed `PENDING_PAYMENT`, DB seat and returned map were both `LOCKED`. Projection jobs drained to zero. These tests retained MySQL, Queue Redis, Redis storage and the application; they do not establish storage-loss recovery or service RTO. See [F06/F09 Exec](../../experiments/P3_Fault_Injection_Exec.md#f06--v0v4-cold-cache-and-warm-cache-burst), [F06 raw](../../../../experiments/cache-fault-tolerance/raw-results/f06-cold-cache/v3/RC/), and [F09 raw](../../../../experiments/cache-fault-tolerance/raw-results/f09-seat-redis-full-loss/v3/RC/).
F13 RC pressure probe passed 3/3 for both policies. With `allkeys-lru` (4 MiB) the seat-map data key was evicted before its 2-second TTL in every run (162–164 total Redis evictions); the post-booking and post-TTL map was `LOCKED`, matching `PENDING_PAYMENT`/physical `LOCKED`, and all write-back jobs drained to 0. With `noeviction`, 160–162 pressure writes were rejected and no key was evicted; a deterministic 1-byte-cap cache miss recorded `read_fallback` +1 and returned DB-backed `LOCKED`, with jobs drained. No immediate stale map occurred. This is a 30-seat memory-limit probe, not host OOM or a high-load result. See [F13 CSV](../../../../experiments/cache-fault-tolerance/processed-results/f13-seat-redis-eviction-summary.csv), [LRU raw](../../../../experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/allkeys-lru/v3/RC/), and [noeviction raw](../../../../experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/noeviction/v3/RC/).

## 14. Resource Utilization

Median MySQL `Com_update` was 4,904 RR / 4,936 RC, but `Com_select` 20,294 / 20,502 and rows-read 951k / 918k. Redis hits ~61–62%. Drain cost after each workload was 72–80s. See the V3 Exec for all six raw runs. OCI host storage remains shared and unattributed.

## 15. Data Integrity Verification

Normal load showed zero oversell and zero duplicate reservation-seat mapping; the projection queue was 0 after drain and all seats were physically RESERVED. F01 preserved the pending reservation/seat display across seat Redis outage in 3/3. F01-Q produced no DB writes during Queue Redis outage and restored admission after restart. F02 kept one reservation and seat link after response loss and replay in 3/3. F03/F04 under both RC and RR preserved the sampled committed reservation/payment and one payment attempt in 3/3, and reconciled both physical seats and API map to `RESERVED` with no pending jobs. F05 duplicate replay and controlled transaction rollback/retry each reconciled in 3/3. F07 preserved the preexisting pending hold and yielded one same-key retry result in 3/3. F10 recovered a durable test-provider approval after pre-response app SIGKILL. F11 protected against duplicate booking after callback failure in the bounded TTL probe; F12 exercised actual expiry, re-hold and confirmation before duplicate-job replay against the current ledger. Not yet verified: Queue Redis data loss, MySQL volume recovery, process crash/uncertain worker commit, status-bearing semantic order, concurrent workers, stale Redis intent across instances, real PG and post-response/DB-commit recovery, and concurrent expiry/payment races.

## 16. Failure Timeline

F01 observed: reservation/seat ledger commit → seat Redis outage → DB-ledger map fallback → worker applies a pending projection → Redis restart → map rebuild. F01-Q observed: Queue Redis stop → new join 503/admitted booking auth 500 → no DB change → restart → previous permit/new join recover → retry completes booking. F02 observed: reservation/idempotency/job commit → upstream HTTP 200 → relay drops response → same-key replay → DB/map reconciliation and job drain. F03/F04 observed under RC and RR: reservation/payment/job commits → app+seat Redis SIGKILL → seat Redis restarts empty → app restarts → durable DB jobs apply → map rebuild → DB/API reconciliation. RC took 18.588–20.807s; RR took 18.636–18.756s. F07 observed MySQL SIGKILL → 503 → restart and SQL ready (3.692–3.728s) → same-key retry/replay and DB/map reconciliation. These are probe durations, not p95 or SLO measurements. MySQL volume loss and uncertain DB commit remain unmeasured.

## 17. Recovery Analysis

R1 may replay only durable job/change records; current Redis intent is not a durable log. R2 rebuilds projection by DB ledger. R3 isolates affected performance/seat. R4 closes booking if ledger or PG outcome is unclear. Recovery must fence old workers before reloading and must not clear uncertain paid seats.

## 18. Identified Failure Modes

- Redis intent is written before the DB transaction completes and may briefly claim LOCKED after rollback.
- A committed job persists in MySQL, but a MySQL storage loss would remove both business ledger and its projection work.
- A failed worker poll is counted, but backlog age and repeated exception behavior need alerting and fault tests.
- `findLedgerStatuses` throws if more than one active assignment is observed; this fails visibly rather than picking a seat silently.
- High DB ledger reads can offset avoided seat status updates.

## 19. Strengths and Weaknesses

Strengths: business ledger remains synchronous; projection jobs are in the same DB transaction; Redis loss does not discard the DB work list; worker writes are idempotent current-state projection. Weaknesses: delayed projection, extra SQL/jobs/worker, app and DB read amplification, Redis intent cross-store mismatch, long observed drain under this workload.

## 20. Quality Attribute Trade-offs

V3 exchanges API-path write work for durable asynchronous projection work. F01 shows the seat-map path can reconstruct its cache while the worker continues from MySQL. The observed queue drain remains material and must count toward latency/throughput and availability. Crash recovery is not established by a Redis-only outage.

## 21. Operational Complexity

Requires projection scheduler health, backlog count/age, DB job retention and growth, retries, safe replay, worker concurrency, Redis intent expiry, and per-performance fail-closed recovery. MySQL becomes both business ledger and durable queue.

## 22. Limitations

F01, F03/F04 app+seat Redis crash, F05 duplicate replay/controlled rollback, F07 MySQL process crash, F10 lab-provider reconciliation, F11 bounded callback-failure/stale-map, and F12 delayed duplicate current-ledger replay were fault-injected. MySQL volume loss, worker commit ambiguity, payload-bearing stale ordering, concurrent workers, stampede, real PG and post-response/DB-commit behavior remain untested. Three normal-load repeats per isolation; the normal workload used Fake PG; AOF disabled; DB/Redis disk I/O not separated. Performance run had frequent seat-map timeout and V0–V4 share an OCI host.

## 23. Conclusion

V3 preserves work intent in MySQL and passed F01, F01-Q Queue Redis process recovery, F02 committed response loss/replay, F03/F04 app+Redis loss with committed jobs under RR/RC, F05 duplicate replay/controlled rollback, F07 MySQL SIGKILL/restart, F10 test-provider reconciliation, F11 bounded callback-failure/stale-map, and F12 delayed duplicate current-ledger replay in their specified 3/3 cells. It showed a long queue drain under the 1,000/1,500 workload. F05/F12 payload-bearing semantic state ordering, concurrent workers, Queue Redis data loss, MySQL volume loss, crash after approval response/before DB commit, and real PG behavior remain unverified. Candidate status: `HOLD / Unverified`.

## 24. Reproduction Guide

Performance: `bash docs/seat-cache/lab/run-rerun-1000-1500.sh WRITE_BACK RR baseline 3` and RC. F01: `bash experiments/cache-fault-tolerance/scripts/run-f01-seat-redis.sh WRITE_BACK 3`. F01-Q: `bash experiments/cache-fault-tolerance/scripts/run-f01q-queue-redis.sh WRITE_BACK 3 RC`. F02: `bash experiments/cache-fault-tolerance/scripts/run-f02-response-loss.sh WRITE_BACK 3 RC`. F03/F04: `bash experiments/cache-fault-tolerance/scripts/run-f03-writeback-recovery.sh WRITE_BACK 3 RR` and RC. F07: `bash experiments/cache-fault-tolerance/scripts/run-f07-mysql-outage.sh WRITE_BACK 3 RC`. Raw: [V3 F01](../../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v3/) · [V3 F01-Q](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v3/RC/) · [V3 F02](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v3/RC/) · [V3 F07](../../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v3/RC/) · [V3 RR recovery](../../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v3/RR/) · [V3 RC recovery](../../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v3/RC/).

## 25. References

- [SeatWriteBack implementation](../../../../src/main/java/org/example/ticket/seat/cache/SeatWriteBack.java)
- [SeatProjectionWorker](../../../../src/main/java/org/example/ticket/seat/cache/SeatProjectionWorker.java)
- [SeatProjectionJob](../../../../src/main/java/org/example/ticket/seat/cache/SeatProjectionJob.java)
- [Redis persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)
- [Redis eviction](https://redis.io/docs/latest/develop/reference/eviction/)
