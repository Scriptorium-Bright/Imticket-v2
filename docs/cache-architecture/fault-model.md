# 장애 모델과 적용 범위

표의 `적용`은 해당 구조에 실제 장애 경계가 있다는 뜻이다. 각 행에 기록한 실행 범위만 측정 완료로 취급하고, 나머지는 미측정이다. Queue Redis는 seat Redis와 별도 의존성이므로 F01-Q로 구분한다. 사용자 입력의 F01~F13 ID를 유지한다.

| 시나리오 | V0 | V1 | V2 | V3 | V4 | 주입·판정 핵심 |
|---|---|---|---|---|---|---|
| F01 seat Redis process/connection loss, restart, cache loss | N/A | 적용 | 적용 | 적용 | 적용 | Redis read fallback, write failure, DB ledger 응답, rebuild 지연·DB amplification. V1–V4 각 3/3에서 outage/restart cache rebuild 후 map과 DB 일치, Queue Redis 지속 응답 확인 ([V1](../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v1/), [V2](../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v2/), [V3](../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v3/), [V4](../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v4/)) |
| F01-Q Queue Redis loss | 적용 | 적용 | 적용 | 적용 | 적용 | V0–V4 RC 각 3/3: 신규 join HTTP 503, admitted 예약 API HTTP 500 fail-closed, DB 변경 0건; Redis 재기동 뒤 permit·신규 입장·same-key replay 복구. Redis volume/AOF 유지 |
| F02 app crash around reservation DB commit / response | 적용 | 적용 | 적용 | 적용 | 적용 | V0–V4 RC에서 relay가 upstream HTTP 200을 받은 뒤 client 응답을 폐기, 3/3 per version; 동일 키 replay·DB/map 대사. App SIGKILL과 DB commit 전 crash는 미실행 |
| F03 seat cache write then app/Redis crash | N/A | 적용 | 적용 | 적용 | 적용 | V1 fill/invalidation, V2 post-commit Lua, V3/V4 intent/job stage. V3/V4 RR·RC에서 committed reservation/payment + 2 jobs 후 app/seat Redis SIGKILL, 각 조합 3/3 DB recovery |
| F04 async projection before MySQL projection | N/A | N/A | N/A | 적용 | 적용 | 예약 원장/job commit과 worker 반영 사이 crash; V3/V4 RR·RC 각 3/3 pending jobs를 restart 후 적용하고 map 대사 |
| F05 async batch partially processed / duplicate / ordering | N/A | N/A | N/A | 적용 | 적용 | Duplicate replay/ID ordering: V3/V4 RC 각 3/3, 4 jobs drain 후 `CONFIRMED/APPLIED`, seat/map `RESERVED`, attempts/link 1, jobs 0. Controlled rollback: MySQL `BEFORE DELETE` trigger가 projection UPDATE 뒤 SQLSTATE 45000을 발생시켜 V3/V4 각 3/3에서 seat `AVAILABLE`와 jobs 2개가 유지됨; trigger 제거 뒤 jobs 0 및 `RESERVED` map으로 복구. Semantic old/new state reversal은 job에 seat ID만 있어 불가. SIGKILL·COMMIT ack 불명확성은 미검증 |
| F05-Q DB commit 후 cache update/invalidation failure | N/A | 적용 | 적용 | 적용 | 적용 | V1 invalidate, V2 write-through, V3/V4 hint 실패를 구분; stale window와 DB 원장 보존 |
| F06 cold cache, stampede, recovery traffic spike | direct DB path | 적용 | 적용 | 적용 | 적용 | V0–V4 RC, 50석 fixture에서 64개 동시 GET의 cold/warm burst 각 3회. 모든 run 64/64 정상; V0 cold/warm `Innodb_rows_read` 3,200/3,200, V1–V4 50/0. Seat-cache metric은 cold 1 miss/fill + 63 hit, warm 64 hit. 이 작은 fixture 실험은 1,500 VU stampede·CPU/메모리 peak를 검증하지 않음 ([F06 CSV](../../experiments/cache-fault-tolerance/processed-results/f06-cold-cache-summary.csv)) |
| F07 MySQL process/connect/restart | 적용 | 적용 | 적용 | 적용 | 적용 | V0–V4 RC SIGKILL/restart 각 3/3: outage 신규 요청 HTTP 503, 기존 `PENDING_PAYMENT` 보존, recovery 후 same-key retry/replay 1건 및 map 대사. RR·volume loss는 미실행. Latency/pool은 별도 F08에서 주입했다; endpoint partition도 F08에서 분리 검증 |
| F08 Redis/DB network delay, partition, timeout | 적용 | 적용 | 적용 | 적용 | 적용 | Seat Redis endpoint partition V1–V4 RC 각 3/3, MySQL/Queue Redis endpoint partition V0–V4 RC 각 3/3. MySQL egress delay 100ms/64 GET와 1000ms/200 GET은 V0–V4 RC 각 3/3. Stress에서 V0 Hikari timeout/HTTP 503, V3/V4 client read timeout, V1/V2 200/200을 관측했다. MySQL·DB-seat/job·qdisc safety gates와 delay 제거 후 recovery 200/200은 15/15. Read-only 50석 조건이며 write, 양방향 delay, sustained workload, 1,000석 full map은 미검증 ([seat Redis CSV](../../experiments/cache-fault-tolerance/processed-results/f08-seat-redis-partition-summary.csv), [MySQL partition CSV](../../experiments/cache-fault-tolerance/processed-results/f08-mysql-network-partition-summary.csv), [MySQL delay CSV](../../experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv), [Queue Redis CSV](../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv)) |
| F09 seat Redis full data loss | N/A | 적용 | 적용 | 적용 | 적용 | V1–V4 RC 각 3/3: 전체 `FLUSHDB`, keyspace 0 확인, MySQL `PENDING_PAYMENT`/physical `LOCKED` 보존, map 재조회 후 key 2개와 `LOCKED` map 재생성, V3/V4 job drain. DB/RDB data loss는 아님 ([F09 CSV](../../experiments/cache-fault-tolerance/processed-results/f09-seat-redis-full-loss-summary.csv)) |
| F10 provider PAID 후 app crash/response loss | 적용 | 적용 | 적용 | 적용 | 적용 | Durable PortOne-shaped test provider에 `PAID`를 저장하고 첫 조회 중 app SIGKILL 후 재조회·DB/cache ledger 대사를 V0–V4 RC 각 3/3 확인. 실제 PG 계약, `PAID` 응답 수신 뒤 DB commit 전 crash, provider storage loss는 미검증 |
| F11 cache invalidation/update failure | N/A | 적용 | 적용 | 적용 | 적용 | V1–V4 RC 각 3/3: seat Redis EVAL/EVALSHA ACL 거부 뒤 DB 예약 commit, callback failure, stale AVAILABLE map, competing booking HTTP 409 `SEAT_UNAVAILABLE`, 20초 TTL 뒤 LOCKED map 수렴. V3/V4 job drain 3/3. Network loss, 2초 기본 TTL, multi-instance cache fill race는 미검증 ([F11 CSV](../../experiments/cache-fault-tolerance/processed-results/f11-cache-invalidation-failure-summary.csv)) |
| F12 delayed duplicate write-back transition jobs | N/A | stale fill only | versioned cache update | 적용 | 적용 | V3/V4 RC 각 3/3: 실제 예약 만료→재선점→fake 결제확정으로 4개 job 적재, duplicate 4개와 ID 역행 created_at 후 batch 1로 replay. 6/6에서 EXPIRED/CONFIRMED/APPLIED, active link 1, physical/map RESERVED, queue 0. ID-only job이라 payload 상태 역전, 동시 worker, commit uncertainty는 미검증 ([F12 CSV](../../experiments/cache-fault-tolerance/processed-results/f12-writeback-transition-order-summary.csv)) |
| F13 eviction/memory pressure | N/A | 적용 | 적용 | 적용 | 적용 | 전용 Redis에서 `maxmemory=4 MiB`, `192×64 KiB` pressure. `allkeys-lru`: V1–V4 RC 각 3/3에서 cache data key TTL 전 eviction 및 DB map 회복. `noeviction`: 각 3/3에서 160–162 SET 거부, eviction 0; 1-byte forced cache miss는 `read_fallback` +1로 DB `LOCKED` 응답. DB ledger/physical seat 유지, write-back queue drain, immediate stale map 0/24. host OOM/1,500 VU는 미검증 ([F13 CSV](../../experiments/cache-fault-tolerance/processed-results/f13-seat-redis-eviction-summary.csv)) |

## 작업 경계

### V0~V2의 동기 좌석 상태

`ReservationCreationService.create`와 결제 완료·만료 transition은 seat row와 예약 ledger를 같은 DB transaction에서 변경한다. commit 전 app crash는 해당 DB transaction rollback을, commit 후 crash는 durable state와 HTTP 응답 유실을 검증한다. idempotency claim은 별도 `REQUIRES_NEW` transaction이므로 PROCESSING lease와 retry를 별도로 확인한다. F10은 provider approval가 독립 저장된 뒤 앱이 첫 조회 응답을 받기 전에 죽는 경우와 이후 재조회를 확인했으며, approval 응답 수신부터 DB commit 사이의 crash는 별도 경계다.

### V1/V2의 캐시 갱신

V1의 fill/invalidate, V2의 after-commit Lua update는 DB transaction과 원자적이지 않다. DB commit 전/후와 Redis 적용 전/후를 분리한다. 조회 캐시가 stale해도 선점의 최종 권한은 DB에서 유지되어야 한다.

### V3/V4의 write-back

`writeBack.enqueue`에서 Redis intent를 기록한 뒤 DB transaction에서 projection job을 저장한다. Redis intent와 DB job은 atomic하지 않다. business reservation/payment/outbox는 DB 원장과 같은 transaction에 있고, worker는 job lock·seat lock·ledger read·seat update·job delete를 DB transaction에 둔다. worker commit 뒤 ACK 경계는 실제 ACK가 없고 job delete commit이 전달 확인 역할을 하므로, crash 이후 재전달과 중복 UPDATE가 idempotent한지 확인한다.

## 사용자 트래픽 중 장애 결과 분류

각 요청은 아래 중 하나로 분류한다.

- DB 기준 성공 후 client response loss
- 정상 업무 충돌 (`SEAT_UNAVAILABLE`, sold out)
- 의도된 fail-closed 거절
- cache read fallback 성공
- 시스템 timeout/5xx
- 결제 응답 불확실 또는 추적 가능한 reconciliation 대기
- 검증된 영구 데이터 손상

HTTP 200만으로 업무 성공 처리하지 않는다. 응답 성공은 API 계약, MySQL reservation/payment ledger, 외부 Fake PG 상태를 함께 확인한다.
