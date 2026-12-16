# Data Consistency Comparison · measured fault scope

## Invariants exercised

F01 created one `PENDING_PAYMENT` reservation and checked its linked seat during seat Redis process loss and restart. In each of the 12 V1–V4 repetitions, the seat map returned `LOCKED` during outage and after Redis restart. Queue Redis remained available and the DB reservation survived. V3 had one observed interval where the physical seat row remained `AVAILABLE` while its durable projection job was pending; the public map still showed `LOCKED` through the active reservation ledger, and the worker later projected `LOCKED`.

| Version | Booking authority during Redis loss | Map↔DB match in F01 | Final projection queue | Payment/confirmed-sale invariant |
|---|---|---|---:|---|
| V0 | MySQL | N/A to seat Redis | N/A | Not exercised in F01 |
| V1 | MySQL seat + reservation row locks | 3/3 | N/A | Not exercised in F01 |
| V2 | MySQL seat + reservation row locks | 3/3 | N/A | Not exercised in F01 |
| V3 | MySQL active reservation ledger; physical status can lag | 3/3 | 0 in all repeats | Not exercised in F01 |
| V4 | MySQL active reservation ledger; coalesced physical projection | 3/3 | 0 in all repeats | Not exercised in F01 |

The F03/F04 V3/V4 RR and RC probes additionally started from a `CONFIRMED` reservation and `APPLIED` payment with two durable projection jobs. After app+seat Redis SIGKILL, reservation/payment and one payment attempt remained, jobs drained, and physical seat/API map both became `RESERVED` in 3/3 for each mode. This checks one committed business-data recovery boundary. F10 later added a durable test-provider approval lookup across app SIGKILL. F11 now covers one callback-failure path across V1–V4: a stale `AVAILABLE` map did not permit a second reservation, and the map converged after its 20-second TTL. F12 covers V3/V4 delayed duplicate seat-ID-only job replay after expiry, re-hold and confirmation; all six runs converged to the current `RESERVED` ledger/projection. Broader duplicate-purchase races, DB-volume loss, multi-instance stale-fill races, payload-bearing stale worker rejection, concurrent workers, real PG reconciliation and uncertain approval-response/DB-commit recovery remain unverified. Thus the hard gates remain `HOLD / Unverified` for every candidate; F11/F12 are bounded evidence only.

## Interpretation

The Redis process was a reconstructible display dependency in the tested paths. It did not become the booking authority. V1/V2 read physical status from MySQL when Redis was unavailable. V3/V4 overlaid the current MySQL reservation ledger; a temporary physical projection lag did not change the returned display state. F01 was a single-booking RC probe; F03/F04 used RR and RC. These conclusions apply to these bounded probes and the dedicated OCI stack.

F07 added a database-process crash boundary across V0–V4 in RC. In 3/3 per version the existing committed hold remained `PENDING_PAYMENT` with its seat `LOCKED`; outage requests received 503; after restart a same-key retry/replay yielded one idempotency record and one seat link. V3/V4 projection work drained to zero. This is not evidence for confirmed payment durability or external PG reconciliation.

F02 exercised the successful-commit/client-response-loss boundary in V0–V4 RC, 3/3 each. A relay observed upstream HTTP 200 and discarded the client response. Every DB snapshot had one `SUCCEEDED` idempotency row, one `PENDING_PAYMENT` reservation and one `LOCKED` seat link; two subsequent same-key requests returned the original reservation ID. The public map was `LOCKED`, and V3/V4 job queues drained. This does not cover app SIGKILL between commit and response, confirmed payment or external PG reconciliation.

## F10 provider approval and app crash reconciliation

An isolated PortOne-shaped provider persisted a `PAID` transaction before verify began. V0–V4 RC each passed 3/3 after the app was SIGKILLed while its first provider lookup was deliberately blocked. The provider record remained `PAID`; the DB stayed `READY` / `PENDING_PAYMENT` / `LOCKED` until app restart and retry. Recovery re-read the provider record and produced exactly one `VERIFIED` attempt, `APPLIED` payment, `CONFIRMED` reservation, `RESERVED` seat, one confirmation outbox row, and an empty projection queue. The map returned `RESERVED` in all 15 primary runs.

This is evidence for a traceable payment state across a crash before the provider response reaches application code. It is not real PG reconciliation evidence, and does not cover a process crash after receiving `PAID` but before the local DB transaction commits. Provider storage loss and MySQL storage loss were not injected. See [F10 raw runs](../../../experiments/cache-fault-tolerance/raw-results/f10-payment-reconciliation/) and [processed rows](../../../experiments/cache-fault-tolerance/processed-results/f10-payment-reconciliation-summary.csv).

F01-Q stopped Queue Redis in V0–V4, three times each under RC. Direct Queue join returned 503 and the admitted reservation API returned Nginx auth-request 500; all DB snapshots showed no idempotency claim, reservation, or seat link and the seat remained `AVAILABLE`. After Redis process restart with AOF/volume intact, the previous admitted permit remained valid and a new user could join. Same-key reservation retry/replay then produced one `PENDING_PAYMENT` reservation and `LOCKED` seat/map. This verifies fail-closed queue gating and process recovery, not queue Redis data loss.

F01 does not measure stale cache duration under Redis response delay, DB/cache race ordering, multiple simultaneous writers, or commit-response ambiguity. F03/F04 does not test loss of MySQL durable storage. F10 covers only the provider-response-before-app crash boundary described above. The remaining cells are in [P3 Exec](../experiments/P3_Fault_Injection_Exec.md).

## F11 post-commit cache callback failure

V1–V4 RC each passed three primary runs. After warming an `AVAILABLE` seat map, the probe denied `EVAL`/`EVALSHA` on the dedicated seat Redis, committed a hold, and observed the stale map. A second account's booking attempt returned HTTP 409 `SEAT_UNAVAILABLE`; there was still one active reservation and one seat link. After the configured 20-second cache TTL expired, the next map read returned `LOCKED`. All 12 runs passed 11/11 assertions and ended with zero pending projection jobs.

This demonstrates that the MySQL booking ledger blocked the competing reservation despite a stale display map in this bounded path. It does not establish stale duration under the normal 2-second profile, Redis outage/process crash, lost acknowledgement, concurrent cache fills, or multi-instance behavior. Two V1 pilots are separate from the primary matrix; the first failed exact ACL-text restoration, while the second passed.

## F12 delayed duplicate transition-job replay

V3/V4 RC each passed three runs. The probe used the actual expiry scheduler to release a held seat, re-held the same seat, and completed a FAKE-gateway payment. It staged four durable jobs across `LOCKED → AVAILABLE → LOCKED → RESERVED`, added four duplicate seat-ID-only jobs, and reversed `created_at` relative to ascending job IDs. After worker restart, every run converged to an expired old reservation, one confirmed active reservation, one applied payment, one attempt, one seat link, physical/API `RESERVED`, and zero pending jobs (5/5 gates per run).

App-restart-request to queue-empty medians were 23.540 s for V3 (23.110–23.789) and 23.950 s for V4 (23.832–24.023); these include container recreation and startup. First observed completion to empty queue was 3.581 s (3.546–3.587) and 3.762 s (3.621–3.814), respectively. These are one-seat RC recovery probes, not RTO or throughput results. Since jobs carry only seat IDs, the test proves replay against the current ledger, not rejection of an old status-bearing payload. Concurrent workers, batch SIGKILL, uncertain commit, RR and durable DB loss remain open.

## F06 cold map and F09 cache-key loss

F06 cold/warm burst는 V0–V4 RC에서 각각 세 번 실행했다. 모든 반환 map은 50석 모두 `AVAILABLE`로 MySQL snapshot과 일치했고, cold/warm wave 모두 버전별 192/192 요청이 성공했다. V1–V4는 cold에 한 번 DB를 읽고 cache fill 후 동시 요청이 hit로 수렴했으며 warm wave에서는 map 요청마다 DB rows-read delta가 0이었다. 이 결과는 작은 단일 공연 fixture에서의 정상상태 일치만 확인한다. 경합 상태 변경, 1,500 사용자, stale 기간 또는 실제 stampede의 DB peak는 검증하지 않았다.

F09에서 V1–V4의 seat Redis keyspace를 전부 비웠을 때 MySQL의 `PENDING_PAYMENT` ledger와 `LOCKED` physical seat는 유지됐다. 재조회 map도 `LOCKED`였고 keyspace가 다시 생성됐다. V3/V4 pending job은 최종 0이었다. 이는 DB가 살아 있는 동안의 cache 재구축이며 Redis volume 유실 이후의 내구성 검증이 아니다. F10은 durable test-provider PAID와 DB payment state를 15/15 재대사했으나, real PG contract와 response-received/DB-commit 경계는 모든 버전에서 `Unverified`다.

F08에서 seat Redis endpoint를 네트워크에서 분리한 동안 네 버전 모두 map fallback이 `LOCKED`를 반환했고, Redis process 자체와 별도 Queue Redis는 응답했다. 원래 alias로 재연결한 뒤에도 map/DB 상태가 `LOCKED`였다. 이는 한 개의 pending reservation에 대한 RC 검증이며, 네트워크 지연 중 다중 동시 writer의 stale 상태나 지속적인 Redis timeout 폭주는 검증하지 않았다.

별도 F08 MySQL network-partition cell에서는 V0–V4 각각 RC 3회, 40초 고정 분리를 적용했다. MySQL process는 살아 있었고, V0의 DB-backed map은 분리 중 0/3 성공했지만 V1–V4 warm map은 3/3 반환됐다. 새 예약 요청은 endpoint까지 도달한 뒤 15/15 실패했다. MySQL 재연결 뒤 DB-backed app read는 15/15 자동 복귀했고, 기존 pending booking 보존, 동일 키 두 번 재시도 후 단일 idempotency row/seat link, 최종 map 대사도 15/15였다. `LOCKED`는 결제 대기 예약 hold를 뜻하며 confirmed sale나 PG 상태는 이 실험에서 생성하지 않았다. F08 egress-delay에서 100ms/64 GET은 15/15 valid map이었고, 후속 1000ms/200 GET은 V0에서 Hikari timeout/503, V3/V4에서 client read timeout, V1/V2에서 200/200 valid map을 관측했다. 지연 제거 후 recovery는 15/15 200/200이며, DB 좌석 50/50 AVAILABLE·job 0·qdisc 복구 gate도 15/15였다. 요청은 read-only여서 예약 원장이나 좌석 상태 변경을 유발하지 않았다. 이 결과는 availability 차이를 보일 뿐, 결제/예약 consistency under write delay는 검증하지 않는다. 상세: [F08 MySQL partition summary](../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-network-partition-summary.csv), [delay summary](../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv).

F08 Queue Redis network-partition cell도 V0–V4 RC 각 3회, 40초 target으로 수행했다. Redis process는 `PING` 응답을 유지한 채 network endpoint만 분리했고, queue join/status 및 예약 preflight가 15/15 HTTP 503으로 닫혔다. 분리 중 outage key의 idempotency row, reservation, seat link는 0/15이며 기존 `PENDING_PAYMENT` hold와 active permit은 모두 유지됐다. Reconnect 후 기존 permit과 신규 entrant가 admitted되고, same-key retry/replay, 최종 map/DB, projection drain은 15/15 일치했다. 이 결과는 queue Redis 복구 가능성과 fail-closed 입장 통제의 제한된 증거다. Redis process/data loss, failover, multi-node partition 또는 지속 가용성은 검증하지 않았다. [Queue Redis F08 summary](../../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv).

F05 duplicate replay는 V3/V4에서 같은 좌석의 2개 projection job에 중복 2개를 더해 RC 각 3회 재생했다. `created_at`과 ID 순서를 역전해도 worker가 전부 drain했고 최종 ledger/payment, seat/map 및 attempt/link 수가 일치했다. 별도 controlled rollback 각 3회에서는 job DELETE 직전 SQLSTATE 45000이 발생해 transaction rollback이 확인됐다. 실패 중 physical seat는 `AVAILABLE`, jobs 2, 원장 `CONFIRMED`/`APPLIED`였고, trigger 제거 후 job retry와 map 재조정이 끝났다. 이 결과는 강제 SQL 오류 경계의 원자성을 확인한다. job schema에는 상태 payload와 generation이 없으므로 서로 다른 구/신 상태 이벤트의 역전은 검증하지 못했다.

## F13 Redis pressure

V1–V4 RC에서 `allkeys-lru`와 `noeviction`을 각 3회씩 적용했다. LRU는 cache map data key를 TTL 전에 축출했고, 다음 booking/map read가 DB ledger 상태 `LOCKED`를 반환했다. `noeviction`은 Redis write를 거부하고 0 key eviction을 보였으며, 1-byte cap으로 map/generation write path를 거부시킨 후에도 `read_fallback`으로 DB 상태를 반환했다. 모든 run에서 reservation `PENDING_PAYMENT`, physical seat `LOCKED`, API map `LOCKED`; V3/V4 jobs 0, stale map 0/24였다. 이 시험은 캐시 데이터 정합성의 좁은 장애 셀이다. 결제 승인↔PG 대사, host OOM, 여러 writer 간 갱신 순서, 지속적 압력은 검증하지 않았다. 상세 raw/CSV는 [F13 results](../../../experiments/cache-fault-tolerance/processed-results/f13-seat-redis-eviction-summary.csv)다.

## Evidence

- [Fault tolerance results](fault-tolerance-comparison.md)
- [V0–V4 performance/inventory results](performance-comparison.md)
- [Run JSON and DB snapshots](../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/)
- [F05 duplicate replay CSV](../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-job-order-summary.csv) · [replay runs](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-job-order/) · [controlled rollback CSV](../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-rollback-summary.csv) · [rollback runs](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/)
- [F11 callback-failure CSV](../../../experiments/cache-fault-tolerance/processed-results/f11-cache-invalidation-failure-summary.csv) · [F11 raw runs](../../../experiments/cache-fault-tolerance/raw-results/f11-cache-invalidation-failure/) · [F12 delayed transition replay CSV](../../../experiments/cache-fault-tolerance/processed-results/f12-writeback-transition-order-summary.csv) · [F12 raw runs](../../../experiments/cache-fault-tolerance/raw-results/f12-writeback-transition-order/)
