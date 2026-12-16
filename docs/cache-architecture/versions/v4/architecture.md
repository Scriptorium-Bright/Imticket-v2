# V4 Write-Back + Coalescing · Architecture and Verification Record

## 1. Architecture Overview

V4 retains V3's synchronous MySQL booking/payment ledger, DB projection jobs and short-lived Redis display intents. The scheduler takes up to 32 jobs per transaction, collects distinct seat IDs, locks those rows, reads current ledger states, updates the physical projection grouped by status and deletes processed job rows in the same transaction.

## 2. Design Objective

Reduce repeated seat projection writes when several queued jobs touch the same seat. Reservation, payment, expiry, audit and Outbox records are not coalesced. The actual gain must be measured after batch errors, projection drain, DB work and resource cost are included.

## 3. Architecture Diagram

```mermaid
flowchart LR
  U[User] --> N[Nginx] --> A[Spring App]
  A --> R[(Seat Redis: map + 2s intent)]
  A --> DB[(MySQL: ledger + job rows)]
  W[100ms Scheduler / batch worker <=32] --> DB
  W -->|distinct sorted seat IDs| S[Current ledger state]
  S -->|group by RESERVED / LOCKED / AVAILABLE| P[Physical seat projection]
  P --> DB
  N --> Q[Queue API / Queue Redis]
```

## 4. Read / Write Sequence Diagram

```mermaid
sequenceDiagram
  participant A as App
  participant R as Seat Redis
  participant DB as MySQL
  participant W as Batch Worker
  A->>R: stage presentation intent
  A->>DB: synchronous reservation/payment/expiry ledger + projection job
  DB-->>A: COMMIT / API success may return
  W->>DB: lock first <=32 job rows
  W->>DB: extract seat IDs, distinct + sort
  W->>DB: lock seat rows and query latest active ledger
  W->>DB: grouped projection UPDATE + delete job rows
  DB-->>W: COMMIT
  Note over W: counters and lag are recorded after commit
```

## 5. Source of Truth

The internal authority is the MySQL reservation/payment ledger; durable projection work is `seat_projection_job`. Physical seat state is a projection, and Redis map/intent is display state. A job contains seat IDs and creation timestamp rather than a status payload; worker derives the current state from the current ledger. PG remains the authority on external approval.

## 6. Consistency Model

Coalescing is safe only for the physical seat projection because it is recomputed from the current ledger. It must not coalesce the business history. Seat row locking and ledger checks protect booking; worker status updates must not grant hold authority. Redis intent remains non-transactional, volatile and short-lived. Job delete and projection write commit atomically in MySQL; worker is at-least-once at the poll boundary, with idempotent current-state update expected.

## 7. Transaction Boundary

The business transaction stages Redis display intent before `jobs.save`, then commits the job with reservation/payment/expiry and Outbox data. The scheduler uses `batchSize=32` for COALESCING and calls `worker.drain(32)`. Within one worker transaction, jobs and seats are pessimistically locked, ledger is queried, one or more status-group UPDATEs run, and the selected jobs are deleted. `afterCommit` increments metrics. The API response is not delayed until the worker batch finishes.

## 8. Existing Performance Results

[V4 current results](../../../seat-cache/P1_Rerun_1000_1500_V4_Exec.md): seat-map p95 about 15s in all RR/RC repeats; booking p95 medians 16.01s RR / 16.45s RC. Queue pending at load exit was 0 and observation drain was 0.087–0.098s. RR had payment verification 5xx with 41/34/18 unconfirmed LOCKED seats, and worker batch failure Counter increases of 16/39/50. RC had no remaining locks and no worker failure Counter increase. A separate three-run RR diagnostic reproduced scheduled worker deadlocks and captured the lock cycle; see the [P3 Exec](../../experiments/P3_Fault_Injection_Exec.md). Root cause of this contention is identified, but fault recovery and data integrity are not yet verified.

## 9. Fault Model

Applicable: all V3 cases plus partial batch rollback, overlapping worker batches, batch commit acknowledgement ambiguity, duplicate jobs/seat IDs, job order inversion and batch-specific lock contention. Redis remains auxiliary. Database outage can halt both ledger writes and projection processing.

## 10. Fault Injection Scenarios

F01 seat Redis outage/restart, F01-Q Queue Redis process stop/restart, F02 committed response-loss replay, and F07 MySQL SIGKILL/restart were each measured 3/3 under RC. F03/F04 app+seat Redis SIGKILL after two committed jobs was measured 3/3 under both RC and RR. F05 duplicate replay/controlled rollback and F12 delayed duplicate current-ledger replay passed 3/3 under RC; F11 callback-failure/stale-map passed 3/3 in the shared V1–V4 matrix. Payload-bearing semantic state reversal, concurrent workers, app SIGKILL and uncertain commit remain unmeasured. F06 cold/warm burst, F08 seat Redis/MySQL/Queue Redis endpoint partitions and MySQL egress-delay cells (100ms/64 GET; 1000ms/200 GET), F09 explicit seat Redis keyspace loss, and F13 eviction/write rejection were measured 3/3 under RC; Queue Redis data loss/failover, booking writes under MySQL delay, DB volume failure, PG reconciliation, host OOM, and 1,500-user stampede remain unmeasured. A separate normal-load RR diagnostic recorded deadlocks in all three repeats.

## 11. Experiment Environment

OCI dedicated Compose project. Current performance settings: 1,000 seats, 1,500 users, RR/RC, fake PG, 100ms worker poll, max batch 32, 128MiB seat Redis `allkeys-lru` with AOF disabled. The fault run must save image digest, dirty source hash, per-session isolation and MySQL lock wait config.

## 12. Experiment Procedure

Use a disposable fixture with repeated hold/release/confirm transitions on controlled seat IDs. Vary how many jobs in a batch touch the same seat and how many distinct seats they touch. Inject worker crash before SQL commit and after successful DB commit but before after-commit metric observation. Verify DB transaction rollback/commit and reprocess only pending jobs. Run RR and RC separately and retain worker app logs.

## 13. Experiment Results

F01 seat Redis stop/restart passed 3/3: outage and recovery maps showed `LOCKED`, MySQL kept the `PENDING_PAYMENT` reservation, Queue Redis remained available, and the projection queue was empty at final reconciliation. `read_fallback` and post-restart `filled` counters increased. F01-Q Queue Redis stop/restart passed 3/3: a new join returned 503, an admitted reservation route returned Nginx auth-request 500, no booking rows changed during outage, and the old permit plus new joins worked after Redis restart. Queue AOF/data volume remained intact. F03/F04 app+seat Redis SIGKILL after two committed jobs passed 3/3 under RC and 3/3 under RR: confirmed reservation/payment survived, jobs drained to zero, and DB seat/API map became `RESERVED`. Existing normal performance results include RR batch failure deltas 16/39/50. The additional RR diagnostic had isolated failure counter increments 9/7/32 with SQL 1213 and `CannotAcquireLockException` in `SeatProjectionWorker.drain` on all three repeats. This is retry recovery under load, not crash-recovery evidence.

F02 under RC passed 3/3: a relay observed upstream HTTP 200 and discarded the client response. Same-key replay returned the one original `PENDING_PAYMENT` reservation twice, physical/map seat stayed `LOCKED`, and jobs drained to zero. The app process stayed up during this response-loss test.


F06 cold/warm burst (RC, 50-seat fixture): three runs per wave returned valid `AVAILABLE` maps for 64/64 requests (192/192 total per wave). Median p95 was 233.6ms cold / 212.9ms warm; median MySQL `Innodb_rows_read` was 50/0. Cache metrics were one miss/fill plus 63 hits cold and 64 hits warm. F09 cleared the entire seat Redis keyspace (`FLUSHDB`) in 3/3 runs: 3–4 keys before, zero immediately after, then two map keys after the DB-backed read; reservation stayed `PENDING_PAYMENT`, DB seat and returned map were both `LOCKED`. Projection jobs drained to zero. These tests retained MySQL, Queue Redis, Redis storage and the application; they do not establish storage-loss recovery or service RTO. See [F06/F09 Exec](../../experiments/P3_Fault_Injection_Exec.md#f06--v0v4-cold-cache-and-warm-cache-burst), [F06 raw](../../../../experiments/cache-fault-tolerance/raw-results/f06-cold-cache/v4/RC/), and [F09 raw](../../../../experiments/cache-fault-tolerance/raw-results/f09-seat-redis-full-loss/v4/RC/).

F05 duplicate-job replay passed 3/3 under RC: four jobs (two original and two exact duplicates) drained despite reversed `created_at`/ID ordering; payment/reservation remained `APPLIED`/`CONFIRMED`, seat/map were `RESERVED`, and attempts/seat links remained one each. A separate controlled SQL-failure rollback/retry also passed 3/3: the seat remained `AVAILABLE` and jobs remained 2 during the failed transaction; after trigger removal the worker drained jobs and the map became `RESERVED`. The schema stores seat IDs without status/version, so semantic event ordering remains untested. See [F05 Exec](../../experiments/P3_Fault_Injection_Exec.md#f05--v3v4-controlled-worker-transaction-rollback-and-retry), [rollback CSV](../../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-rollback-summary.csv), and [raw runs](../../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/v4/RC/).
F13 RC pressure probe passed 3/3 for both policies. With `allkeys-lru` (4 MiB) the seat-map data key was evicted before its 2-second TTL in every run (162–164 total Redis evictions); the post-booking and post-TTL map was `LOCKED`, matching `PENDING_PAYMENT`/physical `LOCKED`, and all coalesced jobs drained to 0. With `noeviction`, 160–162 pressure writes were rejected and no key was evicted; a deterministic 1-byte-cap cache miss recorded `read_fallback` +1 and returned DB-backed `LOCKED`, with jobs drained. No immediate stale map occurred. This is a 30-seat memory-limit probe, not host OOM or a high-load result. See [F13 CSV](../../../../experiments/cache-fault-tolerance/processed-results/f13-seat-redis-eviction-summary.csv), [LRU raw](../../../../experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/allkeys-lru/v4/RC/), and [noeviction raw](../../../../experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/noeviction/v4/RC/).

## 14. Resource Utilization

Coalescing metrics from per-run cumulative deltas are in V4 Exec. RR grouped 79/246/322 repeated seat candidates and RC 48/158/162; RR worker failures 16/39/50, RC 0. Median MySQL `Com_select`/rows-read/updates: 19,467/915k/4,732 RR and 19,601/998k/4,826 RC. MySQL and Redis device I/O cannot be isolated on this host.

## 15. Data Integrity Verification

Normal load: duplicate oversold seats 0, duplicate confirmed seat mappings 0. All seat capacity was either confirmed or held in the RR snapshots; 41/34/18 seats were still `LOCKED` after RR runs and corresponded to incomplete payment journeys. RC had all 1,000 seats `RESERVED`. F01 preserved the pending reservation through Redis loss and rebuilt the public map in 3/3. F02 kept one pending reservation and seat link after response loss and replay in 3/3. F03/F04 RC and RR recovery each preserved confirmed reservation/payment and one attempt in 3/3, drained two committed jobs to zero, and reconciled DB and API map to `RESERVED`. F05 duplicate replay/rollback and F12 delayed duplicate current-ledger replay passed 3/3 in bounded RC fixtures; payload-bearing state reversal, concurrent stale workers and crash/uncertain-commit boundaries remain unverified.

## 16. Failure Timeline

The additional diagnostic establishes this partial normal-load timeline: reservation holds seat row → worker has a job-table lock and waits for that seat → reservation inserts its projection job and waits on the job index → InnoDB aborts the worker → scheduled poll records failure → later poll succeeds and the queue drains. F01 separately observed seat Redis stop → ledger-based map response → Redis restart → map fill and DB reconciliation. F01-Q observed Queue Redis stop → new join 503/admitted booking auth 500 → no DB change → Redis restart → old permit/new join restore → retry completes a booking. F02 observed request → DB commit/upstream HTTP 200 → relay drops response → idempotent replay → one booking and drained job. F03/F04 observed app+seat Redis SIGKILL after committed work → Redis restart empty → app restart → DB jobs drain → map rebuild and reconciliation under both RC and RR. F07 restarted MySQL while retaining its volume.

## 17. Recovery Analysis

F01 confirmed a Redis-only R2 map rebuild from DB in 3/3. F03/F04 confirmed V3/V4 DB-job replay and map rebuild after app+seat Redis SIGKILL in RR and RC; MySQL remained up. MySQL process/volume loss remains untested. R1 can replay only rows still present in DB; the current job is deleted in the same transaction as projection. There is no separate change log to restore a job row deleted after commit. A commit-response uncertainty should be reconciled by rereading both seat projection and job table. R3/R4 must fence stale workers and preserve uncertain PG outcomes.

## 18. Identified Failure Modes

- Under RR reservation traffic, batch transaction lock-order contention produced MySQL deadlocks. Representative lock graph: reservation holds seat id 514323 and waits for the projection-job insert; worker holds job-table locks and waits for that seat. InnoDB rolled back the worker transaction. Three diagnostic runs recorded worker failure counters 9/7/32 and SQL 1213 evidence.
- Deduplication count depends on worker timing: faster batch processing can reduce duplicate IDs in one batch, while earlier work may project more intermediate states.
- Redis intent write before DB commit can temporarily mislabel a rolled-back seat.
- Worker has no durable per-job attempt count/error record. Current `batch_failures` is an aggregate counter, insufficient to reconcile a specific job.
- `findAllByOrderByIdAsc(Pageable)` has a pessimistic lock but does not express SKIP LOCKED; multi-worker contention/parallelism must be tested before scaling replicas.

## 19. Strengths and Weaknesses

Strengths: DB ledger remains synchronous, job durability is in the business transaction, repeated seat IDs can be grouped, and final physical state derives from current ledger. Weaknesses: additional state/worker/monitoring, delayed projection, transactional lock contention, RR failures not explained, and this 1k/1.5k profile did not show a seat-map latency advantage.

## 20. Quality Attribute Trade-offs

V4 can drain jobs quickly and lower DB updates in some samples, but it does not reduce all SQL/data-write cost. Normal load already showed RR batch errors. Any performance advantage is outweighed if worker failures, lock contention, or operation burden undermine predictable recovery.

## 21. Operational Complexity

Must monitor job count/age, batch processing time/failures, candidates/coalesced/updated, Hikari and DB locks, worker concurrency, source ledger consistency, Redis intent freshness, and reconcile after commit ambiguity. Batch-size and isolation configuration become operational controls.

## 22. Limitations

Worker exceptions are missing from original performance raw artifacts; a separate RR diagnostic captured them. API post-run inventory GET was 403 and DB snapshots were used. Fault probes were three runs per isolation only; Fake PG; no durable Redis profile comparison, booking writes under MySQL delay, DB volume failure, Queue Redis data-loss/failover or payload-bearing semantic ordering test. F05/F12 cover duplicate ID-only replay and controlled rollback, not stale status/version payloads or concurrent workers. MySQL and Queue Redis endpoint partitions and 100ms/64 plus 1000ms/200 read-only MySQL delay cells were separately measured in F08 under RC; the latter exposed client read timeouts in V4.

## 23. Conclusion

V4 F01, F01-Q Queue Redis process recovery, F02 response-loss replay and F07 MySQL process restart passed 3/3 under RC; F03/F04 app+Redis loss with committed jobs passed 3/3 under both RC and RR. F05 duplicate job replay and controlled SQL-failure rollback/retry passed 3/3 under RC with final ledger/map and attempt/link counts reconciled. RC F03/F04 reconciled in 18.683–20.642s; RR in 18.618–20.429s from fault timestamp to probe completion. Repeated RR deadlocks under normal 1,000-seat/1,500-user contention remain separate evidence; this low-contention recovery does not negate them. Queue Redis data loss/failover, app SIGKILL at commit, semantic worker order, incomplete payment holds and the remaining unrun recovery matrix still prevent a reliability claim. Candidate status: `HOLD / Unverified`.

## 24. Reproduction Guide

Performance: `bash docs/seat-cache/lab/run-rerun-1000-1500.sh COALESCING RR baseline 3` and RC. F01: `bash experiments/cache-fault-tolerance/scripts/run-f01-seat-redis.sh COALESCING 3`. F01-Q: `bash experiments/cache-fault-tolerance/scripts/run-f01q-queue-redis.sh COALESCING 3 RC`. F02: `bash experiments/cache-fault-tolerance/scripts/run-f02-response-loss.sh COALESCING 3 RC`. F07: `bash experiments/cache-fault-tolerance/scripts/run-f07-mysql-outage.sh COALESCING 3 RC`. Diagnostic rerun: `bash experiments/cache-fault-tolerance/scripts/run-v4-rr-diagnostic.sh`; it stores per-repeat app logs. F03/F04 recovery: `bash experiments/cache-fault-tolerance/scripts/run-f03-writeback-recovery.sh COALESCING 3 RC` and RR. [V4 F01 raw](../../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v4/), [V4 F01-Q raw](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v4/RC/), [F02 raw](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v4/RC/), [RC recovery raw](../../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v4/RC/).

## 25. References

- [SeatProjectionScheduler](../../../../src/main/java/org/example/ticket/seat/cache/SeatProjectionScheduler.java)
- [SeatProjectionWorker](../../../../src/main/java/org/example/ticket/seat/cache/SeatProjectionWorker.java)
- [SeatProjectionJobRepository](../../../../src/main/java/org/example/ticket/seat/cache/SeatProjectionJobRepository.java)
- [Redis persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)
- [MySQL 8.4 InnoDB transaction isolation](https://dev.mysql.com/doc/refman/8.4/en/innodb-transaction-isolation-levels.html)
