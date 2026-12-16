# V0 Fault Tolerance

## Experiment evidence

Seat Redis F01 is N/A because V0 has no seat Redis. F01-Q Queue Redis stop/restart under RC passed 3/3: new join returned 503, the admitted reservation route failed closed with Nginx 500, no booking/seat row changed during outage, and the prior permit worked after Redis restart. F07 MySQL SIGKILL/restart under RC passed 3/3: the existing `PENDING_PAYMENT`/`LOCKED` hold survived, an outage booking request returned HTTP 503, and post-restart same-key retry/replay produced one reservation row and one seat link. F02 client response loss after upstream HTTP 200 also passed 3/3: one booking remained and same-key replay returned the same reservation twice. F08 Queue Redis endpoint partition also passed 3/3; see below. MySQL and Queue Redis volumes were retained; this does not validate durable storage loss, confirmed payment or PG reconciliation. App SIGKILL at commit and sustained booking behavior under MySQL delay remain open; the read-only Hikari stress result is recorded below.

## Integrity and recovery status

Normal-load MySQL inventory snapshots observed zero oversold seats, but this is not process crash evidence. MySQL owns seat state and ledger; DB outage is expected to block map and reservation paths. F10's bounded test-provider approval reconciliation after app crash passed 3/3; real PG behavior and the response-received/DB-commit crash boundary remain unverified.

F02 verifies only the completed-commit/client-response-loss boundary. It does not establish app crash recovery between commit and response, nor PG approval recovery.

F01-Q verifies fail-closed handling while queue authorization storage is stopped and reuse of a surviving admitted permit after process restart. F08 additionally verifies endpoint isolation with the process alive. Queue Redis data loss and failover are not tested.


## F06 cold/warm burst

RC 50-seat fixture, 64 concurrent requests per wave, three runs per wave: 192/192 successful cold requests and 192/192 warm requests; median p95 277.3ms / 203.9ms, MySQL rows-read median 3,200/3,200. This is a small path check, not a 1,500-user stampede or resource-peak result.

## F09 seat Redis full loss

N/A: V0 has no seat-cache Redis. MySQL remains the seat map store; this does not imply database-loss recovery.

## F08 network faults

V0 has no seat Redis, so a seat-Redis network partition is N/A. MySQL network endpoint partition was tested separately: RC, 40-second target window, 3/3. The DB-backed map failed during partition in 3/3; after reconnect the app DB read recovered in a median 9.008 seconds (8.384–9.395) without app restart. Existing pending hold and same-key retry/map reconciliation passed 3/3. F08 Queue Redis endpoint partition also passed RC 3/3: a 40-second target window returned HTTP 503 for join/status/booking preflight, left the database unchanged, preserved the existing pending hold and active queue permit, and recovered admission and same-key booking after reconnect. Window median/range was 40.031 seconds (40.020–40.032). This is a Docker control window, not a wire-measured outage or RTO. Queue Redis data-loss/failover remains untested; the low-volume MySQL delay cell is summarized below. [Queue Redis CSV](../../../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv).
V0 has no seat Redis, so a seat-Redis network partition is N/A. MySQL network endpoint partition was tested separately: RC, 40-second target window, 3/3. The DB-backed map failed during partition in 3/3; after reconnect the app DB read recovered in a median 9.008 seconds (8.384–9.395) without app restart. Existing pending hold and same-key retry/map reconciliation passed 3/3. F08 Queue Redis endpoint partition also passed RC 3/3: a 40-second target window returned HTTP 503 for join/status/booking preflight, left the database unchanged, preserved the existing pending hold and active queue permit, and recovered admission and same-key booking after reconnect. Window median/range was 40.031 seconds (40.020–40.032). This is a Docker control window, not a wire-measured outage or RTO. [Queue Redis CSV](../../../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv).

## F08 MySQL egress delay and Hikari observation

RC, 50-seat fixture, 64 cold GETs, `maxPool=30`, 100ms one-way MySQL-veth egress delay, 3/3: all reads succeeded. Median p95 was 969.1ms while delayed; sampled Hikari pending median was 32 (range 9–39), with no acquisition timeout. The 200-GET/1000ms adaptive stress cell then reproduced acquisition timeouts in all 3 primary runs: 29, 36 and 41 valid responses; remaining requests returned HTTP 503. Sampled pending maxima were 192, 183 and 178, with timeout-counter deltas 172, 165 and 159. Delayed `Innodb_rows_read` was 1,450–2,050. After removing the qdisc, all 200 reads recovered in each run (p95 median 437.2ms). The DB stayed at 50 AVAILABLE seats, jobs stayed empty, and qdisc returned to `noqueue` in 3/3. Hikari samples are taken every 150ms. [200/1000 raw](../../../../experiments/cache-fault-tolerance/raw-results/f08-mysql-latency-pool/primary/v0/RC/delay-1000ms/) · [CSV](../../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv).
## F10 durable provider approval and app SIGKILL

RC, 50-seat fixture, 3/3: an isolated PortOne-shaped provider durably stored PAID; its first lookup was blocked while the app received SIGKILL (container exit 137). The first verify returned HTTP 502 in each run, and DB stayed READY / PENDING_PAYMENT / LOCKED. After app restart, retry re-read the same provider transaction and committed APPLIED / CONFIRMED / RESERVED, with one verified attempt, one confirmation outbox row and zero pending projection jobs. Seat map was RESERVED in 3/3. App start to Nginx health UP median was 16.691s (range 15.746–16.795s); this is a narrow readiness interval, not service RTO.

This verifies recovery when the app dies before its first provider response reaches application code. It does not test a crash after receiving PAID but before local DB commit, real PG behavior, provider storage loss or MySQL volume loss. [Raw V0 runs](../../../../experiments/cache-fault-tolerance/raw-results/f10-payment-reconciliation/v0/RC/) · [Processed summary](../../../../experiments/cache-fault-tolerance/processed-results/f10-payment-reconciliation-summary.csv).

## Conclusion

F07, bounded F08, and F10 test-provider reconciliation gates passed 3/3 for their tested boundaries. The separate 200-GET/1000ms F08 cell reproduced Hikari acquisition timeout and HTTP 503 responses in all three V0 runs; these failures cleared after delay removal and did not alter the disposable DB fixture. F10 recovered the provider's durable `PAID` record after pre-response app SIGKILL, but does not cover a real PG or a crash after the approval response reaches the app. Other hard gates remain `HOLD / Unverified`; V0 remains the experiment baseline.

Evidence: [F01-Q raw](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v0/RC/), [F01-Q processed summary](../../../../experiments/cache-fault-tolerance/processed-results/f01q-queue-redis-summary.csv), [F02 raw](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v0/RC/), [F02 processed summary](../../../../experiments/cache-fault-tolerance/processed-results/f02-response-loss-summary.csv), [F07 raw](../../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v0/RC/), [fault matrix](../../fault-model.md), [P3 Exec](../../experiments/P3_Fault_Injection_Exec.md).
