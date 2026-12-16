# V0 No Cache · Architecture and Verification Record

## 1. Architecture Overview

V0은 좌석 지도를 MySQL에서 읽고, 선점·확정·만료 때 `seat.seat_status`를 기존 업무 transaction 안에서 동기 변경한다. 대기열 Redis는 좌석 캐시와 별도다.

## 2. Design Objective

비교 기준선이다. Redis 좌석 조회 비용이나 갱신 비용을 추가하지 않고 기존 좌석 상태 변경과 동시성 잠금이 기준 부하에서 어떻게 동작하는지 측정한다.

## 3. Architecture Diagram

```mermaid
flowchart LR
  U[User] --> N[Nginx]
  N --> Q[Queue API / Queue Redis]
  N --> A[Spring App]
  A --> S[MySQL seat]
  A --> R[Reservation / Payment / Outbox]
  R --> MQ[RabbitMQ]
  S -. map read and status write .-> A
```

## 4. Read / Write Sequence Diagram

```mermaid
sequenceDiagram
  participant U as User
  participant N as Nginx
  participant A as Spring App
  participant DB as MySQL
  U->>N: GET /api/seats/{timeId}
  N->>A: queue permit + rate limit
  A->>DB: SELECT all seats for performance time
  DB-->>A: seat rows
  A-->>U: seat map
  U->>A: POST pre-reserve
  A->>DB: claim lock + sorted seat FOR UPDATE
  A->>DB: LOCKED + Reservation + ReservedSeat + claim
  DB-->>A: COMMIT
  A-->>U: reservation response
```

## 5. Source of Truth

MySQL seat row and reservation/payment ledger are the internal source of truth. PortOne or the Fake PG is authoritative for the external payment approval fact. The queue Redis owns only admission state.

## 6. Consistency Model

Seat `LOCKED`/`RESERVED` and reservation transitions are written in a shared MySQL transaction. Map reads observe MySQL isolation and may contend with writes; no cache staleness is introduced. Payment approval remains an external fact and must be reconciled if its result is uncertain.

## 7. Transaction Boundary

Reservation claim creation/lease is a separate `REQUIRES_NEW` idempotency transaction. Main pre-reserve locks the claim and sorted seat rows, validates AVAILABLE, writes LOCKED, reservation, reserved-seat links and claim result in one transaction. Payment completion and expiry each lock their reservation/seat rows and update reservation, physical seat state, payment/order and Outbox in a transaction. API success follows transaction return/commit.

## 8. Existing Performance Results

[Current 1,000-seat / 1,500-user V0 results](../../../seat-cache/P1_Rerun_1000_1500_Exec.md) contain 3 RR and 3 RC runs. [Integrated table](../../../seat-cache/P1_Rerun_1000_1500_Comparison.md): median seat-map p95 6.58s RR / 7.11s RC; median completed journey p95 20.77s / 15.04s. System errors and incomplete holds appeared in some repeats. This is performance evidence only.

## 9. Fault Model

Seat Redis and write-back worker scenarios are N/A. Queue Redis, MySQL, application, network, Fake PG, cold database buffer pool, and synchronous commit boundaries apply. See [fault matrix](../../fault-model.md).

## 10. Fault Injection Scenarios

F01-Q Queue Redis process stop/restart, F02 committed response loss/replay, F06 cold/warm seat-map burst, F07 RC MySQL SIGKILL/restart, F08 fixed-duration MySQL/Queue Redis partitions and MySQL egress-delay cells at 100ms/64 GET and 1000ms/200 GET, and F10 durable test-provider approval reconciliation were run 3/3 where applicable. Seat Redis F01/F09 are N/A because V0 has no seat Redis. Real PG behavior, crash after provider response but before DB commit, Queue Redis data loss/failover, booking writes under MySQL delay, DB volume loss, reservation expiry and full DB rebuild remain unmeasured. V0 seat-Redis network partition is N/A.

## 11. Experiment Environment

Dedicated OCI Compose project `imticket-seat-cache`; 1,000 seat fixture, 1,500 target users, Fake PG, queue admission 25/s. Actual container and database values must be recorded per fault run in [environment record](../../experiment-environment.md).

## 12. Experiment Procedure

Verify initial seat IDs and status, prepare a disposable fixture, warm only the prescribed paths, capture MySQL and queue baselines, inject one fault, observe user/API behavior, restore service, reconcile reservation/payment/seat/outbox state, then remove only the fixture. Repeat each applicable high-risk case at least three times.

## 13. Experiment Results

F07 V0 RC: in 3/3 runs, the existing committed hold survived MySQL SIGKILL/restart, the outage reservation request returned HTTP 503, and post-restart same-key retry/replay yielded one reservation. MySQL volume remained. This is not confirmed-payment/PG evidence or a DB-volume-loss test; no service RTO is claimed.

F02 V0 RC: in 3/3 runs, the client did not receive an upstream HTTP 200 response; the database held one `PENDING_PAYMENT` reservation and same-key replay returned its ID twice. This did not terminate the application process.

F01-Q V0 RC: new Queue join returned 503 and an admitted reservation route returned Nginx auth-request 500 while Queue Redis was stopped. There was no booking/seat DB change; after restart the old permit remained valid and a new member joined.


F06 cold/warm burst (RC, 50-seat fixture): three runs per wave returned valid `AVAILABLE` maps for 64/64 requests each (192/192 total per wave). Median p95 was 277.3ms cold / 203.9ms warm; MySQL `Innodb_rows_read` median was 3,200/3,200. Seat Redis F09 is N/A. This small probe does not represent the 1,500-user stampede or resource peaks. See [F06 Exec and raw artifacts](../../experiments/P3_Fault_Injection_Exec.md#f06--v0v4-cold-cache-and-warm-cache-burst).
## 14. Resource Utilization

Performance remeasurement median MySQL `Com_select` / `Innodb_rows_read` / `Com_update`: 17,587 / 1.960M / 5,956 RR; 17,177 / 1.846M / 5,794 RC. No seat-cache Redis resource cost exists. Host disk samples are shared with other containers and are not attributed to MySQL alone.

## 15. Data Integrity Verification

Existing load snapshots report zero duplicate oversold seats. F01-Q produced no reservation writes during queue outage and recovered the admitted permit after Redis restart. F07 preserved a sampled pending reservation/seat row through MySQL restart. F02 produced one reservation and one seat link after response loss and replay. F10 recovered one lab-provider approval after pre-response app SIGKILL. Confirmed reservation↔seat↔payment identity across real PG, expired-hold races and app crash after approval response/before commit remain unverified.

## 16. Failure Timeline

F01-Q observed Queue Redis stop → new join 503/admitted booking auth 500 → no DB write → Redis restart → old permit/new join restored → retry commits one booking. F07 observed MySQL SIGKILL → reservation API HTTP 503 → MySQL restart → SQL ready in 3.728–4.825s → same-key retry/replay → DB/map reconciliation. F02 observed client request → DB commit/upstream HTTP 200 → response discarded by relay → same-key replay → single-row DB/map reconciliation. These are probe sequences, not app RTO. See [P3 Exec](../../experiments/P3_Fault_Injection_Exec.md).

## 17. Recovery Analysis

DB is both source and materialized seat state. R2 rebuild applies to derived observability/cache only; there is no seat cache to rebuild. MySQL restore and PG reconciliation remain required after DB/PG failures. R4 fail-closed is required when PG outcome or commit is unknown.

## 18. Identified Failure Modes

- MySQL availability directly gates seat maps and reservations.
- Queue Redis is a shared admission dependency despite no seat cache.
- A process crash after commit can lose the HTTP response but not the committed MySQL row; client retry must use the same idempotency key.
- If the app exits while the first provider lookup is still in flight, the F10 lab test showed that a later verify can re-read `PAID` and apply it. Real PG behavior and a crash after receiving the approval response but before internal commit remain unverified.

## 19. Strengths and Weaknesses

Strengths: few state stores, simple read-after-write path, no cache invalidation or asynchronous projection. Weaknesses: every seat-map request reads MySQL; DB outage affects display and booking; RDB work may compete during traffic bursts.

## 20. Quality Attribute Trade-offs

Baseline has the fewest new failure modes and lowest operational complexity. Performance results show it does not automatically have the lowest end-to-end booking p95; system errors varied by run. Fault tolerance and recovery have partial evidence only: F08 confirms DB-backed map failure during MySQL partition and DB read recovery after reconnect, not broad service recovery.

## 21. Operational Complexity

Existing app, MySQL, queue Redis, RabbitMQ and Outbox. No additional seat-cache keys, worker, dirty queue, or rebuild protocol.

## 22. Limitations

Current measurements ran load generation and services on one OCI host, only three repetitions per condition, and limited fault probes. F10 used a separate durable PortOne-shaped test provider but did not test a real PG. Queue Redis data loss/failover, MySQL volume loss, response-received/DB-commit crash, booking writes under delay and app SIGKILL at commit remain untested. The 100ms and 1000ms egress-delay cells are 50-seat GET-only probes, not workload SLOs. MySQL host, DB lock wait and service-attributed disk I/O are unavailable in some runs.

## 23. Conclusion

V0 remains the required baseline. F01-Q process restart, F02 response-loss replay, F07 RC MySQL SIGKILL/restart and F10 test-provider reconciliation passed 3/3 in bounded probes. Real PG behavior, crash after approval response/before DB commit, Queue Redis data loss and DB volume boundaries remain open. Candidate status: `HOLD / Unverified`.

## 24. Reproduction Guide

Performance: on the OCI test copy run `bash docs/seat-cache/lab/run-rerun-1000-1500.sh OFF RR baseline 3` and RC. F01-Q: `bash experiments/cache-fault-tolerance/scripts/run-f01q-queue-redis.sh OFF 3 RC`. F02: `bash experiments/cache-fault-tolerance/scripts/run-f02-response-loss.sh OFF 3 RC`. F07: `bash experiments/cache-fault-tolerance/scripts/run-f07-mysql-outage.sh OFF 3 RC`. Raw: [V0 F01-Q](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v0/RC/) · [V0 F02](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v0/RC/) · [V0 F07](../../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v0/RC/).

## 25. References

- [System flow and source paths](../../../seat-cache/system.md)
- [MySQL 8.4 transaction isolation](https://dev.mysql.com/doc/refman/8.4/en/innodb-transaction-isolation-levels.html)
- [MySQL InnoDB parameters](https://dev.mysql.com/doc/refman/8.4/en/innodb-parameters.html)
- [PortOne payment API](https://developers.portone.io/api/rest-v2/payment?v=v2)
