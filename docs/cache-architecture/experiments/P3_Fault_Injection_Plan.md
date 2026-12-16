# Phase 3 Plan · Fault Injection

## 공통 실행 준비

1. OCI container labels, image digest, app profile, MySQL/Redis settings, session isolation, volume mapping 저장.
2. 신규 fixture를 만들고 전체 seat ID, DB ledger, active projection job, Fake PG state를 baseline으로 저장.
3. warm-up 및 baseline traffic을 고정하고 API, Prometheus, MySQL status, Redis INFO, app logs 수집.
4. 주입 명령에 target container ID를 고정하고 timestamp를 UTC/KST 둘 다 남긴다.
5. 장애 유지, 감지, fail-closed/fallback 동작 및 외부 PG/DB 응답을 기록.
6. 장애 복원 후 readiness, backlog drain, DB/cache/PG reconciliation, integrity invariants를 반복 확인.
7. fixture ID만 정리하고 raw evidence 보존.

## 시나리오 실행 순서

| 순번 | 테스트 묶음 | 적용 | 판정 핵심 | 현재 상태 |
|---:|---|---|---|---|
| 1 | F01 seat Redis stop/restart, cache empty | V1–V4 | fallback 성공, stale/DB amplification, rebuild | V1–V4 각 3회 완료 |
| 2 | F01-Q Queue Redis stop/restart | V0–V4 | 신규 entry 차단, admitted permit 동작, 복구 | V0–V4 RC 각 3/3 통과; 초기 V0 gate 설정 오류 진단 1회는 제외 |
| 3 | F02 committed response loss + idempotency replay | V0–V4 | 응답 폐기 후 commit된 booking 생존, 같은 키 재생, DB/map 대사 | V0–V4 RC 각 3/3 완료; app SIGKILL/commit 이전 crash는 미실행 |
| 4 | F03/F04 app+seat Redis crash with durable pending jobs | V3/V4 | business ledger/job durability, restart projection, cold cache | V3/V4 RR·RC 각각 3/3 완료 |
| 5 | F05 worker rollback, duplicate job, order reversal | V3/V4 | DB atomicity, retry, no duplicate/lost projection | Duplicate replay/ID ordering V3/V4 RC 각 3/3; deterministic SQL failure before job deletion V3/V4 RC 각 3/3에서 rollback 후 trigger 제거·재시도 복구. Semantic state-payload reversal은 schema 제약으로 미검증. V4 RR 1213 진단은 별도 |
| 6 | F06 cold-cache/stampede burst | V0–V4 | DB peak, p95/errors, cache fill and hit convergence | 50석 fixture, 64 simultaneous GET, cold/warm 각 V0–V4 RC 3회 완료; 1,500 VU·resource peak는 미검증 |
| 7 | F07 MySQL SIGKILL/restart | V0–V4 | fail-closed, committed hold survival, Hikari recovery, idempotent same-key retry | V0–V4 RC each 3/3 complete; RR/volume cells pending. MySQL network partition and latency are tracked separately under F08 |
| 8 | F08 network delay/partition | 적용 matrix | timeout propagation, fallback, recovery | Seat Redis, MySQL, Queue Redis endpoint partitions V0–V4 RC 3/3. MySQL 100ms/64-GET cell and adaptive 1000ms/200-GET stress cell V0–V4 RC 3/3; see Exec for per-version 503/client-timeout behavior. Booking writes, bidirectional delay, 1,000-seat maps and sustained workload remain untested |
| 9 | F09 explicit full seat Redis keyspace loss | V1–V4 | DB-based map rebuild and durable ledger/projection check | V1–V4 RC 각 3/3 통과; MySQL/PG/Redis volume loss는 미검증 |
| 10 | F10 durable provider approval then app SIGKILL during lookup | V0–V4 | 외부 승인 원장 보존, 앱 복구 후 재조회, 결제·예약·좌석 대사 | V0–V4 RC primary 각 3/3 완료, 별도 V0 pilot 1회 통과; 응답 수신 뒤 DB commit 전 crash는 미검증 |
| 11 | F11 cache invalidation/update failure | V1–V4 (V0 N/A) | DB commit 성공 뒤 Redis Lua가 거절될 때 stale map 지속시간, 재선점 차단, TTL 이후 수렴 | V1–V4 RC 각 3/3 primary, 12/12 전체 assertions 통과; 별도 V1 pilot 2회 중 1회 exact ACL 복원 gate는 미통과 |
| 12 | F12 write-back transition/job order | V3–V4 (V0–V2 N/A) | hold/expire/re-hold/confirm 전이로 생성한 작업을 지연·중복시키고 timestamp를 역순화한 뒤 latest ledger/projection/map 대사 | V3/V4 RC 각 3회, 6/6 runs·5/5 gates 통과. 상태 payload 역전·동시 worker는 미검증 |
| 13 | F13 maxmemory/eviction | V1–V4 | cache loss/write error vs booking authority | `allkeys-lru` / `noeviction`, V1–V4 RC each 3/3; map key eviction, write rejection, DB fallback and TTL convergence observed |

각 유효 시나리오는 3회 반복한다. 정확한 commit/response hook이 없는 케이스는 우선 관측 가능한 post-commit boundary로 제한하고 미검증 지점을 적는다.

## F10 실행 계획 · durable provider approval과 app SIGKILL

- 대상: V0–V4, RC, 각 3회. 운영 PG가 아닌 디스크 영속 상태와 audit log를 가진 격리형 PortOne 호환 test provider를 사용한다.
- 사전 조건: 전용 50석 fixture, 단일 계정·좌석, queue admission 정상, projection job 0건. 좌석 pre-reserve 및 결제 준비 후 provider volume에 `PAID`/거래 ID/금액/통화를 저장한다. 앱 DB는 `READY`/`PENDING_PAYMENT`/`LOCKED`, 시도는 `READY`, 확정 outbox는 0건이어야 한다.
- 주입: 첫 provider 조회를 test provider에서 대기시킨다. Provider audit의 `lookup_blocked` 및 DB baseline을 확인한 뒤 해당 Compose project의 app container만 SIGKILL한다. MySQL·Redis·queue·provider는 계속 실행한다.
- 복구: SIGKILL 직후 provider `PAID` 지속과 DB baseline 보존을 확인한다. 이전 lookup을 해제하고 app container를 재시작해 health readiness를 관측한다. 같은 주문의 verify를 재호출해 provider 결과를 재조회하고 payment attempt, order, reservation, seat, confirmation outbox, projection backlog와 seat map을 대사한다.
- 통과 기준: provider에 승인 레코드가 crash 전후 존재, 앱 종료 후 로컬 승인 적용 전 상태 보존, 복구 retry 뒤 `APPLIED`/`CONFIRMED`/`RESERVED`, 검증된 attempt 1개, 확인 outbox 1개, seat link 1개, write-back queue drain, API와 map이 DB와 일치해야 한다. 각 버전에서 3회 반복한다.
- 통제/격리: Compose project label 확인 후 app만 종료한다. test provider는 host loopback 포트와 별도 named volume을 사용한다. Outbox relay는 이 F10에서 끄되 transactional outbox writer는 유지해 row의 원자성을 확인한다. 원시 결과 복사 시 account/token 및 provider 데이터 volume은 제외한다.
- 범위 한계: SIGKILL은 첫 provider GET 응답이 app에 도달하기 전에 일어난다. Provider가 승인 결과를 응답한 뒤 app DB commit 전에 죽는 경계는 이 probe가 증명하지 않는다. Test provider 결과는 실제 PG/API의 내구성 또는 결제 대사 계약을 대신하지 않는다.

## F11 실행 계획 · post-commit cache invalidation/update failure

- 대상: V1–V4, RC, 각 3회. V0는 seat cache가 없어 N/A다.
- 준비: 50석 disposable fixture, 2개 test account, 20초 cache TTL, V3/V4 worker poll 100ms로 설정한다. 대상 좌석의 `AVAILABLE` map을 cache에 적재하고 Redis `EVAL`/`EVALSHA` 권한을 fault 전 확인한다.
- 주입: 전용 seat Redis의 default ACL에서 `eval`/`evalsha`만 잠시 차단한다. Queue Redis와 MySQL은 바꾸지 않는다. API pre-reserve를 실행해 MySQL ledger commit을 확인하고, app의 cache update/invalidation failure counter를 기록한다. ACL 차단 중 cached map을 다시 읽어 stale 상태 여부와 실제 HTTP status를 저장한다.
- 무결성 확인: 두 번째 test account로 같은 좌석 pre-reserve를 요청한다. HTTP 409와 `SEAT_UNAVAILABLE`, active seat assignment 1개 및 중복 reservation/seat link 0건을 확인한다. 이 검사는 cache가 booking authority가 아님을 확인하는 bounded API assertion이다.
- 복구: 주입 전 전용 Redis의 기본 ACL이 stock 상태인지 확인한다. 실험 중 `eval`/`evalsha`를 차단한 뒤 ACL을 원래 기본 규칙으로 정확히 복원한다. Cache TTL이 끝날 때까지 polling하고 다음 map read가 DB/ledger의 `LOCKED` 상태로 수렴하는지 확인한다. V3/V4는 pending projection job drain 이후 physical seat도 대사한다.
- 통과 조건: 업무 DB commit 성공, Redis callback 실패가 관측됨, 중복 선점 불가, stale window의 실제 길이가 기록됨, TTL/repair 뒤 map과 ledger 일치, worker queue 0, ACL 원상 복구. Stale map은 실패로 숨기지 않고 일관성 한계의 실측 증거로 기록한다.
- 범위 한계: 이 ACL injection은 Redis Lua 명령 권한 오류를 모사하며 network timeout, Redis process loss, command 응답 유실 또는 multi-instance cache race를 대체하지 않는다. V1–V4 기본 2초 TTL과 다른 20초 설정은 stale map을 관찰하기 위한 별도 fault profile이다. 따라서 실측 stale 지속시간을 운영 기본 TTL 결과로 일반화하지 않는다.

## F12 실행 계획 · delayed and reordered write-back jobs

- 대상: V3/V4, RC, 각 3회. V0–V2는 durable projection worker가 없어 N/A다.
- 준비: 50석 disposable fixture, SEAT_CACHE_WRITE_BACK_POLL_DELAY=10m, batch size 1, hold duration 30m, 만료 scheduler 250ms. 매 전이에서 DB ledger, physical seat, 좌석별 job을 snapshot한다.
- 전이: 같은 좌석에 실제 pre-reserve hold를 만들고, 해당 disposable reservation 하나의 expired_at만 SQL로 과거 시점에 둔다. 실제 만료 scheduler와 ReservationExpiryTransition이 이를 EXPIRED/AVAILABLE로 처리하도록 둔 다음 같은 좌석을 다시 hold하고 fake provider로 결제를 검증해 CONFIRMED/RESERVED로 만든다.
- 역순/중복 replay: 원래 4개 job이 적재된 것을 확인하고, 같은 좌석 ID를 가진 중복 4개를 추가한다. 8개 전체의 created_at은 ID 오름차순과 반대로 만든다. app을 worker poll 500ms, batch size 1로 재시작해 매 commit마다 남은 ID, pending count, physical seat을 관측한다.
- 통과 조건: 만료 예약 EXPIRED, 최신 예약 CONFIRMED, payment APPLIED, 검증 attempt/outbox/active seat link 각 1개, physical seat와 public map RESERVED, pending jobs 0이어야 한다. 반복별 원시 timeline과 중간 ledger/job snapshot을 보존한다.
- 범위 한계: 현재 job에는 좌석 ID만 저장되어 status/version payload가 없으므로 서로 다른 semantic status event의 역순 replay는 표현할 수 없다. 이 실험은 오래된/중복된 ID-only job이 뒤늦게 처리될 때 worker가 최신 ledger를 읽어 projection하는지를 확인한다. concurrent worker, 프로세스 crash/uncertain commit은 별도 경계다.

## F08 실행 계획 · MySQL network partition

- 대상: V0–V4, RC, 각 3회. 기존 seat Redis partition과 별도 fault cell로 취급한다.
- 준비: 50석 disposable fixture와 test account를 사용한다. 예약 1건을 먼저 commit하고 두 좌석 map을 warm-up한다. projection queue는 0이어야 한다. MySQL/app/queue는 동일한 dedicated Compose project에 있어야 하며 MySQL에는 해당 project 전용 network 한 개만 연결되어야 한다.
- 주입: MySQL 프로세스는 계속 실행한 채 해당 컨테이너만 전용 Compose network에서 disconnect한다. 내부 `mysqladmin ping`으로 DB process 생존을 확인한다. Nginx와 Queue Redis는 계속 둔다.
- 노출 구간: 40초 고정. probe timer는 Docker disconnect 명령을 시작하기 직전에 시작하고 reconnect 요청 직전에 끝낸다. 분리 중 warmed seat-map GET과 새 좌석 pre-reserve 요청을 차례로 보내 응답 및 오류를 기록한다. V0 DB map read가 오래 걸리더라도 target window가 동일하도록 남은 시간을 기다린 뒤 MySQL endpoint를 원래 alias로 재연결한다. Docker detach/attach 명령의 실행시간은 실제 network-down 구간과 별도로 정확히 계측하지 못하므로 raw timestamp를 함께 남긴다.
- 복구: MySQL SQL readiness와 queue admission을 포함한 DB-backed reservation-detail read를 별도로 반복 관측한다. 자동 복구가 90초 안에 안 되면 해당 사실을 보존한 뒤 app restart를 복구 절차로 기록하고, 같은 멱등성 키로 예약을 재시도한다.
- 통과 조건: MySQL process 생존, outage 중 새 booking fail-closed/transport failure, 기존 booking 보존, 앱 DB read 복귀, outage key 재시도 2회가 단일 reservation/link로 수렴, final map과 DB 일치, projection backlog 0. 자동 앱 복구 시간과 manual restart 필요 여부는 전략 점수와 별도 기록한다.
- 범위 제한: MySQL network partition만 검증한다. packet latency, pool exhaustion, sustained traffic, DB storage loss, PG 승인 대사는 별도 cell이다. Queue Redis network partition은 아래 독립 cell에서 수행한다. 40초 probe는 service RTO/SLO가 아니다.

## F08 실행 계획 · MySQL egress delay and Hikari pool pressure

- 대상: V0–V4, RC, 각 3회. MySQL endpoint partition과 분리된 latency-injection cell이다.
- 준비: 50석 disposable fixture, 64개 동시 seat-map GET, app pool `max=30`, `minimumIdle=5`, connection timeout 3초. 각 run에서 seat cache를 비워 cold baseline을 만든다.
- 주입: 전용 MySQL Compose network의 MySQL container host-veth에만 `tc netem delay 100ms` egress qdisc를 적용한다. 적용 전 해당 interface가 `noqueue`인지 확인하고, 다른 interface·network에는 변경하지 않는다. 이 설정은 MySQL endpoint의 한 방향 egress 지연이며 RTT 100ms로 해석하지 않는다.
- 측정 순서: delay 전 cold burst → seat cache flush → delay 중 cold burst → delay 제거 및 `noqueue` 복귀 검증 → cache flush 후 recovery cold burst. 매 구간 API latency/success, 150ms cadence Hikari gauges, MySQL `Com_select`/InnoDB rows-read/buffer-pool counters를 수집한다.
- 통과 조건: 각 64-request burst에서 64/64 valid map, MySQL process 유지, DB 좌석 50/50 `AVAILABLE`, projection backlog 0, 주입한 qdisc 제거 및 기본 상태 복구. Hikari pending/timeout은 관측 지표이지 사전 합격 조건이 아니다.
- 해석 범위: 100ms egress와 50석·64 GET의 소규모 stress다. 한 번의 low-volume cell에서 Hikari pending이 없더라도 풀 고갈을 통과했다고 말하지 않는다. 높은 동시성, write/booking workload, 양방향 지연, timeout 유도, 운영 SLO, 물리 disk I/O는 별도 검증이다.
- 정리: MySQL 전용 qdisc는 probe의 `finally`와 runner 후처리에서 원상 복구한다. fixture와 임시 인증 자료는 정리하고, OCI raw JSON 및 안전한 preflight 자료만 local evidence에 복사한다.

### 계획 보정 · 200개 동시 요청과 1초 one-way 지연

2026-12-16에 100ms/64 GET cell에서 V0의 Hikari 대기만 관측되고 acquisition timeout은 없어서, timeout 동작을 확인할 추가 조건을 계획했다. 먼저 V0 파일럿에서 200 GET과 MySQL host-veth egress 1000ms를 적용한다. 파일럿에서 pool wait/timeout이 재현되면 V0–V4 RC를 동일 조건으로 각 3회 실행한다.

- 통제 조건: 50석 모두 AVAILABLE, read-only GET만 실행, `maximumPoolSize=30`, `minimumIdle=5`, acquisition timeout 3000ms, 2초 seat-map TTL, 각 run은 cold baseline → 지연 중 cold burst → qdisc 제거 후 cold recovery 순서다.
- 주입: MySQL 전용 host-veth egress에만 `tc netem delay 1000ms`; one-way 지연으로 기록하고 RTT로 부르지 않는다.
- 판정: HTTP 성공 및 client timeout, sampled Hikari pending/timeout counter, MySQL rows-read, DB seat/queue 불변식, MySQL 생존, qdisc 복구를 각각 기록한다. 지연 단계 오류 응답도 결과로 보존하며 이를 안전성 gate에 섞지 않는다. Recovery cold burst는 200/200 유효 map을 요구한다.
- 종료 조건: 각 버전 3회 및 V0 pilot을 완료하거나, qdisc/데이터 안전성 gate 실패 시 원상복구 후 matrix를 중지한다. 이 50석 GET-only 스트레스는 예약 write, 1,000석/1,500명 처리량, 양방향 지연 또는 production SLO를 대신하지 않는다.
- 결과: 수정 전 `tc` 표기 해석 실패 run은 제외 사유와 함께 raw에 보존한다. 수정한 parser로 성공한 V0 pilot과 15개 primary run을 [P3 Exec](P3_Fault_Injection_Exec.md)에 기록한다.

## F08 실행 계획 · Queue Redis network partition

- 대상: V0–V4, RC, 각 3회. process stop/restart인 F01-Q와 독립된 endpoint-partition cell이다.
- 준비: 50석 disposable fixture와 두 test account를 사용한다. 기존 `PENDING_PAYMENT` 예약 및 Queue Redis active permit을 만든 뒤, 다른 좌석과 newcomer를 분리 중 요청할 준비를 한다. Projection queue는 비어 있어야 한다.
- 주입: Queue Redis process는 계속 실행한 채 해당 컨테이너만 전용 Compose network에서 disconnect한다. 컨테이너 내부 `redis-cli PING`이 PONG인지 확인해 process shutdown과 network isolation을 구분한다. MySQL/app/Nginx/Queue API와 별도 seat Redis는 유지한다.
- 노출 구간: 40초 target. 분리 중 reservation preflight, 신규 queue join, 기존 admission status를 요청하고 HTTP/transport 결과와 DB 원장을 기록한다. Docker disconnect 명령 시작 직전부터 reconnect 요청 직전까지를 제어 구간으로 측정하며 detach/attach 명령 실행시간은 wire-level outage와 분리해 계측하지 못한다.
- 복구: 기존 active permit의 유지 여부와 Redis PING을 확인하고 새 entrant admission, 동일 예약 key retry/replay, API map·DB ledger 및 projection drain을 대사한다. 예외가 발생해도 `finally`에서 원래 network alias를 복원한다.
- 통과 조건: 분리 중 queue와 예약 preflight가 fail-closed, outage key/좌석 변경 없음, 기존 hold 보존, reconnect 후 기존 permit/new entrant 회복, same-key retry 2회가 단일 reservation/link로 수렴, map과 DB 일치, projection queue 0.
- 범위 제한: one-node Queue Redis endpoint isolation, low-volume fixture만 검증한다. Redis data loss/AOF 복구, multi-node failover, sustained throughput/SLO, DB latency/pool exhaustion, PG 대사는 검증하지 않는다.

## F13 실행 계획 · Redis eviction / write rejection

- 대상: V1–V4, RC, `allkeys-lru`와 `noeviction`을 각각 3회. 전용 seat Redis만 사용한다.
- 가설: `allkeys-lru`는 seat-map data key를 축출해도 다음 조회가 DB에서 현 상태를 재구성한다. `noeviction`은 메모리 초과 쓰기를 거절하지만 MySQL 예약 원장은 성공 여부의 기준으로 남는다. 캐시 갱신 실패 시 즉시 map이 오래될 수 있으므로 2초 TTL 이후에도 DB 상태와 일치하는지 별도 확인한다.
- 준비: 30석 disposable fixture, RC app DB sessions, 2초 cache TTL, projection queue empty, 초기 seat-map `AVAILABLE`을 Redis에 적재한다.
- 주입: seat Redis에만 4 MiB `maxmemory`를 설정하고 `allkeys-lru` 또는 `noeviction`을 선택한다. 192개의 64 KiB test key를 pipeline으로 써 `evicted_keys`, cache data key의 생존/TTL, memory, Redis write errors를 기록한다. `noeviction`에서는 추가로 maxmemory를 1 byte로 낮추고 해당 fixture의 map/generation key만 삭제한 뒤 cache miss를 만들어 DB fallback과 `read_fallback` counter를 확인한다. Queue Redis와 MySQL의 저장 설정은 바꾸지 않는다.
- 흐름: 압박 뒤 한 좌석 pre-reserve를 커밋하고 DB ledger/physical seat, 즉시 map, write-back backlog를 수집한다. map 요청을 다시 한 뒤 TTL 경과 시 재조회하여 `LOCKED`로 수렴하는지 검사한다.
- 통과 조건: 정책에 맞는 실제 eviction 또는 write rejection 관측, 확정 전 예약 ledger와 물리 좌석의 일치, write-back job drain, TTL 이후 API map/DB 일치. 즉시 stale map이 관측되면 이를 별도 결함/일관성 창으로 기록하며 숨기지 않는다.
- 통제 및 위험: 각 회차 전후 전용 seat Redis DB만 `FLUSHDB`하고 설정을 128 MiB / `allkeys-lru`로 복구한다. fixture ID manifest만 정리한다. 결과는 기존 30-run 성능 matrix와 분리한다.
- 완료 후: run JSON, Redis INFO, cache key 존재/TTL, API map, DB snapshot, Redis pressure 명령의 오류·응답 수, cleanup 결과를 원시 증거로 보존하고 processed CSV를 생성한다.

## F01 단일 좌석 진단 workload

`experiments/cache-fault-tolerance/scripts/run-f01-seat-redis.sh`는 V1~V4에 각각 적용한다. 각 반복은 전용 OCI project에 만든 50석 fixture에서 test account 1개로 실제 선점 transaction을 commit하고, 다음을 순서대로 확인한다.

1. 정상 상태 map에서 선점 좌석이 `LOCKED`로 보이는지 확인
2. 전용 seat Redis container만 stop
3. Queue Redis `PING`, seat-map API, MySQL seat/reservation snapshot을 확인
4. seat Redis container를 반드시 다시 start하고 readiness를 기다림
5. seat-map 요청으로 cache rebuild 후 map·DB를 대사
6. 검증 성공 시 해당 임시 fixture만 ID 기반으로 삭제

이 probe는 성능 재측정 workload가 아니라 Redis 단절 중 fallback과 복구를 검증하는 결정적 단일 booking probe다. 따라서 요청량 성능·stampede 효과로 일반화하지 않는다. 50석 test fixture는 준비 시간과 불필요한 DB 쓰기를 줄이기 위한 실험 차이다.

## 측정값

Throughput/RPS, API별 p50/p95/p99, system error/timeout, fault 중 성공·fail-closed, Tomcat/Hikari, MySQL counters/lock waits, Redis ops/eviction/memory, shared device I/O, detection/recovery/RPO/RTO, job backlog/oldest age, data mismatch, duplicate/irrecoverable booking, PG unresolved 결과를 기록한다.

## Stop 조건

대상이 전용 container인지 불명확, fixture DB 상태와 초기 대사 불일치, 운영/다른 Compose project로의 연결, PG external production endpoint, uncontrolled volume loss, 또는 이미 hard-gate 위반이 발견되면 해당 전략의 신규 fault injection을 중지하고 evidence를 보존한다. 데이터는 임의 수선해 기존 결과를 대체하지 않는다.
