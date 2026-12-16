# Fault Tolerance Comparison · 현재까지 실행한 fault cells

## 범위

F01은 V1–V4 전용 seat Redis container를 stop한 뒤 다시 start하고, seat-map API와 MySQL 예약/좌석을 대사했다. V0는 seat Redis가 없어 F01 적용 대상이 아니다. 각 실험은 50-seat disposable fixture에서 test account 하나로 한 좌석을 선점하는 결정적 probe였다. DB isolation RC, worker poll 100ms, seat-map cache TTL 2초였으며 각 V1–V4를 3회 실행했다.

위 F06 수치는 장애 중 throughput, 1,500명 부하, Redis network partition, application crash, DB failover 또는 cache stampede를 측정한 결과가 아니다. network partition은 아래 F08에서 별도 검증한다. F06 probe elapsed는 Queue Redis admission과 API 요청을 포함한다.

## 결과

### F06 cold/warm map burst

RC 50석 fixture에서 cold 64개, 이어서 warm 64개 seat-map GET을 동기 barrier로 보냈다. 버전별 3회씩 각 wave의 192/192 응답이 유효한 `AVAILABLE` map이었다.

| Version | Cold p95 median | Warm p95 median | MySQL rows read cold / warm median | Cache metric cold / warm |
|---|---:|---:|---:|---|
| V0 | 277.3 ms | 203.9 ms | 3,200 / 3,200 | N/A |
| V1 | 172.2 ms | 184.4 ms | 50 / 0 | 1 miss + fill, 63 hit / 64 hit |
| V2 | 172.7 ms | 154.1 ms | 50 / 0 | 1 miss + fill, 63 hit / 64 hit |
| V3 | 215.3 ms | 198.0 ms | 50 / 0 | 1 miss + fill, 63 hit / 64 hit |
| V4 | 233.6 ms | 212.9 ms | 50 / 0 | 1 miss + fill, 63 hit / 64 hit |

이 값은 50석·64 동시 요청 probe의 세 반복 중앙값이다. 1,500 VU stampede, 전체 1,000석 payload, CPU/memory peak, service-attributed I/O 또는 장애 중 처리량을 측정하지 않았으므로 아키텍처 성능 순위로 해석하지 않는다. OCI 같은 host에서 실행했고 seat-map rate 설정도 기준 성능 profile과 달랐다.

### F09 explicit seat Redis keyspace loss

V1–V4 RC 각 3회에서 좌석 Redis `FLUSHDB` 후 `DBSIZE=0`을 확인하고 DB-backed seat-map read로 keyspace를 재생성했다.

| Version | Runs | Keys before → after flush → rebuild | Ledger / physical seat / map | Projection jobs |
|---|---:|---|---|---|
| V0 | N/A | N/A | 좌석 Redis 없음 | N/A |
| V1 | 3/3 | 2–3 → 0 → 2 | `PENDING_PAYMENT` / `LOCKED` / `LOCKED` | N/A |
| V2 | 3/3 | 3–5 → 0 → 2 | `PENDING_PAYMENT` / `LOCKED` / `LOCKED` | N/A |
| V3 | 3/3 | 3–4 → 0 → 2 | `PENDING_PAYMENT` / `LOCKED` / `LOCKED` | 0 after drain |
| V4 | 3/3 | 3–4 → 0 → 2 | `PENDING_PAYMENT` / `LOCKED` / `LOCKED` | 0 after drain |

이 실험은 cache keyspace만 지웠다. MySQL, Queue Redis, Redis volume, app은 계속 실행 중이었다. Redis durable-storage loss, MySQL/PG 손실, 서비스 RTO의 증거가 아니다.

## F08 · 좌석 Redis network partition

좌석 Redis process를 종료하지 않고 해당 컨테이너만 전용 Compose network에서 분리했다. 각 RC run에서 Redis process PING은 PONG, Queue Redis PING은 PONG이었고, outage map과 reconnect 후 map은 모두 DB의 `LOCKED` seat와 일치했다.

| Version | Recovered | Probe elapsed median (range) | `read_fallback` counter delta/run |
|---|---:|---:|---:|
| V1 | 3/3 | 0.445 s (0.444–0.465) | 1 |
| V2 | 3/3 | 0.470 s (0.467–0.482) | 1 |
| V3 | 3/3 | 0.621 s (0.606–0.637) | 2 |
| V4 | 3/3 | 0.605 s (0.592–0.659) | 2 |

Elapsed는 disconnect부터 map 및 DB snapshot 확인까지의 단일 probe 값이다. Nginx admission/API 시간이 포함되어 handler p95나 RTO가 아니다. Counter delta도 해당 실행 중 누적 metric 차이일 뿐 사용자 요청 수로 환산하지 않는다. 이 seat-Redis cell은 endpoint 분리만 확인했다. MySQL 및 Queue Redis partition과 MySQL delay/pool stress는 아래 별도 cell에서 검증했다. Sustained availability는 미검증이다.

| Version | 반복 성공 | Redis outage map | Redis restart 후 map | DB reservation/seat | Queue Redis | outage probe elapsed | Redis readiness |
|---|---:|---|---|---|---|---:|---:|
| V0 | N/A | seat Redis 없음 | N/A | 미실행 | seat Redis F01은 N/A; Queue Redis F01-Q 3/3 | N/A | N/A |
| V1 Cache-Aside | 3/3 | 3/3 `LOCKED` | 3/3 `LOCKED` | `PENDING_PAYMENT` / `LOCKED`, 보존 | F01 3/3 PONG; F01-Q 3/3 | 0.251–0.280 s | 0.405–0.436 s |
| V2 Write-Through | 3/3 | 3/3 `LOCKED` | 3/3 `LOCKED` | `PENDING_PAYMENT` / `LOCKED`, 보존 | F01 3/3 PONG; F01-Q 3/3 | 0.250–0.291 s | 0.407–0.412 s |
| V3 Write-Back | 3/3 | 3/3 `LOCKED` | 3/3 `LOCKED` | `PENDING_PAYMENT` 보존; 1회 projection job이 outage 중 처리됨 | F01 3/3 PONG; F01-Q 3/3 | 0.399–0.415 s | 0.400–0.419 s |
| V4 Coalescing | 3/3 | 3/3 `LOCKED` | 3/3 `LOCKED` | `PENDING_PAYMENT` / `LOCKED`, 보존 | F01 3/3 PONG; F01-Q 3/3 | 0.411–0.416 s | 0.389–0.413 s |

V1–V4 모든 실험에서 cache `read_fallback`이 증가했고, API가 반환한 seat status가 현재 DB 예약 ledger와 맞았다. 각 fixture는 검증 뒤 ID 기준으로 삭제했다. F01 전체에서 중복 판매는 만들지 않았으며 confirmed payment/PG 경계는 시험하지 않았다.

V3 2회차는 booking 직후 DB physical seat가 `AVAILABLE`, projection job 1건이었다. Redis가 down인 중 DB worker가 `LOCKED` projection을 반영하고 job을 제거했다. V4도 최종 queue는 0이었다. 이는 worker의 DB 독립성을 일부 확인할 뿐, application crash 뒤 committed job의 내구성을 증명하지는 않는다.

V4의 post-probe `DBSIZE`는 0/0/2였다. 이 값은 cache read 직후가 아니라 후속 snapshot 뒤에 측정했고 cache data TTL은 2초다. 따라서 0은 key를 재생성하지 못했다는 증거가 아니다. 세 회차 모두 recovery API가 성공했고 `filled` metric이 증가했다.

## F08 · MySQL endpoint network partition

MySQL process는 유지하고 해당 컨테이너의 전용 Compose network 연결만 끊었다. V0–V4 RC 각 3회, 고정 40초 조건이다. 기존 `PENDING_PAYMENT` booking과 좌석 map을 먼저 만들고, 분리 중 map GET과 새 좌석 예약 요청을 수행했다. 분리 중 새 예약 요청은 15/15 endpoint까지 도달한 뒤 HTTP 503 또는 client timeout으로 실패했다.

| Version | Runs | Map during partition | DB-backed app read recovery median (range) | Restart required | Existing hold + same-key retry + final reconciliation |
|---|---:|---|---:|---:|---:|
| V0 | 3/3 | DB-backed map 0/3 | 9.008 s (8.384–9.395) | 0/3 | 3/3 |
| V1 | 3/3 | Warm cache 3/3 | 8.540 s (6.872–9.236) | 0/3 | 3/3 |
| V2 | 3/3 | Warm cache 3/3 | 8.158 s (0.024–9.220) | 0/3 | 3/3 |
| V3 | 3/3 | Ledger-backed map 3/3 | 0.069 s (0.024–0.079) | 0/3 | 3/3 |
| V4 | 3/3 | Ledger-backed map 3/3 | 0.064 s (0.025–9.233) | 0/3 | 3/3 |

The controlled interval from Docker disconnect request to reconnect request measured 40.006–40.030 s across 15 runs. Docker detach/attach command time was not separately measured, so this is not an exact wire-level link-down duration. MySQL process replied to internal ping in all 15. After reconnect, a queue-admitted DB-backed reservation read succeeded without app restart in all runs. The prior booking remained `PENDING_PAYMENT`; each outage idempotency key recovered as one row and one seat link after two same-key requests; final map matched DB and V3/V4 jobs drained to 0. V0 could not serve its DB-backed seat map during partition, while V1–V4 returned their warmed map. That map reflected the previous valid state because the concurrent new reservation had failed.

These are single-account, 50-seat deterministic probes. Recovery-time spread is wide in several versions and sample size is three, so the medians are descriptive and do not rank the architectures. This does not measure connection-pool exhaustion, sustained availability, throughput, service RTO, PG reconciliation or durable-storage loss. MySQL egress delay is a separate cell below. The fixed-duration processed data is [F08 MySQL CSV](../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-network-partition-summary.csv); raw protocol-v4 runs are under [F08 MySQL raw results](../../../experiments/cache-fault-tolerance/raw-results/f08-mysql-network-partition/).

## F08 · MySQL egress delay and Hikari observation

The dedicated MySQL host-veth received a `tc netem delay 100ms` egress qdisc only during each delayed cold burst. This is a configured one-way delay, not a measured 100ms RTT. The RC pool was configured with max 30 connections, minimum idle 5 and a 3-second acquisition timeout. Each run sent 64 simultaneous seat-map GETs for a 50-seat fixture in three cold phases: baseline, delayed and after qdisc removal. A separate V0 pilot is retained but excluded from the primary comparison.

| Version | Runs | Baseline p95 median | Delayed p95 median (range) | Recovered p95 median | Delayed DB rows read | Sampled Hikari pending max | Acquisition timeouts | Requests |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| V0 | 3/3 | 187.7 ms | 969.1 ms (848.9–1,276.0) | 168.8 ms | 3,200 | median 32 (9–39) | 0/3 | 64/64 each |
| V1 | 3/3 | 170.4 ms | 363.0 ms (258.4–465.4) | 170.3 ms | 50 | 0/3 | 0/3 | 64/64 each |
| V2 | 3/3 | 207.5 ms | 424.3 ms (380.5–472.9) | 173.9 ms | 50 | 0/3 | 0/3 | 64/64 each |
| V3 | 3/3 | 205.0 ms | 490.6 ms (475.7–598.6) | 186.9 ms | 50 | 0/3 | 0/3 | 64/64 each |
| V4 | 3/3 | 220.6 ms | 484.1 ms (466.5–644.4) | 207.6 ms | 50 | 0/3 | 0/3 | 64/64 each |

All 15 primary runs returned 64 valid maps, kept all 50 DB seats `AVAILABLE`, ended with zero projection jobs, and restored MySQL veth `noqueue`. In V0 the median paired p95 increase from baseline to delayed was 781.4ms and sampled Hikari `pending` was nonzero in all three runs. V1–V4 each read 50 InnoDB rows across the 64 cold GETs and had no pending value in the sampled gauges. No connection-acquisition timeout occurred.

The Hikari scrape interval was 150ms, so short active/pending peaks can be missed; the table gives sampled maxima, not a guaranteed upper bound. This is a low-volume read-path sensitivity observation. It does not cause or clear the pool-exhaustion gate, and the p95 values are not a general performance ranking: no booking/payment writes, 1,000-seat map, 1,500-user load, bidirectional delay, acquisition timeout, physical I/O attribution, or SLO were included. See the [processed CSV](../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv), [runner](../../../experiments/cache-fault-tolerance/scripts/run-f08-mysql-latency-pool.sh), and [raw results](../../../experiments/cache-fault-tolerance/raw-results/f08-mysql-latency-pool/).

### Adaptive stress follow-up: 200 cold GETs and 1000ms one-way delay

The 64-GET cell showed sampled V0 pool wait without acquisition timeouts. A separate V0 pilot increased concurrency to 200 and delay to 1000ms; it reproduced acquisition timeouts, so V0–V4 RC were then each run three primary repeats at the same setting. Each disposable fixture had 50 AVAILABLE seats; Hikari max was 30, minimum idle 5, acquisition timeout 3000ms, and the seat-map TTL was 2 seconds. The delay was applied only to egress on MySQL's dedicated host-veth; this is not a measured RTT.

| Version | Valid delayed responses across 3 runs | Other delayed outcomes | Delayed p95 median (range) | Sampled pending max | Hikari timeout-counter delta | Delayed rows-read | Recovery p95 median; valid reads |
|---|---|---|---:|---|---|---:|---|
| V0 | 29, 36, 41 / 200 | HTTP 503: 171, 164, 159 | 3,511.1 ms (3,480.0–3,688.0) | 192, 183, 178 | 172, 165, 159 | 1,450–2,050 | 437.2 ms; 200/200 each |
| V1 | 200/200 in each run | None | 3,395.1 ms (3,330.7–3,567.1) | 0, 0, 0 | 0, 0, 0 | 100 each | 397.3 ms; 200/200 each |
| V2 | 200/200 in each run | None | 3,440.4 ms (3,309.7–3,479.3) | 0, 0, 0 | 0, 0, 0 | 100 each | 404.7 ms; 200/200 each |
| V3 | 29/200 in each run | Client read timeout at 60s: 171 each | 60,216.4 ms (60,202.3–60,224.5) | 0, 0, 0 | 0, 0, 0 | 1,450–1,500 | 1,179.7 ms; 200/200 each |
| V4 | 29, 29, 28 / 200 | Client read timeout at 60s: 171, 171, 172 | 60,213.4 ms (60,191.7–60,225.8) | 2, 0, 0 | 0, 0, 0 | 1,400–1,500 | 1,372.0 ms; 200/200 each |

The three measurements above are median/range of run-level p95. In all 15 runs MySQL remained alive, the DB fixture remained 50/50 AVAILABLE, the projection queue was empty, and the injected qdisc was removed; after removing delay every recovery burst returned 200/200 valid maps. These are cleanup and data-safety gates, separate from delayed-stage availability. V0's HTTP 503 outcomes and Hikari timeout deltas indicate connection-acquisition failure in this bounded workload. V1/V2 returned all maps without sampled pending or acquisition timeouts. V3/V4 did not record Hikari acquisition timeout, but most client calls did not receive an HTTP response within the probe's 60-second read timeout. That is an availability failure even though the database and fixture recovered. The probe does not establish that server-side work was cancelled when a client timed out.

The observed V3/V4 behavior is consistent with their code path: a cold map load reads physical seat rows and overlays active reservation-ledger state before filling the cache, while the same-time cold miss path is synchronized. With a 2-second TTL and a 1-second one-way DB egress delay, those queries can exceed the cache-fill lifetime, causing further serialized cold loads. The 1,400–1,500 rows-read across the burst is consistent with roughly 28–30 scans of the 50-seat map. No thread trace or lock-wait timer was collected, so this is a code-backed explanation rather than a directly timed lock proof. See [SeatMapCache](../../../src/main/java/org/example/ticket/seat/cache/SeatMapCache.java) and [SeatWriteBack](../../../src/main/java/org/example/ticket/seat/cache/SeatWriteBack.java).

The corrected V0 pilot is retained separately (26/200 valid, 174 HTTP 503, Hikari timeout delta 175, recovery 200/200) and is not included in the three-run statistics. An earlier pilot stopped before the delayed burst because `tc` rendered `1000ms` as `1s` and the first parser did not normalize units; the qdisc was manually removed and its final state verified. That harness failure is preserved and excluded. The high-stress cell has no booking/payment writes, uses only 50 seats, and does not represent the 1,000-seat/1,500-user workload, bidirectional delay, sustained operation, a production SLO or a full pool sizing study. Hikari gauges remain sampled at 150ms.

## F08 · Queue Redis endpoint partition

The Queue Redis process stayed alive while its sole Compose-network endpoint was disconnected for a 40-second target window. V0–V4 RC each passed 3/3 with the same 50-seat fixture. During all 15 partitions, `redis-cli PING` returned PONG inside the isolated container, while queue join, existing-member status, and booking preflight returned HTTP 503. The outage idempotency key and target seat remained absent/`AVAILABLE`; an existing `PENDING_PAYMENT` booking and admitted permit survived. After reconnect, the previous permit still reported `admitted`, a new entrant was admitted, retry/replay returned one reservation and seat link, final map matched both `LOCKED` ledger rows, and the projection queue drained.

| Version | Runs | Partition command window (median) | PING while detached | 503 join/status/preflight | No outage DB write | Permit/new entrant/book-map recovery |
|---|---:|---:|---:|---:|---:|---:|
| V0 | 3/3 | 40.031 s | 3/3 | 3/3 | 3/3 | 3/3 |
| V1 | 3/3 | 40.033 s | 3/3 | 3/3 | 3/3 | 3/3 |
| V2 | 3/3 | 40.033 s | 3/3 | 3/3 | 3/3 | 3/3 |
| V3 | 3/3 | 40.033 s | 3/3 | 3/3 | 3/3 | 3/3 |
| V4 | 3/3 | 40.033 s | 3/3 | 3/3 | 3/3 | 3/3 |

The interval is the Docker control-command window, not a wire-measured outage duration. No run exercised Redis data loss, failover, multi-node behavior, sustained availability, DB latency/pool pressure or PG reconciliation. Queue Redis is a shared admission dependency; no cache-mode-specific difference was observed. This does not establish production availability or a service RTO. See the [processed CSV](../../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv) and [raw evidence](../../../experiments/cache-fault-tolerance/raw-results/f08-queue-redis-network-partition/).

## 데이터와 운영 관찰

- Queue Redis와 seat Redis가 분리되어 있어 seat Redis 중단 중에도 Queue Redis `PING`이 성공했다.
- MySQL business ledger가 예약 권한을 보유했다. V3/V4 display path는 Redis 장애 중에도 MySQL ledger를 사용했다.
- V1/V2는 Redis read fallback에서 physical MySQL seat status를 반환했다.
- measured startup/readiness time은 해당 container가 PING/health 응답을 시작하기까지의 관측값이다. 앱 전체 RTO/SLO가 아니다.
- 세 번 반복한 결정적 단일 요청 probe라 분포, 자원당 성공량, 다중 앱 stampede를 평가할 수 없다.

## F05 · V3/V4 duplicate job replay and ID ordering

V3와 V4 RC에서 각 3회, 정상 projection job 2개에 동일 좌석의 중복 job 2개를 추가해 총 4개를 worker에 전달했다. `created_at` 순서를 job ID 순서와 반대로 바꿨고, repository의 `id ASC` 처리 순서에서 모든 run이 queue 4→0으로 수렴했다. Reservation/payment는 `CONFIRMED`/`APPLIED`, 물리 좌석과 map은 `RESERVED`, payment attempt와 seat link는 각각 1개였다.

이 결과는 중복 projection replay 및 저장 순서 선택에 한정된다. 별도 controlled rollback은 V3/V4 RC 각 3/3에서 job DELETE 직전 trigger로 SQLSTATE 45000 오류를 발생시켰다. 실패 중 seat row는 `AVAILABLE`, jobs는 2, reservation/payment는 `CONFIRMED`/`APPLIED`로 유지됐고, trigger 제거 후 worker retry가 jobs를 0으로 만들고 map을 `RESERVED`로 맞췄다. 이 SQL failure/rollback 경계는 확인했지만, 앱 SIGKILL이나 commit acknowledgement 모호성은 다루지 않았다. job schema가 seat ID만 저장하므로 서로 다른 상태 이벤트의 의미상 순서 역전은 여전히 시험하지 못했다. V4 RR에서 자연 발생한 SQL 1213은 별도 정상 부하 진단이다.

| Version | Runs | Queue 4→0 | Ledger/payment | Physical seat/map | Attempts/links | Verdict |
|---|---:|---:|---|---|---|---|
| V3 Write-Back | 3/3 | 3/3 | `CONFIRMED` / `APPLIED` | `RESERVED` / `RESERVED` | 1 / 1 | PASS for duplicate replay fixture |
| V4 Coalescing | 3/3 | 3/3 | `CONFIRMED` / `APPLIED` | `RESERVED` / `RESERVED` | 1 / 1 | PASS for duplicate replay fixture |

## F03/F04 · V3/V4 app + Redis crash recovery

V3와 V4에서 confirmed reservation/payment와 projection jobs 2건을 commit한 뒤 app과 seat Redis를 SIGKILL하고, Redis를 빈 상태로 재기동한 다음 app worker가 DB job을 재생하도록 했다. 각 아키텍처는 RR와 RC에서 각각 3회 반복했다.

| Version / isolation | Recovered | Before crash | After recovery | API map | fault→reconcile |
|---|---:|---|---|---|---:|
| V3 / RC | 3/3 | CONFIRMED, APPLIED, physical AVAILABLE, jobs 2 | CONFIRMED, APPLIED, attempts 1, physical RESERVED, jobs 0 | RESERVED | 18.588–20.807 s |
| V3 / RR | 3/3 | CONFIRMED, APPLIED, physical AVAILABLE, jobs 2 | CONFIRMED, APPLIED, attempts 1, physical RESERVED, jobs 0 | RESERVED | 18.636–18.756 s |
| V4 / RC | 3/3 | CONFIRMED, APPLIED, physical AVAILABLE, jobs 2 | CONFIRMED, APPLIED, attempts 1, physical RESERVED, jobs 0 | RESERVED | 18.683–20.642 s |
| V4 / RR | 3/3 | CONFIRMED, APPLIED, physical AVAILABLE, jobs 2 | CONFIRMED, APPLIED, attempts 1, physical RESERVED, jobs 0 | RESERVED | 18.618–20.429 s |

측정 시간은 각 run의 SIGKILL timestamp부터 DB snapshot 및 admitted map API 대사까지의 단일 probe다. 이는 RTO target이나 분포가 아니다. MySQL process/volume은 유지했고 Fake PG 승인 원장을 별도로 조회하지 않았다. 실제 PG reconciliation과 worker commit ambiguity는 미검증이다. V4의 normal-load RR deadlock은 이 단일/저경합 recovery probe와 별도로 보고한다.

## F13 · Redis memory policy

V1–V4 RC 각 3회씩, 전용 seat Redis `maxmemory=4 MiB`에 `192×64 KiB`를 썼다. `allkeys-lru`에서는 warm seat-map data key가 TTL 전에 각 3회 모두 축출됐고, `noeviction`에서는 SET 오류 160–162회, eviction 0회가 관측됐다. noeviction의 deterministic 1-byte cache miss는 `read_fallback` +1과 DB-backed `LOCKED` map을 만들었다.

| Version | LRU evictions median (range) | map key evicted | noeviction SET errors (range) | ledger/physical/map after recovery | immediate stale |
|---|---:|---:|---:|---|---:|
| V1 | 161 (161–162) | 3/3 | 160 (160–160) | `PENDING_PAYMENT` / `LOCKED` / `LOCKED` | 0/3 |
| V2 | 163 (161–163) | 3/3 | 160–162 | `PENDING_PAYMENT` / `LOCKED` / `LOCKED` | 0/3 |
| V3 | 164 (162–164) | 3/3 | 160–162 | `PENDING_PAYMENT` / `LOCKED` / `LOCKED`; jobs 0 | 0/3 |
| V4 | 164 (162–164) | 3/3 | 160–162 | `PENDING_PAYMENT` / `LOCKED` / `LOCKED`; jobs 0 | 0/3 |

24/24 qualified runs passed the bounded ledger/map gates. No immediate stale map was observed. The noeviction follow-up deliberately lowered maxmemory to 1 byte and removed only the fixture's map/generation keys to test miss fallback; it is not a proposed setting. This is 30-seat Redis dataset pressure, not host OOM, high-concurrency traffic, or resource-per-booking attribution. The initial profile-selection error happened before injection and is preserved as inconclusive.

## F10 · durable test-provider approval followed by app SIGKILL

V0–V4 RC에서 primary 각 3회 실행했다. PortOne-shaped test provider는 `PAID` 상태, transaction ID와 금액을 named volume에 동기화해 저장했다. 첫 조회를 provider에서 막고 `lookup_blocked` 및 DB baseline을 확인한 다음, label 확인된 app container만 SIGKILL했다. 모든 15회에서 첫 verify 요청은 app upstream 종료로 HTTP 502를 받았고, app 종료 직후 DB는 `READY` / `PENDING_PAYMENT` / `LOCKED`를 유지했으며 provider는 계속 `PAID`였다. 재기동 후 verify retry가 provider transaction을 다시 조회해 결제·예약·좌석을 확정했다.

| Version | Runs | DB after kill | After recovery | Attempt / outbox / jobs | Map | App restart→health median (range) |
|---|---:|---|---|---|---|---:|
| V0 | 3/3 | READY / PENDING_PAYMENT / LOCKED | APPLIED / CONFIRMED / RESERVED | 1 / 1 / 0 | RESERVED | 16.691 s (15.746–16.795) |
| V1 | 3/3 | READY / PENDING_PAYMENT / LOCKED | APPLIED / CONFIRMED / RESERVED | 1 / 1 / 0 | RESERVED | 15.774 s (15.770–15.845) |
| V2 | 3/3 | READY / PENDING_PAYMENT / LOCKED | APPLIED / CONFIRMED / RESERVED | 1 / 1 / 0 | RESERVED | 15.738 s (15.722–16.714) |
| V3 | 3/3 | READY / PENDING_PAYMENT / LOCKED | APPLIED / CONFIRMED / RESERVED | 1 / 1 / 0 | RESERVED | 15.851 s (15.700–16.714) |
| V4 | 3/3 | READY / PENDING_PAYMENT / LOCKED | APPLIED / CONFIRMED / RESERVED | 1 / 1 / 0 | RESERVED | 15.826 s (15.680–16.813) |

All nine scripted assertions passed in each primary run; a separate V0 pilot also passed and is excluded from the 15-run matrix. The measured interval is from `docker start` request to Nginx health `UP`, not a declared service RTO. The app was killed before its first provider response reached application code. This does not establish behavior with a real PG, provider storage loss, MySQL volume loss, or crash after receiving `PAID` but before local DB commit. Outbox relay was disabled for the fault cell, but transactional outbox writing stayed enabled and one confirmation row was asserted. [Processed CSV](../../../experiments/cache-fault-tolerance/processed-results/f10-payment-reconciliation-summary.csv) · [Raw results](../../../experiments/cache-fault-tolerance/raw-results/f10-payment-reconciliation/).

## F11 · post-commit callback failure with stale map

V1–V4 RC each passed three primary runs. The probe warmed an `AVAILABLE` map, denied `EVAL`/`EVALSHA` for the dedicated seat Redis, then committed a booking. Every version returned a stale `AVAILABLE` map shortly afterward; the competing account's reservation attempt returned 409 `SEAT_UNAVAILABLE`. The cache TTL was deliberately set to 20 seconds. After expiry, each map read converged to `LOCKED`; the single active reservation/link remained, and V3/V4 projection queues drained to zero.

| Version | Runs | Callback failure | Stale map | Competing booking | After TTL | Assertions |
|---|---:|---|---|---|---|---:|
| V1 Cache-Aside | 3/3 | `invalidate_failure` | `AVAILABLE` | 409 `SEAT_UNAVAILABLE` | `LOCKED` | 11/11 each |
| V2 Write-Through | 3/3 | `write_through_failure` | `AVAILABLE` | 409 `SEAT_UNAVAILABLE` | `LOCKED` | 11/11 each |
| V3 Write-Back | 3/3 | `invalidate_failure` | `AVAILABLE` | 409 `SEAT_UNAVAILABLE` | `LOCKED` | 11/11 each |
| V4 Coalescing | 3/3 | `invalidate_failure` | `AVAILABLE` | 409 `SEAT_UNAVAILABLE` | `LOCKED` | 11/11 each |

All 12 primary runs passed. This confirms DB-ledger booking protection in the tested one-seat case while the display map is stale; it does not mean the display was consistent during the TTL. The failure injection is a Lua permission error with Redis/app alive, not Redis process/network loss, lost command acknowledgement, normal 2-second TTL, or a multi-instance stale-fill race. [F11 CSV](../../../experiments/cache-fault-tolerance/processed-results/f11-cache-invalidation-failure-summary.csv) · [raw runs](../../../experiments/cache-fault-tolerance/raw-results/f11-cache-invalidation-failure/).

## F12 · delayed duplicate transition-job replay

V3/V4 RC each passed three runs. The probe used the expiration scheduler to release a disposable hold, re-held the same seat, and confirmed payment through the FAKE gateway. Four durable jobs represented `LOCKED → AVAILABLE → LOCKED → RESERVED`; four duplicate ID-only jobs were then added, and `created_at` was reversed relative to ascending job IDs. After app recreation, the worker drained one row per batch and the probe sampled physical state after each commit.

| Version | Runs | Jobs before → replayed | Restart request → empty median (range) | First completion → empty median (range) | Final ledger/payment/seat/map/jobs | Gates |
|---|---:|---:|---:|---:|---|---:|
| V3 Write-Back | 3/3 | 4 → 8 | 23.540 s (23.110–23.789) | 3.581 s (3.546–3.587) | EXPIRED / CONFIRMED+APPLIED / RESERVED / RESERVED / 0 | 5/5 each |
| V4 Coalescing | 3/3 | 4 → 8 | 23.950 s (23.832–24.023) | 3.762 s (3.621–3.814) | EXPIRED / CONFIRMED+APPLIED / RESERVED / RESERVED / 0 | 5/5 each |

All six runs ended with one active reservation and seat link, one verified attempt, one confirmation outbox row, a `RESERVED` physical seat and public map, and zero pending jobs. The restart-request interval includes app recreation/startup; first-completion to empty describes the observed drain. Neither is API latency, throughput or an agreed RTO. The current job schema carries only seat IDs; these runs show replay against the latest ledger, not stale status/version payload rejection. Concurrent workers, RR, SIGKILL during batch, uncertain commit and durable DB loss remain untested. [F12 CSV](../../../experiments/cache-fault-tolerance/processed-results/f12-writeback-transition-order-summary.csv) · [raw runs](../../../experiments/cache-fault-tolerance/raw-results/f12-writeback-transition-order/).

## 판정

F01-Q는 V0–V4 RC에서 각각 3/3 통과했다. Queue Redis 중단 중 신규 join은 HTTP 503, admitted booking API는 Nginx auth_request HTTP 500을 받았고 DB에는 idempotency/reservation/seat write가 없었다. Redis 재기동 뒤 기존 admission permit은 계속 유효했고 신규 join과 same-key retry/replay가 성공해 DB/map `PENDING_PAYMENT`/`LOCKED`로 대사됐다. Redis restart→PING은 1.076–1.200초였으며 앱 RTO는 아니다.

F02는 V0–V4 RC에서 각각 3/3 통과했다. Relay가 upstream HTTP 200 응답을 읽고 폐기했으며, DB에는 reservation/seat link 한 건만 남고 같은 키 replay 두 번 모두 기존 reservation ID를 반환했다. V3/V4 pending projection job도 0으로 drain됐다.

현재까지의 fault cells만으로 V0–V4 최종 순위를 매기지 않는다. F01은 V1–V4, F01-Q/F02/F07/F10과 F08 MySQL·Queue Redis endpoint partition은 V0–V4 각 3/3, F03/F04는 V3/V4 RR·RC 각각 3/3 통과했다. F11은 V1–V4 RC 12/12, F12는 V3/V4 RC 6/6 bounded gates를 통과했다. F13은 지정한 memory-pressure 조건에서 24/24 통과했지만 host OOM이나 workload-scale resource impact는 남아 있다. F08 MySQL stress에서는 V0의 pool-acquisition 503과 V3/V4의 client 응답 timeout이 재현됐고 V1/V2는 이 read-only cell에서 200/200을 반환했다. 이 차이는 단일 50-seat, 1초 one-way delay 조건에 한정된다. F10은 test provider의 제한된 pre-response crash 경계를 통과했으나 real PG, response-received/DB-commit 경계, booking write, storage durability, multi-instance stale-fill, payload-bearing worker ordering/concurrency, V4 RR deadlock과 workload-scale cold-cache stampede는 남아 있다. Final selection: `HOLD`.

## F07 · V0–V4 MySQL SIGKILL/restart

각 mode에서 MySQL을 SIGKILL하기 전에 기존 `PENDING_PAYMENT` reservation을 commit했다. 장애 중 새 `/pre-reserve` 요청은 endpoint까지 도달했고 모든 RC 반복에서 HTTP 503을 받았다. MySQL container restart 뒤 기존 hold가 보존됐으며, outage request의 같은 idempotency key 재시도와 replay가 동일 reservation ID로 수렴했다.

| Version | Repetitions | outage request | MySQL SQL ready after restart | Existing hold | Same-key retry / replay | Write-back queue |
|---|---:|---|---:|---|---|---|
| V0 | 3/3 | 503 3/3 | 3.728–4.825 s | preserved 3/3 | one reservation 3/3 | N/A |
| V1 | 3/3 | 503 3/3 | 3.715–3.796 s | preserved 3/3 | one reservation 3/3 | N/A |
| V2 | 3/3 | 503 3/3 | 3.685–3.759 s | preserved 3/3 | one reservation 3/3 | N/A |
| V3 | 3/3 | 503 3/3 | 3.692–3.728 s | preserved 3/3 | one reservation 3/3 | drained 3/3 |
| V4 | 3/3 | 503 3/3 | 3.719–3.736 s | preserved 3/3 | one reservation 3/3 | drained 3/3 |

SQL readiness는 MySQL query가 응답할 때까지의 시간이다. 실행은 RC, retained MySQL volume, 단일 low-volume fixture였다. 이는 MySQL network delay/pool exhaustion, RR, volume loss, confirmed payment 또는 PG reconciliation의 증거가 아니다.

## F02 · V0–V4 response loss after successful commit

각 버전 RC 3회에서 client는 응답을 읽지 않았고, 전용 relay는 upstream HTTP 200 (214–215 bytes)을 받은 뒤 client로 전달하지 않았다. DB에는 `SUCCEEDED` idempotency row 1개, `PENDING_PAYMENT` reservation 1개와 `LOCKED` seat link 1개가 남았다. 같은 키로 두 번 replay한 요청 모두 원래 reservation ID를 반환했고 map은 `LOCKED`였다. V3/V4 jobs는 모두 0으로 drain됐다.

이 셀은 app process crash를 주입하지 않았다. 직접 client disconnect 방식의 초기 파일럿은 Nginx 499와 DB claim 미생성으로 끝나 qualified matrix에서 제외했다. Relay 기반 15개 run만 판정에 포함했다.

## F01-Q · Queue Redis outage and recovery

| Version | Recovered runs | New join during outage | Admitted booking request | DB writes during outage | Existing permit after restart | Recovered booking/map |
|---|---:|---|---|---|---|---|
| V0 | 3/3 | HTTP 503 | Nginx auth HTTP 500 | none, 3/3 | admitted, 3/3 | same reservation ID, `LOCKED`, 3/3 |
| V1 | 3/3 | HTTP 503 | Nginx auth HTTP 500 | none, 3/3 | admitted, 3/3 | same reservation ID, `LOCKED`, 3/3 |
| V2 | 3/3 | HTTP 503 | Nginx auth HTTP 500 | none, 3/3 | admitted, 3/3 | same reservation ID, `LOCKED`, 3/3 |
| V3 | 3/3 | HTTP 503 | Nginx auth HTTP 500 | none, 3/3 | admitted, 3/3 | same reservation ID, `LOCKED`, jobs 0, 3/3 |
| V4 | 3/3 | HTTP 503 | Nginx auth HTTP 500 | none, 3/3 | admitted, 3/3 | same reservation ID, `LOCKED`, jobs 0, 3/3 |

Queue Redis process restart returned PING in 1.076–1.200 s. AOF and data volume were kept, so this does not test queue-state loss or full Redis restoration. The initial V0 gate misconfiguration and partial-fixture 403 are retained separately and excluded.

## 원자료

- [V1 runs](../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v1/)
- [V2 runs](../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v2/)
- [V3 runs](../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v3/)
- [V4 runs](../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v4/)
- [P3 procedure and evidence summary](../experiments/P3_Fault_Injection_Exec.md)
- [F02 processed rows](../../../experiments/cache-fault-tolerance/processed-results/f02-response-loss-summary.csv)
- [F02 raw runs](../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/)
- [F01-Q processed rows](../../../experiments/cache-fault-tolerance/processed-results/f01q-queue-redis-summary.csv)
- [F01-Q raw runs](../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/)
- [F08 processed rows](../../../experiments/cache-fault-tolerance/processed-results/f08-seat-redis-partition-summary.csv)
- [F08 raw runs](../../../experiments/cache-fault-tolerance/raw-results/f08-seat-redis-partition/)
- [F05 processed rows](../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-job-order-summary.csv)
- [F05 raw runs](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-job-order/)
