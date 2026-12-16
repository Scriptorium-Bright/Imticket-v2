# Phase 3 Exec · Fault Injection

## 상태

F01 seat Redis outage/restart는 V1–V4에서 각 3회, F01-Q/F02/F07은 V0–V4 RC에서 각 3회 완료했다. F03/F04 committed-job recovery와 F05 replay/rollback은 V3/V4에서 RC/RR 또는 RC 각 3회 완료했다. F06/F09/F10/F11/F12/F13도 문서화한 제한 fixture로 완료했다. F08 MySQL/Queue Redis endpoint partition은 V0–V4 RC에서 각 3회 완료했다. F08 MySQL egress-delay는 100ms/64 GET 기본 cell과 1000ms/200 GET stress cell 모두 V0–V4 RC 각 3회 완료했다. Stress cell에서 V0은 Hikari 획득 timeout을, V3/V4는 60초 client 응답 timeout을 반복 관측했다. V1/V2는 200/200 유효 map을 반환했다. 모든 15회에서 DB 좌석/작업 queue, MySQL 생존, qdisc 복구 gate는 통과했고 delay 제거 후 recovery read는 200/200이었다. F10은 독립 영속 상태의 PortOne-shaped test provider를 사용해 V0–V4 RC primary 각 3회에서 앱 SIGKILL 후 승인 재조회와 payment/reservation/seat/outbox 대사를 통과했다. F11은 V1–V4 RC 각 3회에서 DB commit, callback 실패, stale map, 예약 차단, TTL 수렴을 12/12 확인했다. F12는 V3/V4 RC 각 3회에서 만료·재선점·확정 뒤 ID-only job 8개를 지연·중복·timestamp 역순으로 재생해 6/6에서 latest ledger와 projection/map 수렴을 확인했다. 실제 PG 계약, 응답을 받은 뒤 DB commit 전 crash, F05 semantic state-payload ordering, F12 payload-bearing event ordering/concurrent worker, DB volume loss와 sustained booking workload는 남아 있다. V4 RR worker deadlock 증거도 보존했다.

## 진단 실험: V4 RR worker failure

V4 RR 1,000석·1,500명 workload를 진단 목적의 1회씩 총 3회 재실행했다. 이 결과는 P1 성능 비교의 기존 30회에 합산하지 않았다. 테스트 계정·fixture 생성, baseline, 재선택 정책, timeout 조건은 P1 재측정과 동일하게 사용했다. 각 반복을 별도 `run-rerun-1000-1500.sh ... baseline 1` 프로세스로 실행해 앱이 교체된 직후 해당 container log를 저장했다.

| 반복 | workload system failures | worker batch failure counter | SQL error 1213 lines | scheduled task errors | pending after run |
|---:|---:|---:|---:|---:|---:|
| 1 | 347 | 9 | 9 | 9 | 0 |
| 2 | 389 | 7 | 26 | 7 | 0 |
| 3 | 352 | 32 | 34 | 32 | 0 |

모든 workload validation은 통과했고 queue drain은 0.089–0.094초 관측됐다. worker failure가 나도 후속 poll로 작업이 처리되어 최종 queue는 0이었다. 이것은 실패가 발생하지 않았음을 뜻하지 않는다. 개별 앱 예외 stack은 세 회차 모두 `Deadlock found when trying to get lock` / `CannotAcquireLockException`과 `SeatProjectionWorker.drain → findByIdsForUpdate`를 가리켰다.

대표 시점의 MySQL `SHOW ENGINE INNODB STATUS`에서 예약 transaction은 seat id `514323`의 X lock을 보유한 채 `seat_projection_job` INSERT를 기다렸고, worker는 job table lock을 보유한 채 같은 seat row를 기다렸다. InnoDB는 worker transaction을 victim으로 rollback했다. 세 반복에서 deadlock/worker 예외가 재현됐지만 lock graph 원문은 한 시점만 수집했으므로, 전체 경쟁 cycle의 빈도는 SQL log와 batch counter를 각각 그대로 보고한다.

기존 성능 재측정의 RR failure counter는 각 3-run 구간 delta `16/39/50`이었다. 진단 실행에서는 반복마다 앱 container를 재생성해 counter가 reset됐으므로 `9/7/32`와 합산하지 않는다. 계측의 첫 시도는 runner가 app을 재생성한 뒤 이전 container ID를 읽어 로그를 저장하지 못했다. 해당 실패 자료도 원인 판정에 사용하지 않고 보존했으며, container ID를 매 반복마다 다시 얻는 수정 후 재실행했다.

### 원자료

- 보정 진단: [`20261215T122403Z`](../../../experiments/cache-fault-tolerance/raw-results/v4-rr-diagnostic/20261215T122403Z/)
- 이전 계측 누락 run: [`20261215T121314Z`](../../../experiments/cache-fault-tolerance/raw-results/v4-rr-diagnostic/20261215T121314Z/)
- 대표 lock graph: `innodb-status-during-rerun.txt`
- per-run app exception logs: `app-exceptions-run-1.log`~`app-exceptions-run-3.log`
- per-run load outputs: `runner-run-1.log`~`runner-run-3.log`

## F01 · V1 seat Redis outage and rebuild

V1/CACHE_ASIDE에서 50-seat fixture에 한 좌석을 선점하고 seat Redis container를 정지했다. Queue Redis는 별도 container로 계속 응답했다. DB reservation row와 물리 seat 상태를 outage 중과 복구 후 대조했고, Redis 재기동 뒤 API map으로 cache를 다시 채웠다.

| 반복 | run ID | outage map | recovery map | `read_fallback` 증가 | outage read 시간¹ | Redis readiness | DB 상태 before→after | 재생성된 Redis keys |
|---:|---|---|---|---:|---:|---:|---|---:|
| 1 | `20261215T123927Z-run-1` | LOCKED | LOCKED | 1 | 0.251 s | 0.422 s | LOCKED / PENDING_PAYMENT 유지 | 2 |
| 2 | `20261215T123932Z-run-2` | LOCKED | LOCKED | 1 | 0.252 s | 0.405 s | LOCKED / PENDING_PAYMENT 유지 | 2 |
| 3 | `20261215T123935Z-run-3` | LOCKED | LOCKED | 1 | 0.280 s | 0.436 s | LOCKED / PENDING_PAYMENT 유지 | 2 |

각 회차의 Queue Redis `PING`은 PONG, projection job은 0건이었고 세 verdict 모두 통과했다. 시간은 queue admission과 요청을 포함하는 단일 probe elapsed이며 API p95나 RTO SLO로 해석하지 않는다. Redis key 수 2는 map generation/data key가 재생성된 관측값이다. 예약은 결제 대기였으며 이를 확정 판매로 기록하지 않았다. 모든 정상 검증 fixture는 ID 범위로 삭제됐다.

원자료: [`f01-seat-redis/v1`](../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v1/). 최초 실행 시도는 wrapper와 Python probe가 같은 출력 directory를 새로 생성해 충돌했고 fault 주입 전 종료됐다. 해당 preflight-only artifact는 보존했고 결과 반복 수에는 포함하지 않는다.

## F01 · V2 seat Redis outage and rebuild

같은 50-seat single-booking probe를 V2/WRITE_THROUGH에서 3회 실행했다. DB commit 뒤 seat Redis를 stop하고 outage map과 Redis restart 뒤 cold-cache map을 비교했다. 각 회차에서 Queue Redis는 PONG, projection job은 0건, DB physical seat/reservation은 `LOCKED` / `PENDING_PAYMENT`로 유지됐다. 세 verdict 모두 통과했다.

| 반복 | run ID | outage map | recovery map | `read_fallback` 증가 | outage read 시간¹ | Redis readiness | 재생성된 Redis keys |
|---:|---|---|---|---:|---:|---:|---:|
| 1 | `20261215T124234Z-run-1` | LOCKED | LOCKED | 1 | 0.261 s | 0.411 s | 2 |
| 2 | `20261215T124238Z-run-2` | LOCKED | LOCKED | 1 | 0.250 s | 0.412 s | 2 |
| 3 | `20261215T124242Z-run-3` | LOCKED | LOCKED | 1 | 0.291 s | 0.407 s | 2 |

V2 `write_through_updated` counter는 booking 이후 각 회차 한 번 증가했다. 단일 probe 시간은 순수 API latency나 SLO가 아니다. fixture는 DB 대사 후 삭제했다.

원자료: [`f01-seat-redis/v2`](../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v2/).

## F01 · V3 seat Redis outage and rebuild

V3/WRITE_BACK의 같은 probe를 3회 실행했다. Redis outage 동안 `SeatWriteBack.display`는 MySQL reservation ledger를 읽어 `LOCKED`를 반환했고 Queue Redis는 계속 응답했다. V3는 물리 `seat_status` projection을 비동기로 처리하므로 fixture booking 직후 첫 DB snapshot에서는 queue drain timing에 따른 차이가 한 번 있었다.

| 반복 | run ID | DB before (physical / pending jobs) | outage map | outage DB (physical / pending jobs) | recovery map | `read_fallback` 증가 | outage read¹ / Redis readiness |
|---:|---|---|---|---|---|---:|---:|
| 1 | `20261215T124516Z-run-1` | LOCKED / 0 | LOCKED | LOCKED / 0 | LOCKED | 1 | 0.415 s / 0.410 s |
| 2 | `20261215T124521Z-run-2` | AVAILABLE / 1 | LOCKED | LOCKED / 0 | LOCKED | 1 | 0.408 s / 0.419 s |
| 3 | `20261215T124525Z-run-3` | LOCKED / 0 | LOCKED | LOCKED / 0 | LOCKED | 1 | 0.399 s / 0.400 s |

세 회차 모두 reservation `PENDING_PAYMENT`가 보존되고, 복구 후 map/ledger가 일치했으며 최종 projection queue는 0이었다. 2회차에서는 seat Redis가 내려가 있는 동안 DB worker가 pending projection을 적용했고, physical status가 AVAILABLE→LOCKED, pending jobs가 1→0으로 바뀌었다. 이는 DB worker가 seat Redis와 독립임을 관측한 결과다. 앱 crash 이전의 committed-job durability를 시험한 것은 아니며, 그 경계는 F03/F04에서 별도로 수행해야 한다.

원자료: [`f01-seat-redis/v3`](../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v3/).

## F01 · V4 seat Redis outage and rebuild

V4/COALESCING에서 3회 실행했다. outage와 restart 뒤 API map은 모두 `LOCKED`였고 reservation ledger는 `PENDING_PAYMENT`, physical seat projection은 `LOCKED`로 유지됐다. Queue Redis는 계속 PONG, job queue는 최종 0이었다.

| 반복 | run ID | outage map | recovery map | `read_fallback` 증가 | `filled` 증가 | outage read¹ / Redis readiness | DB 상태 before→after | keys at post-probe snapshot |
|---:|---|---|---|---:|---:|---:|---|---:|
| 1 | `20261215T124735Z-run-1` | LOCKED | LOCKED | 2 | 1 | 0.414 s / 0.389 s | LOCKED / PENDING_PAYMENT 유지 | 0 |
| 2 | `20261215T124740Z-run-2` | LOCKED | LOCKED | 2 | 1 | 0.411 s / 0.413 s | LOCKED / PENDING_PAYMENT 유지 | 0 |
| 3 | `20261215T124744Z-run-3` | LOCKED | LOCKED | 1 | 2 | 0.416 s / 0.406 s | LOCKED / PENDING_PAYMENT 유지 | 2 |

세 결과 verdict는 모두 통과했고 fixture는 대사 후 삭제했다. key count는 recovery map 요청 직후가 아니라 후속 projection/DB snapshot을 마친 뒤 샘플링됐다. V4 data key TTL이 2초이므로 두 회차에서 snapshot 시점에 keys가 0인 사실은 cache fill 실패를 뜻하지 않는다. 해당 회차의 recovery map은 성공했고 `filled` counter가 증가했다. 본 probe는 cache hit 지속시간을 측정하지 않았다.

원자료: [`f01-seat-redis/v4`](../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v4/).

## F03/F04 · V3 RC app + seat Redis SIGKILL 이후 committed job recovery

각 회차는 worker poll delay 10분으로 reservation·payment를 먼저 commit해 `seat_projection_job` 2건을 남겼다. snapshot은 payment `APPLIED`, reservation `CONFIRMED`, physical seat `AVAILABLE`, attempts 1이었다. API fixture 작업이 끝난 뒤 앱과 seat Redis에 동시에 SIGKILL을 보냈다. seat Redis를 다시 시작했을 때 DB 기반 업무 원장/job은 남아 있고 Redis `DBSIZE`는 0이었다. 앱을 poll 100ms로 재기동한 후 worker가 job을 적용하고 API map을 다시 만들었다.

| 반복 | run ID | pre-crash (reservation/payment/physical/jobs) | Redis after start | post-recovery | API map | fault→DB/map reconcile |
|---:|---|---|---:|---|---|---:|
| 1 | `20261215T125505Z-run-1` | CONFIRMED / APPLIED / AVAILABLE / 2 | 0 keys | CONFIRMED / APPLIED / RESERVED / 0 jobs / attempts 1 | RESERVED | 18.588 s |
| 2 | `20261215T125550Z-run-2` | CONFIRMED / APPLIED / AVAILABLE / 2 | 0 keys | CONFIRMED / APPLIED / RESERVED / 0 jobs / attempts 1 | RESERVED | 19.935 s |
| 3 | `20261215T125639Z-run-3` | CONFIRMED / APPLIED / AVAILABLE / 2 | 0 keys | CONFIRMED / APPLIED / RESERVED / 0 jobs / attempts 1 | RESERVED | 20.807 s |

세 회차 모두 관측한 business row·payment attempt가 보존됐고, pending job은 DB worker가 적용해 삭제했다. 중복 payment attempt는 관측되지 않았다. 시간은 SIGKILL 전 timestamp부터 app+Redis 재기동 뒤 DB snapshot과 admitted API map을 확인하기까지다. OCI 서비스 전체 RTO가 아니며 절대 SLO도 없다. Fake PG 원장의 독립 API 대사는 수집하지 않았으므로 이 결과를 실제 PG reconciliation 증거로 확장하지 않는다. 시험 fixture는 대사 완료 후 삭제했고 account credentials/token 파일은 artifact에서 제거했다.

원자료: [`f03-writeback-recovery/v3/RC`](../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v3/RC/). 이 run은 V3/RC에서 F03 app crash + Redis loss와 F04 worker projection 이전 crash 경계를 함께 검증한다.

## F03/F04 · V4 RC app + seat Redis SIGKILL 이후 committed job recovery

같은 50-seat recovery fixture를 V4/COALESCING + RC에서 3회 수행했다. poll delay 10분 동안 결제 완료 reservation과 projection intent를 DB에 commit해 job 2건을 만든 뒤 앱과 seat Redis에 SIGKILL을 보냈다. Redis 재기동 후 `DBSIZE=0`을 확인하고 app을 100ms poll로 재기동했다.

| 반복 | run ID | pre-crash (reservation/payment/physical/jobs) | post-recovery (reservation/payment/physical/jobs/attempts) | API map | fault→DB/map reconcile |
|---:|---|---|---|---|---:|
| 1 | `20261215T130126Z-run-1` | CONFIRMED / APPLIED / AVAILABLE / 2 | CONFIRMED / APPLIED / RESERVED / 0 / 1 | RESERVED | 18.683 s |
| 2 | `20261215T130211Z-run-2` | CONFIRMED / APPLIED / AVAILABLE / 2 | CONFIRMED / APPLIED / RESERVED / 0 / 1 | RESERVED | 18.949 s |
| 3 | `20261215T130257Z-run-3` | CONFIRMED / APPLIED / AVAILABLE / 2 | CONFIRMED / APPLIED / RESERVED / 0 / 1 | RESERVED | 20.642 s |

세 회차에서 DB reservation/payment/attempt는 유지되고, worker가 DB job을 적용해 좌석 projection과 API map을 `RESERVED`로 맞췄다. 중복 attempt는 관측되지 않았다. `fault→reconcile`은 SIGKILL timestamp부터 app restart 뒤 DB snapshot과 map API 확인까지의 한 번의 probe이며 서비스 RTO/SLO가 아니다. Fake PG 외부 기록의 별도 대사는 하지 않았고, MySQL process/volume 장애도 주입하지 않았다. 각 fixture는 대사 후 정리했다.

원자료: [`f03-writeback-recovery/v4/RC`](../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v4/RC/).

## F03/F04 · V3/V4 RR isolation recovery

같은 crash boundary를 두 전략에서 RR 격리수준으로 각각 3회 반복했다. 각 run은 reservation/payment와 projection job 2건을 commit한 뒤 app+seat Redis를 SIGKILL, Redis를 empty state로 재시작, app worker를 재기동했다.

| Version / repeat | run IDs | pre-crash (CONFIRMED/APPLIED/AVAILABLE/jobs) | post-recovery (CONFIRMED/APPLIED/RESERVED/jobs/attempts) | API map | fault→reconcile |
|---|---|---|---|---|---:|
| V3 / RR | `20261215T130625Z-run-1`, `130715Z-run-2`, `130801Z-run-3` | 3/3: CONFIRMED / APPLIED / AVAILABLE / 2 | 3/3: CONFIRMED / APPLIED / RESERVED / 0 / 1 | RESERVED 3/3 | 18.636–18.756 s |
| V4 / RR | `20261215T130908Z-run-1`, `130953Z-run-2`, `131039Z-run-3` | 3/3: CONFIRMED / APPLIED / AVAILABLE / 2 | 3/3: CONFIRMED / APPLIED / RESERVED / 0 / 1 | RESERVED 3/3 | 18.618–20.429 s |

두 버전 모두 이 결정적 복구 probe에서 3/3 DB·map 대사를 통과했다. V4 RR의 20.429초는 관측값 그대로 기록한다. 이것은 2-job 저경합 복구이며 1,000-seat/1,500-user RR 성능 실험에서 재현된 V4 worker deadlock을 덮거나 대표하지 않는다. MySQL process/volume은 유지했고 독립 Fake PG 조회는 하지 않았다.

원자료: [V3 RR](../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v3/RR/) · [V4 RR](../../../experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/v4/RR/).

## 실험 환경과 영향 범위

2026-12-15 OCI host는 4 vCPU, aarch64, 24,555,976 kB RAM, swap 0이다. 실행 중 다른 Compose project는 없었다. V4 diagnostic 이전 `seat_projection_job`은 0건이었다. 전용 project `imticket-seat-cache`만 사용했고, 기존 30개 P1 raw 결과는 수정하지 않았다.

환경 상세: [OCI preflight snapshot](../experiment-environment.md). 별도 seat Redis는 AOF/RDB 저장이 비활성이고 maxmemory 128 MiB, allkeys-lru다. Queue Redis와 MySQL volume은 fault 대상에 포함하지 않았다.

## F07 · V0–V4 RC MySQL SIGKILL/restart

각 mode를 50-seat disposable fixture에서 3회 실행했다. 매 run은 첫 좌석의 `PENDING_PAYMENT` booking을 MySQL에 commit하고, 두 번째 좌석의 reservation endpoint 요청 중 전용 MySQL container에 SIGKILL을 보냈다. DB 복구 뒤 기존 hold를 대사하고 같은 idempotency key로 재요청·replay했다.

| Version | runs | outage request | outage request elapsed | MySQL restart→SQL ready | existing hold after restart | same-key retry/replay | write-back jobs | verdict |
|---|---:|---|---:|---:|---|---|---|---|
| V0 | 3/3 | HTTP 503, 3/3 | 0.067–3.020 s | 3.728–4.825 s | `PENDING_PAYMENT` / `LOCKED`, 3/3 | same reservation ID, 1 idempotency row + 1 seat link, 3/3 | N/A | PASS |
| V1 | 3/3 | HTTP 503, 3/3 | 0.029–3.027 s | 3.715–3.796 s | `PENDING_PAYMENT` / `LOCKED`, 3/3 | same reservation ID, 1 row + 1 link, 3/3 | N/A | PASS |
| V2 | 3/3 | HTTP 503, 3/3 | 0.066–3.022 s | 3.685–3.759 s | `PENDING_PAYMENT` / `LOCKED`, 3/3 | same reservation ID, 1 row + 1 link, 3/3 | N/A | PASS |
| V3 | 3/3 | HTTP 503, 3/3 | 3.021–3.028 s | 3.692–3.728 s | `PENDING_PAYMENT` / `LOCKED`, 3/3 | same reservation ID, 1 row + 1 link, 3/3 | 0 after reconciliation, 3/3 | PASS |
| V4 | 3/3 | HTTP 503, 3/3 | 3.023–3.027 s | 3.719–3.736 s | `PENDING_PAYMENT` / `LOCKED`, 3/3 | same reservation ID, 1 row + 1 link, 3/3 | 0 after reconciliation, 3/3 | PASS |

모든 outage 요청은 queue admission을 거쳐 reservation endpoint까지 도달했고 HTTP 503으로 실패했다. MySQL process만 SIGKILL했고 Compose volume은 유지했다. Restart→SQL ready는 DB query 응답 시점이고 app 전체 RTO가 아니다. V3/V4 worker job도 DB에서 처리됐으나, 이 probe는 confirmed payment나 PG 승인을 생성·검증하지 않았다. RC만 측정했으며 MySQL network partition은 아래 F08에서 별도 실행했다. Latency injection, Hikari pool exhaustion, volume loss는 미실행이다.

Processed data: [F07 summary CSV](../../../experiments/cache-fault-tolerance/processed-results/f07-mysql-outage-summary.csv). Raw runs: [V0](../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v0/RC/) · [V1](../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v1/RC/) · [V2](../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v2/RC/) · [V3](../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v3/RC/) · [V4](../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v4/RC/).

## 추가한 실행기

- `experiments/cache-fault-tolerance/scripts/run-f01-seat-redis.sh`: V1–V4 전용 seat Redis를 stop/restart하고 정상 map, outage fallback, queue availability, rebuild 및 DB 대사를 각 3회 확인한다.
- `experiments/cache-fault-tolerance/scripts/fault_probe.py`: 50-seat disposable fixture에서 1-seat hold와 API/DB snapshot을 수행한다. 성능 비교 workload가 아닌 단일 결정적 fault probe다.
- `experiments/cache-fault-tolerance/scripts/run-f03-writeback-recovery.sh`: V3/V4의 committed reservation/payment/projection jobs 이후 app+seat Redis SIGKILL, empty Redis, DB job 기반 recovery/map rebuild를 검증한다.
- `experiments/cache-fault-tolerance/scripts/run-f07-mysql-outage.sh`: V0–V4 전용 MySQL 프로세스 SIGKILL/restart, outage 중 예약 거부, 기존 hold 유지 및 복구 후 멱등 키 재시도를 검증한다.
- `experiments/cache-fault-tolerance/scripts/mysql_outage_probe.py`: F07 disposable fixture, API/DB 대사 및 fixture cleanup을 수행한다.
- `experiments/cache-fault-tolerance/scripts/run-f02-response-loss.sh` / `response_loss_probe.py`: upstream HTTP 200 이후 client response drop, same-key replay, DB/map/job 대사를 V0–V4에서 검증한다.
- `experiments/cache-fault-tolerance/scripts/summarize-f02-response-loss.py`: immutable F02 JSON raw records에서 processed CSV를 재생성한다.
- `experiments/cache-fault-tolerance/scripts/run-f01q-queue-redis.sh` / `queue_redis_probe.py`: Queue Redis stop/restart, 신규 join 차단, admitted booking fail-closed, 기존 permit 복구와 예약 대사를 검증한다.
- `experiments/cache-fault-tolerance/scripts/summarize-f01q-queue-redis.py`: F01-Q raw JSON에서 processed CSV를 재생성한다.
- `experiments/cache-fault-tolerance/scripts/run-f08-mysql-partition.sh` / `mysql_network_partition_probe.py`: MySQL endpoint만 40초 분리하고 V0–V4의 queue-admitted DB read recovery, outage booking failure, same-key retry, map/DB/job 대사를 검증한다. Alias 복구는 `finally` guard로 보장한다.
- `experiments/cache-fault-tolerance/scripts/summarize-f08-mysql-network-partition.py`: protocol-v4 고정기간 run JSON 15개에서 F08 MySQL processed CSV를 재생성한다.

F01 runner는 V1과 V2에서 실행해 6개의 fault cell 결과를 추가했다. F01-Q와 F02 runner는 V0–V4 RC 각 3회를 완료했다. F03 recovery runner는 V3/V4의 RR·RC에서 각각 3회를 완료했다. F07 MySQL SIGKILL/restart는 V0–V4 RC에서 각각 3회를 완료했다. 다른 fault controller는 남아 있다.

## 미해결 fault matrix

- F01 Redis outage/restart: V1–V4 각 3/3 통과
- F01-Q Queue Redis stop/restart: V0–V4 RC 각 3/3 통과; 신규 join 503, admitted booking API 500 fail-closed, outage DB change 0, Redis 재기동 1.076–1.200s to PING; 기존 permit 및 신규 join 복구
- F02 응답 유실/idempotency replay: V0–V4 RC 각 3/3 통과; app SIGKILL 및 commit 이전 crash는 미실행
- F03/F04 committed projection job + app/Redis crash: V3/V4 RR·RC 각 3/3 통과
- F05 worker replay/rollback: V3/V4 RC duplicate job replay와 controlled transaction rollback 각각 3/3 통과. timestamp/ID 역전 4 jobs가 drain됐고 ledger/map 대사 성공. SQLSTATE 45000 failure를 seat projection UPDATE 후 job DELETE 경계에서 주입했을 때 physical seat `AVAILABLE`, jobs 2, reservation/payment 원장은 유지됐고 trigger 제거 후 3/3 복구. Semantic old/new status reversal은 job schema에 상태 payload가 없어 미검증
- F06 cold/warm burst: V0–V4 RC에서 50석·64 동시 GET 각 3회 완료. 1,500 VU stampede와 CPU/memory peak는 미검증
- F07 MySQL SIGKILL/restart: V0–V4 RC 각각 3/3 통과; RR, volume loss 미실행. MySQL latency/pool pressure는 별도 F08 low-volume cell 참조
- F08 seat Redis network partition: V1–V4 RC 각 3/3 완료; process PING 유지, map fallback과 reconnect reconciliation 통과
- F08 MySQL network partition: V0–V4 RC 40초 고정 분리 각 3/3; MySQL process 생존, app DB read reconnect 후 15/15 자동 복귀, app restart 0/15. 기존 hold/동일 키 replay/map/job drain gate 15/15 통과
- F08 MySQL egress delay: V0–V4 RC 각 3/3; 100ms/64 cold GET 및 1000ms/200 cold GET. 후속 조건에서 V0 Hikari acquisition timeout/503, V3/V4 60초 client read timeout, V1/V2 200/200 valid map. 15/15 DB seat/job/qdisc safety gates와 delay 제거 후 recovery 200/200 통과
- F08 Queue Redis network partition: V0–V4 RC 40초 target 각 3/3; Queue Redis process PING 15/15 PONG, queue join/status와 예약 preflight 15/15 HTTP 503, outage DB write 0/15, 기존 hold와 active permit 유지, reconnect/new admission/same-key retry/map/job gate 15/15 통과. 고정 target 계측은 Docker command window이며 wire-level outage가 아님
- F09 full seat-cache keyspace loss: V1–V4 RC 각 3/3 완료. `FLUSHDB` 후 DB-backed cache rebuild; MySQL/Redis volume loss는 미실행
- F10 durable provider PAID + app SIGKILL during lookup: V0–V4 RC primary 각 3/3 통과. Response 전 app crash와 recovery verify는 확인; real PG contract 및 app이 PAID response를 받은 뒤 DB commit 전 crash는 미검증
- F11 cache callback failure and stale map: V1–V4 RC each 3/3; 12/12 primary assertion sets passed. Separate V1 pilots: one confirmed behavior with an additive ACL restore, the second verified exact ACL restore. Details below.
- F12 delayed duplicate transition-job replay: V3/V4 RC each 3/3; expiry→re-hold→confirmation produced four jobs, four ID-only duplicates were added, and inverted timestamps were replayed. All six runs passed five gates and converged to the current ledger/map; status-bearing payload order, concurrent workers, batch crash and uncertain commit remain untested.
- F13 Redis maxmemory: `allkeys-lru`는 V1–V4 각 3/3에서 좌석-map key가 TTL 전에 축출되고 DB-backed read가 복구했다. `noeviction`은 각 3/3에서 160–162개 pressure writes를 거부하고 eviction은 0이었다. 1-byte cap의 forced cache miss는 `read_fallback`과 DB `LOCKED` map을 반환했다. 두 정책에서 예약/물리 좌석 원장 유지, map convergence, write-back queue drain은 모두 성공. Immediate stale map은 0/24. 이는 30-seat fixture/단일 좌석 probe이며 host OOM이나 동시 부하 실험이 아니다.

## Gate / 다음 단계

V4 RR 성능 부하 중 worker deadlock은 세 번 재현됐다. V3/V4의 RC와 RR에서 F03/F04를 각각 3회 수행했고 모든 run에서 committed reservation/payment와 2개 projection job이 app+Redis SIGKILL 이후 DB에서 복구되어 physical seat/map `RESERVED`로 대사됐다. F02는 commit/upstream HTTP 200 뒤 client 방향 응답을 폐기하여 15개 run에서 same-key replay가 단일 reservation으로 수렴함을 확인했다. F10은 durable test provider가 승인한 PAID를 유지한 상태에서 app을 lookup 중 SIGKILL하고, 이후 provider 재조회로 15/15 payment attempt·order·reservation·seat·outbox를 대사했다. 이는 응답 전 crash만 검증한다. 실제 PG 계약과 PAID 응답 수신 후 DB commit 전 crash는 남아 있다. F01-Q에서는 Queue Redis 프로세스 중단 시 신규 join과 reservation endpoint가 차단됐고 restart 뒤 permit과 예약이 복구됐다. F08 Queue Redis endpoint partition은 process를 살린 채 격리했으며 같은 fail-closed와 재시도·대사 결과를 15/15 확인했다. F05 중복 job replay와 trigger 기반 rollback/retry를 각 V3/V4에서 3회 수행했고 모두 ledger/seat/map으로 대사했다. 단, job이 좌석 ID만 보유하므로 의미상 이전/최신 상태 이벤트의 순서 역전은 표현할 수 없다. F06은 cold/warm 소규모 burst, F09는 cache keyspace 손실 후 DB 재구축 경계만 확인했다. F11은 Redis Lua command permission 오류를 넣어 post-commit callback을 실패시켰다. 네 캐시 버전 모두 stale `AVAILABLE` map을 반환했으나 두 번째 회원의 실제 예약은 409 `SEAT_UNAVAILABLE`로 막혔고, 20초 TTL 만료 뒤 API map이 `LOCKED`로 수렴했다. 이 결과는 MySQL ledger가 예약 authority인 제한 fixture의 증거이며 2초 기본 TTL이나 multi-instance 경합에 대한 보장은 아니다. F12는 V3/V4에서 실제 만료 scheduler, 재선점과 FAKE 결제확정으로 생성한 네 transition job에 ID-only 중복 네 건을 더하고 timestamp와 ID 순서를 역전했다. six RC runs 모두 최신 ledger, physical seat, map이 `RESERVED`로 수렴하고 pending jobs가 0이었다. 이는 현 job schema에서 최신 ledger를 다시 읽는 replay의 증거이며 payload-bearing stale-event rejection, concurrent worker, batch crash, uncertain commit은 검증하지 않는다. F13에서는 eviction 및 write rejection 이후 모든 버전에서 예약 ledger/좌석/map이 대사됐지만 이는 30석 단일 요청 probe다. F08 MySQL/Queue Redis 40초 endpoint partition과 MySQL 100ms/64 및 1000ms/200 egress cells의 15회 safety gates는 통과했다. 1000ms/200 조건에서는 V0의 Hikari timeout/503과 V3/V4의 60초 client timeout이 드러났고, V1/V2는 모든 read를 처리했다. 남은 주요 경계는 F05/F12 status-bearing semantic order and concurrency, F10 response-received/DB-commit boundary, durable-storage recovery, and booking writes under delay다.

¹ 장애 API 한 번과 Queue admission 시간이 포함되어 순수 handler latency가 아니다.

## F02 · V0–V4 committed response loss and idempotent replay

각 버전에서 RC로 3회 수행했다. 50-seat disposable fixture에서 queue admission 후 client가 예약 요청 body를 보냈고, loopback relay가 요청을 Nginx로 전달했다. Relay는 upstream 응답 전체를 읽어 HTTP 200을 확인한 뒤 client 방향에는 응답을 보내지 않았다. 따라서 이 셀은 성공적으로 commit된 요청의 HTTP 응답 유실을 재현한다. app process는 죽이지 않았다.

| Version | Runs | Upstream HTTP 200 then dropped | DB idempotency/reservation/seat | Same-key replay ×2 | API map | Pending jobs | Verdict |
|---|---:|---|---|---|---|---:|---|
| V0 | 3/3 | 3/3 | 1 row / `PENDING_PAYMENT` / `LOCKED`, 3/3 | original reservation ID both times, 3/3 | `LOCKED`, 3/3 | N/A | PASS |
| V1 | 3/3 | 3/3 | 1 row / `PENDING_PAYMENT` / `LOCKED`, 3/3 | original reservation ID both times, 3/3 | `LOCKED`, 3/3 | N/A | PASS |
| V2 | 3/3 | 3/3 | 1 row / `PENDING_PAYMENT` / `LOCKED`, 3/3 | original reservation ID both times, 3/3 | `LOCKED`, 3/3 | N/A | PASS |
| V3 | 3/3 | 3/3 | 1 row / `PENDING_PAYMENT` / `LOCKED`, 3/3 | original reservation ID both times, 3/3 | `LOCKED`, 3/3 | 0, 3/3 | PASS |
| V4 | 3/3 | 3/3 | 1 row / `PENDING_PAYMENT` / `LOCKED`, 3/3 | original reservation ID both times, 3/3 | `LOCKED`, 3/3 | 0, 3/3 | PASS |

All 15 qualified runs observed exactly one reservation row and one seat link after replay; the client response body was not read. The test does not cover application SIGKILL between DB commit and response serialization, uncertain DB commit, confirmed payment, or external PG reconciliation. The initial direct-disconnect harness diagnostic is preserved but excluded: Nginx logged 499 and no idempotency row appeared, so it did not establish a committed response-loss case. All disposable fixtures were removed after reconciliation; raw artifacts remain preserved.

Reproduction: `bash experiments/cache-fault-tolerance/scripts/run-f02-response-loss.sh <OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> 3 RC`. Processed rows: [F02 CSV](../../../experiments/cache-fault-tolerance/processed-results/f02-response-loss-summary.csv). Raw runs: [V0](../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v0/RC/) · [V1](../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v1/RC/) · [V2](../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v2/RC/) · [V3](../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v3/RC/) · [V4](../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v4/RC/).

## F01-Q · V0–V4 Queue Redis stop/restart

각 버전 RC에서 3회 실행했다. MySQL의 Queue Redis container만 stop했고 Queue API, Nginx, seat Redis, app, MySQL volume은 유지했다. fixture는 50석이었다. Redis를 멈추기 전 첫 계정에 admitted permit을 만들고, 다른 계정은 신규 entrant로 남겼다.

| Version | Runs | New join during outage | Admitted booking API | DB change during outage | Permit after restart | Retry/replay + map | Redis restart→PING | Verdict |
|---|---:|---|---|---|---|---|---:|---|
| V0 | 3/3 | HTTP 503, 3/3 | HTTP 500, 3/3 | 0 booking/seat writes, 3/3 | admitted, 3/3 | same ID; `PENDING_PAYMENT`/`LOCKED`, 3/3 | 1.096–1.200 s | PASS |
| V1 | 3/3 | HTTP 503, 3/3 | HTTP 500, 3/3 | 0 booking/seat writes, 3/3 | admitted, 3/3 | same ID; `PENDING_PAYMENT`/`LOCKED`, 3/3 | 1.076–1.128 s | PASS |
| V2 | 3/3 | HTTP 503, 3/3 | HTTP 500, 3/3 | 0 booking/seat writes, 3/3 | admitted, 3/3 | same ID; `PENDING_PAYMENT`/`LOCKED`, 3/3 | 1.089–1.190 s | PASS |
| V3 | 3/3 | HTTP 503, 3/3 | HTTP 500, 3/3 | 0 booking/seat writes, 3/3 | admitted, 3/3 | same ID; `PENDING_PAYMENT`/`LOCKED`, 3/3; jobs 0 | 1.160–1.173 s | PASS |
| V4 | 3/3 | HTTP 503, 3/3 | HTTP 500, 3/3 | 0 booking/seat writes, 3/3 | admitted, 3/3 | same ID; `PENDING_PAYMENT`/`LOCKED`, 3/3; jobs 0 | 1.110–1.190 s | PASS |

The HTTP 500 is the observed Nginx auth-request behavior when its Queue Redis-backed validator cannot answer; it is fail-closed and the reservation service did not create an idempotency claim. Direct Queue join returned 503 `queue-unavailable`. Queue Redis AOF/volume stayed intact, so this tests process stop/restart, not persistent data loss. Redis restart→PING is not app or queue RTO. The initial V0 attempt returned 403 while fixture setup ran without `K6_QUEUE_ENABLED`; it is preserved as inconclusive and excluded. The corrected run enabled the existing queue gate and completed 3/3.

Processed rows: [F01-Q CSV](../../../experiments/cache-fault-tolerance/processed-results/f01q-queue-redis-summary.csv). Raw runs: [V0](../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v0/RC/) · [V1](../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v1/RC/) · [V2](../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v2/RC/) · [V3](../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v3/RC/) · [V4](../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v4/RC/).

## F06 · V0–V4 cold-cache and warm-cache burst

각 버전 RC에서 3회 수행했다. 각 회차는 50석 fixture와 1개의 admitted test account를 사용했다. F01–F04와 같은 전용 OCI Compose project, MySQL RC, 2초 seat-cache TTL을 사용했다. 좌석 지도 요청은 Nginx auth_request를 통과하도록 두었고, 실험 전용 Nginx seat-map rate를 1,000 r/s로 고정해 64개 동시 요청이 rate limit에 의해 직렬화되지 않도록 했다. 각 run은 동기 barrier로 cold burst 64개 GET, 이어서 warm burst 64개 GET을 보냈다. V1–V4는 fixture 준비 후 seat Redis `FLUSHDB`와 `DBSIZE=0`을 확인했다. V0는 seat cache/seat Redis를 사용하지 않았다.

| Version | Cold p95 median | Warm p95 median | MySQL rows read median cold / warm | Cold cache outcome | Warm cache outcome | 성공 |
|---|---:|---:|---:|---|---|---:|
| V0 | 277.3 ms | 203.9 ms | 3,200 / 3,200 | 해당 없음 | 해당 없음 | 192/192 |
| V1 | 172.2 ms | 184.4 ms | 50 / 0 | miss 1, fill 1, hit 63 | hit 64 | 192/192 |
| V2 | 172.7 ms | 154.1 ms | 50 / 0 | miss 1, fill 1, hit 63 | hit 64 | 192/192 |
| V3 | 215.3 ms | 198.0 ms | 50 / 0 | miss 1, fill 1, hit 63 | hit 64 | 192/192 |
| V4 | 233.6 ms | 212.9 ms | 50 / 0 | miss 1, fill 1, hit 63 | hit 64 | 192/192 |

세 번의 p95 중앙값은 이 50석·64-request probe 내 관측치이며 버전 간 성능 순위를 정하는 부하 결과가 아니다. V3/V4 Redis `keyspace_misses`는 cold 중앙값 77, warm 64였지만 seat-map cache metric은 각각 cold miss 1/fill 1, warm hit 64를 보였다. 그 Redis misses는 `SeatWriteBack.showIntents`의 빈 intent hash 조회가 각 API 요청에서 발생한 것으로, seat-map cache miss와 혼동하지 않는다. V0–V4 모두 DB seat 상태가 50/50 `AVAILABLE`로 유지되고 API 응답은 64/64 `AVAILABLE`였다. fixture는 검증 후 정리했다.

CPU/memory peak, service-attributed storage I/O, 1,000석 map payload, 1,500 VU stampede와 cold recovery traffic은 측정하지 않았다. 요청 생성기와 OCI service가 같은 host에 있고 nginx rate override도 기준 성능 profile과 다르므로 p95는 별도 성능 matrix에 합산하지 않는다. 결과는 cold/warm 경로와 읽기 수 차이만 보여준다.

재현: `bash experiments/cache-fault-tolerance/scripts/run-f06-cold-cache.sh <OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> 3 RC 64`. Processed: [F06 CSV](../../../experiments/cache-fault-tolerance/processed-results/f06-cold-cache-summary.csv). Raw: [V0](../../../experiments/cache-fault-tolerance/raw-results/f06-cold-cache/v0/RC/) · [V1](../../../experiments/cache-fault-tolerance/raw-results/f06-cold-cache/v1/RC/) · [V2](../../../experiments/cache-fault-tolerance/raw-results/f06-cold-cache/v2/RC/) · [V3](../../../experiments/cache-fault-tolerance/raw-results/f06-cold-cache/v3/RC/) · [V4](../../../experiments/cache-fault-tolerance/raw-results/f06-cold-cache/v4/RC/).

## F09 · V1–V4 full seat Redis keyspace loss and rebuild

각 버전 RC에서 3회 수행했다. 50석 fixture에서 하나의 `PENDING_PAYMENT` reservation과 `LOCKED` seat를 만들고 기존 map/cache가 적재된 것을 확인했다. 전용 seat Redis 전체를 `FLUSHDB`한 직후 `DBSIZE=0`을 기록한 다음 같은 seat-map API를 호출했다. MySQL reservation ledger와 물리 seat, rebuilt map, Redis key 수, V3/V4 projection queue를 대사했다.

| Version | Runs | Keys before loss | Keys after `FLUSHDB` | Map/physical DB after rebuild | Pending jobs after | Median job-drain probe |
|---|---:|---:|---:|---|---:|---:|
| V1 | 3/3 | 2–3 | 0 | `LOCKED` / `LOCKED` | 0 | 99.6 ms |
| V2 | 3/3 | 3–5 | 0 | `LOCKED` / `LOCKED` | 0 | 99.7 ms |
| V3 | 3/3 | 3–4 | 0 | `LOCKED` / `LOCKED` | 0 | 98.3 ms |
| V4 | 3/3 | 3–4 | 0 | `LOCKED` / `LOCKED` | 0 | 100.3 ms |

각 회차에서 reservation ledger는 `PENDING_PAYMENT`였고 cache 재조회 직후 2개의 generation/data key가 다시 생성됐다. V3/V4 projection job은 모두 drain됐다. 여기서 Redis `FLUSHDB`는 좌석 캐시 keyspace만 지웠으며 MySQL, Queue Redis, Redis volume, application을 중단하지 않았다. 따라서 이는 cache rebuild 검증이지 durable Redis loss, database loss, app crash, payment recovery 또는 서비스 RTO 측정이 아니다.

재현: `bash experiments/cache-fault-tolerance/scripts/run-f09-seat-redis-full-loss.sh <CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> 3 RC`. Processed: [F09 CSV](../../../experiments/cache-fault-tolerance/processed-results/f09-seat-redis-full-loss-summary.csv). Raw: [V1](../../../experiments/cache-fault-tolerance/raw-results/f09-seat-redis-full-loss/v1/RC/) · [V2](../../../experiments/cache-fault-tolerance/raw-results/f09-seat-redis-full-loss/v2/RC/) · [V3](../../../experiments/cache-fault-tolerance/raw-results/f09-seat-redis-full-loss/v3/RC/) · [V4](../../../experiments/cache-fault-tolerance/raw-results/f09-seat-redis-full-loss/v4/RC/).

## F08 · V1–V4 seat Redis network partition

각 버전 RC에서 3회 실행했다. MySQL, app, Nginx, Queue Redis는 그대로 두고 전용 `imticket-seat-cache_default` network에서 `seat-redis` endpoint만 disconnect했다. Redis process는 `docker exec redis-cli PING`으로 계속 살아 있는 것을 확인했다. outage map 한 번과 DB snapshot을 수행한 뒤 원래 network aliases로 endpoint를 재연결하고 다시 map/DB를 대사했다. Runner는 예외가 나도 `finally`에서 endpoint 재연결을 시도하도록 구성했다.

| Version | Runs | Redis process PING during partition | Queue Redis PING | Map during / after reconnect | Pending ledger / physical seat | Partition→reconcile probe median (range) | `read_fallback` counter delta/run |
|---|---:|---|---|---|---|---:|---:|
| V1 | 3/3 | PONG, 3/3 | PONG, 3/3 | `LOCKED` / `LOCKED`, 3/3 | `PENDING_PAYMENT` / `LOCKED`, 3/3 | 0.445 s (0.444–0.465) | 1 |
| V2 | 3/3 | PONG, 3/3 | PONG, 3/3 | `LOCKED` / `LOCKED`, 3/3 | `PENDING_PAYMENT` / `LOCKED`, 3/3 | 0.470 s (0.467–0.482) | 1 |
| V3 | 3/3 | PONG, 3/3 | PONG, 3/3 | `LOCKED` / `LOCKED`, 3/3 | `PENDING_PAYMENT` / `LOCKED`, 3/3 | 0.621 s (0.606–0.637) | 2 |
| V4 | 3/3 | PONG, 3/3 | PONG, 3/3 | `LOCKED` / `LOCKED`, 3/3 | `PENDING_PAYMENT` / `LOCKED`, 3/3 | 0.605 s (0.592–0.659) | 2 |

`partition→reconcile`는 network disconnect 시각부터 outage map/DB 확인이 끝날 때까지의 단일 probe elapsed다. API p95, packet-delay/blackhole timeout 결과, 서비스 RTO가 아니다. Counter delta는 한 번의 map verification 동안 관측한 Prometheus cumulative counter 차이이며 cache miss 수나 사용자 요청 수로 해석하지 않는다. 이 seat-Redis-only experiment는 DB network, connection pool 고갈, delay injection, 지속 부하, PG 및 durable-storage 복구를 검증하지 않는다. Queue Redis network는 아래 별도 F08 cell에서 검증했다. MySQL은 healthy였으므로 DB 장애 fallback은 이 결과로 주장할 수 없다.

재현: `bash experiments/cache-fault-tolerance/scripts/run-f08-seat-redis-partition.sh <CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> 3 RC`. Processed: [F08 CSV](../../../experiments/cache-fault-tolerance/processed-results/f08-seat-redis-partition-summary.csv). Raw: [V1](../../../experiments/cache-fault-tolerance/raw-results/f08-seat-redis-partition/v1/RC/) · [V2](../../../experiments/cache-fault-tolerance/raw-results/f08-seat-redis-partition/v2/RC/) · [V3](../../../experiments/cache-fault-tolerance/raw-results/f08-seat-redis-partition/v3/RC/) · [V4](../../../experiments/cache-fault-tolerance/raw-results/f08-seat-redis-partition/v4/RC/).

## F08 · V0–V4 MySQL network partition · fixed 40 seconds

이 cell은 MySQL process를 죽이지 않고 전용 Compose network에서 MySQL endpoint만 분리했다. OCI project의 network alias `mysql`을 확인해 같은 alias로 복구했다. Nginx, app, seat Redis, Queue Redis, RabbitMQ와 MySQL volume은 유지했다. RC app session을 확인했고, 50-seat disposable fixture에서 기존 예약 1건과 warm map을 만든 뒤 다른 좌석을 대상으로 outage 예약을 요청했다. DB-backed reservation detail read는 대기열 admission을 거쳐 app의 DB 연결 복구를 확인했다.

| Version | Runs | 40 s target met | Map succeeds during partition | Outage reservation failure | App DB read recovery median (range) | App restart needed | Integrity gates |
|---|---:|---:|---:|---|---:|---:|---:|
| V0 No Cache | 3/3 | 3/3 | 0/3; map read times out against MySQL | HTTP 503, 3/3 | 9.008 s (8.384–9.395) | 0/3 | 3/3 |
| V1 Cache-Aside | 3/3 | 3/3 | 3/3; warm cached map served | HTTP 503 1/3; client timeout 2/3 | 8.540 s (6.872–9.236) | 0/3 | 3/3 |
| V2 Write-Through | 3/3 | 3/3 | 3/3; warm cached map served | HTTP 503, 3/3 | 8.158 s (0.024–9.220) | 0/3 | 3/3 |
| V3 Write-Back | 3/3 | 3/3 | 3/3; ledger-backed warm map served | HTTP 503, 3/3 | 0.069 s (0.024–0.079) | 0/3 | 3/3 |
| V4 Coalescing | 3/3 | 3/3 | 3/3; ledger-backed warm map served | HTTP 503 2/3; client timeout 1/3 | 0.064 s (0.025–9.233) | 0/3 | 3/3 |

Docker disconnect 요청 직전부터 reconnect 요청 직전까지의 controlled window는 전체 15회에서 40.006–40.030초였다. Docker detach/attach 명령 수행시간을 따로 재지 않았으므로 이 값은 wire-level network-down duration이 아니다. MySQL process는 15/15 내부 `mysqladmin ping`에 응답했다. 새 예약 요청은 모두 endpoint까지 도달한 뒤 실패했고, 기존 `PENDING_PAYMENT` 예약은 15/15 유지됐다. 복구 후 outage key 재시도 2회가 같은 reservation ID로 수렴했고 idempotency row와 seat link는 각 1개, V3/V4 projection job은 모두 0, final API map은 DB와 일치했다. DB-backed app read는 15/15 자동 복귀했고 app container 재시작은 없었다.

복구 시간은 MySQL network endpoint를 다시 연결한 시점부터 queue-admitted reservation detail read가 성공할 때까지다. 이 작은 표본의 분산이 크고, V2/V4는 한 run씩 최대 9.2초에 가까운 outlier가 있어 버전 우위로 해석하지 않는다. V3의 짧은 중앙값도 3회 단일-account fault probe 결과일 뿐 부하 중 Hikari 복구 성능을 뜻하지 않는다. `LOCKED`는 여기서 결제 대기 hold이며 확정 판매가 아니다. 이 결과는 DB latency injection, Hikari pool exhaustion, Queue Redis partition, sustained availability, PG 대사 또는 storage loss를 검증하지 않는다. 응답-bound duration으로 먼저 수행한 protocol-v3 결과는 raw에 남겼고, 버전 비교에는 고정 40초 protocol-v4의 15회만 사용한다. queue admission header가 빠진 초기 probe와 helper 수정 중의 실패도 삭제하지 않았으며 판정에서 제외했다. Queue Redis partition은 이 문서의 다음 F08 cell에서 별도로 시험했다.

재현: `F08_PARTITION_HOLD_SECONDS=40 bash experiments/cache-fault-tolerance/scripts/run-f08-mysql-partition.sh <OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> 3 RC`. Processed: [F08 MySQL network summary](../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-network-partition-summary.csv). Raw: [V0–V4 fixed-duration protocol-v4 results](../../../experiments/cache-fault-tolerance/raw-results/f08-mysql-network-partition/).

## F08 · V0–V4 MySQL egress delay and Hikari pressure

전용 MySQL network의 MySQL container host-veth egress에만 `tc netem delay 100ms`를 설정했다. 이는 한 방향으로 추가한 지연이며 end-to-end RTT 측정값은 아니다. 모든 run은 RC, `maximumPoolSize=30`, `minimumIdle=5`, connection timeout 3초, 50석 fixture, 64개 동시 GET을 사용했다. 각 반복에서 cold baseline, delay 상태의 cold burst, qdisc 제거 후 recovery cold burst를 실행했고 seat Redis는 각 wave 앞에서 비웠다. Pilot V0 1회는 primary matrix와 분리했다.

| Version | Primary | Cold baseline p95 median | Delayed cold p95 median (range) | Recovered cold p95 median | Delayed `Innodb_rows_read` | Sampled Hikari pending max | Connection timeout delta | Valid requests |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| V0 No Cache | 3/3 | 187.7 ms | 969.1 ms (848.9–1,276.0) | 168.8 ms | 3,200 | median 32 (9–39) | 0/3 | 64/64 each |
| V1 Cache-Aside | 3/3 | 170.4 ms | 363.0 ms (258.4–465.4) | 170.3 ms | 50 | 0/3 | 0/3 | 64/64 each |
| V2 Write-Through | 3/3 | 207.5 ms | 424.3 ms (380.5–472.9) | 173.9 ms | 50 | 0/3 | 0/3 | 64/64 each |
| V3 Write-Back | 3/3 | 205.0 ms | 490.6 ms (475.7–598.6) | 186.9 ms | 50 | 0/3 | 0/3 | 64/64 each |
| V4 Coalescing | 3/3 | 220.6 ms | 484.1 ms (466.5–644.4) | 207.6 ms | 50 | 0/3 | 0/3 | 64/64 each |

V0에서 지연 중 p95는 같은 run의 cold baseline 대비 중앙값 781.4ms 늘었고, Hikari `pending` gauge는 3회 모두 샘플에서 관측됐다. V1–V4의 지연 중 DB rows-read는 각 버전에서 64개 GET 전체 기준 50행이었고 sampled pending은 0이었다. 모든 primary run의 Hikari timeout delta는 0, MySQL process는 생존했고 DB 좌석은 50/50 `AVAILABLE`, write-back job은 0, qdisc 복구는 15/15였다. 이 결과는 cache cold miss 수가 MySQL endpoint 지연에 대한 제한된 read workload의 민감도를 바꾼다는 관찰이지, 일반 아키텍처 latency ranking은 아니다.

Hikari scrape 간격은 150ms라 짧은 peak를 놓칠 수 있다. 이 기본 cell은 pool timeout을 일으키지 못했으므로 adaptive stress를 추가했다. V0 파일럿에서 200 concurrent GET/1000ms egress로 acquisition timeout이 재현됐고, 이후 V0–V4를 같은 조건으로 각 3회 수행했다. 지연 중에도 MySQL은 살아 있었고 모든 run이 50/50 `AVAILABLE`, projection queue 0, qdisc `noqueue` 복구를 확인했다. 각 run의 recovery burst는 200/200 유효 응답이었다.

| Version | Delayed 200-GET successes | HTTP 503 / client timeouts | Delayed p95 median (range) | Sampled Hikari pending max | Acquisition timeout delta | Delayed `Innodb_rows_read` | Recovered 200-GET p95 median |
|---|---:|---:|---:|---:|---:|---:|---:|
| V0 | 29, 36, 41 / 200 | HTTP 503: 171, 164, 159 | 3,511.1 ms (3,480.0–3,688.0) | 192, 183, 178 | 172, 165, 159 | 1,450–2,050 | 437.2 ms |
| V1 | 200 / 200 each | 0 / 0 | 3,395.1 ms (3,330.7–3,567.1) | 0, 0, 0 | 0, 0, 0 | 100 each | 397.3 ms |
| V2 | 200 / 200 each | 0 / 0 | 3,440.4 ms (3,309.7–3,479.3) | 0, 0, 0 | 0, 0, 0 | 100 each | 404.7 ms |
| V3 | 29 / 200 each | client read timeout: 171 each | 60,216.4 ms (60,202.3–60,224.5) | 0, 0, 0 | 0, 0, 0 | 1,450–1,500 | 1,179.7 ms |
| V4 | 29, 29, 28 / 200 | client read timeout: 171, 171, 172 | 60,213.4 ms (60,191.7–60,225.8) | 2, 0, 0 | 0, 0, 0 | 1,400–1,500 | 1,372.0 ms |

V0의 503 수와 Hikari timeout counter 증가는 비슷한 규모로 함께 움직였다. V1/V2는 지연 중 모두 HTTP 200을 반환했고, 각각 100 InnoDB rows를 읽었다. V3/V4는 요청 28–29개만 유효 응답을 받았고 나머지는 probe의 60초 `urlopen` read timeout이 났다. 이는 HTTP status 503으로 응답한 것이 아니며, client timeout 뒤 서버 처리가 중단됐는지도 이 probe는 확인하지 않았다. Hikari timeout은 0이지만 V3/V4 요청 처리가 안전했다고 해석할 수 없다.

코드 경로와 관측치는 다음 설명과 일치한다. V3/V4 cold map 구성은 physical seat-map query에 reservation-ledger overlay query를 더하며, 둘 다 cache fill 동기화 구간에서 수행된다([SeatMapCache](../../../src/main/java/org/example/ticket/seat/cache/SeatMapCache.java), [SeatWriteBack](../../../src/main/java/org/example/ticket/seat/cache/SeatWriteBack.java)). 1초 one-way 지연으로 구성 시간이 2초 TTL보다 길어지면 cache entry를 채우지 못하고 동일 회차 cold miss가 직렬 반복될 수 있다. V3/V4에서 1,400–1,500 rows-read는 대략 28–30번의 50-seat physical map scan과 부합한다. 다만 lock 대기시간을 직접 계측하지 않았으므로 이는 코드와 counter를 근거로 한 원인 설명이며, 별도 thread trace로 확인한 인과 증명은 아니다. V1/V2는 추가 ledger read가 없는 같은 경로에서 지연 중 두 번의 50-seat scan 뒤 cache hit에 수렴했다.

한 번의 별도 수정 전 파일럿은 `tc`가 설정값을 `1s`로 표시하는 경우 parser가 `1000ms`로 정규화하지 못해 delay 단계 진입 전에 중단됐다. 그 run은 raw에 보존하고 통계에서 제외했다. parser를 수정한 성공 V0 pilot은 26/200 응답, 174 HTTP 503, timeout delta 175였으며 별도 pilot으로 primary 계산에 합치지 않았다. 변경 전 run의 전용 qdisc는 확인 후 수동 제거했고, `noqueue` 복구를 별도 기록했다.

이 실험은 50석 read-only map GET, RC, pool max 30/min idle 5/acquisition timeout 3초, 2초 TTL, MySQL 한 방향 egress 지연이다. 예약/결제 write, 1,000석·1,500명, 양방향 지연, 지속 부하, 사용자 SLO, 물리 I/O, client disconnect 뒤 서버 작업 취소 여부를 측정하지 않았다. Hikari sampled max는 150ms scrape의 관측치라 순간 peak의 상한이 아니다. 이는 모든 cache version의 일반적 수용량 순위가 아니다.

재현: `bash experiments/cache-fault-tolerance/scripts/run-f08-mysql-latency-pool.sh <OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> 3 RC 200 1000 primary`. 64/100ms 기본 cell은 `... 3 RC 64 100 primary`. Processed: [F08 MySQL latency/pool CSV](../../../experiments/cache-fault-tolerance/processed-results/f08-mysql-latency-pool-summary.csv). Raw: [pilot and primary results](../../../experiments/cache-fault-tolerance/raw-results/f08-mysql-latency-pool/).

## F08 · V0–V4 Queue Redis network partition · fixed 40-second target

Queue Redis process는 계속 실행하고 container endpoint만 전용 `imticket-seat-cache_default` network에서 분리했다. MySQL, app, Nginx, Queue API, seat Redis와 RabbitMQ는 유지했다. 50-seat fixture에 기존 `PENDING_PAYMENT` booking과 active queue permit을 만든 후, 신규 entrant join 및 다른 좌석 예약 preflight를 분리 중 실행했다. 분리 구간은 Docker disconnect 명령 시작 직전부터 reconnect 요청 직전까지로 측정했다.

| Version | Runs | Partition window median (range) | Redis process PING | Reservation preflight / queue join / status | No DB write; existing hold | Existing permit / new entry recover | Same-key retry/map/job gates |
|---|---:|---:|---:|---:|---:|---:|---:|
| V0 No Cache | 3/3 | 40.031 s (40.020–40.032) | PONG 3/3 | HTTP 503 3/3 each | 3/3 | 3/3 | 3/3 |
| V1 Cache-Aside | 3/3 | 40.033 s (40.031–40.034) | PONG 3/3 | HTTP 503 3/3 each | 3/3 | 3/3 | 3/3 |
| V2 Write-Through | 3/3 | 40.033 s (40.032–40.033) | PONG 3/3 | HTTP 503 3/3 each | 3/3 | 3/3 | 3/3 |
| V3 Write-Back | 3/3 | 40.033 s (40.031–40.034) | PONG 3/3 | HTTP 503 3/3 each | 3/3 | 3/3 | 3/3 |
| V4 Coalescing | 3/3 | 40.033 s (40.031–40.034) | PONG 3/3 | HTTP 503 3/3 each | 3/3 | 3/3 | 3/3 |

모든 15개 run에서 outage 중 idempotency/reservation/seat write는 0이었고 기존 pending hold 및 Redis 내 admission permit은 유지됐다. Reconnect 후 Redis PING과 기존 permit을 확인했고, 신규 entrant도 admitted 상태에 도달했다. 같은 outage key로 두 번 예약 재시도한 결과 reservation ID가 같고 idempotency row/seat link는 각각 1개였다. 기존·신규 booking은 `PENDING_PAYMENT`/`LOCKED`, 최종 map은 두 좌석 모두 `LOCKED`, projection job backlog는 0이었다. 모든 gate와 fixture cleanup은 15/15 통과했다. 파일럿 1회는 별도 cohort이며 본 비교에 합산하지 않는다.

이 40초 값은 정확한 packet-detach부터 attach까지의 wire-level duration이 아니라 Docker 제어 명령 window다. Redis process 자체를 중지하지 않았고, Redis data loss, AOF/RDB 복구, multi-node failover, sustained load/SLO 또는 DB/PG fault를 시험하지 않았다. F01-Q process stop/restart와 함께 보더라도 두 실험은 별도 장애 경계다. 본 실험에서는 cache mode별 반응 차이가 관측되지 않았으며, Queue Redis가 공통 admission dependency라는 점을 보여준다. 이는 성능 우위나 production availability 증거가 아니다.

재현: `F08_PARTITION_HOLD_SECONDS=40 bash experiments/cache-fault-tolerance/scripts/run-f08-queue-redis-partition.sh <OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> 3 RC 1 primary`. Processed: [Queue Redis F08 CSV](../../../experiments/cache-fault-tolerance/processed-results/f08-queue-redis-network-partition-summary.csv). Raw primary runs: [V0–V4](../../../experiments/cache-fault-tolerance/raw-results/f08-queue-redis-network-partition/primary/); 별도 pilot: [pilot](../../../experiments/cache-fault-tolerance/raw-results/f08-queue-redis-network-partition/pilot/).

## F05 · V3/V4 duplicate projection job replay and ID ordering

각 write-back mode를 RC에서 3회 실행했다. 50석 fixture에서 pre-reserve와 confirm으로 같은 좌석에 대한 정상 projection job 2개를 만든 후 같은 job 2개를 복제해 총 4개로 만들었다. DB의 `created_at` 정렬은 job ID 정렬과 반대가 되도록 조정했다. worker의 실제 repository 순서는 `id ASC`이므로 이 실험은 저장된 timestamp 역전이 처리 순서를 바꾸지 않는지와 중복 작업의 최종 멱등 수렴을 확인한다.

| Version | Runs | Jobs before worker | Timestamp order reversed | Final pending jobs | Reservation / payment | Physical seat / map | Attempts / seat links | Result |
|---|---:|---:|---|---:|---|---|---|---|
| V3 | 3/3 | 4 | Yes | 0 | `CONFIRMED` / `APPLIED` | `RESERVED` / `RESERVED` | 1 / 1 | PASS |
| V4 | 3/3 | 4 | Yes | 0 | `CONFIRMED` / `APPLIED` | `RESERVED` / `RESERVED` | 1 / 1 | PASS |

모든 run에서 원래 2개 job과 추가한 중복 2개가 drain됐고, payment attempt와 seat link는 각각 하나만 남았다. 이 fixture는 timestamp와 ID 간 저장 순서, 중복된 동일 projection 작업의 결과를 검증한다. job row에는 seat ID만 있고 이전/신규 상태 payload나 generation/version이 없으므로 의미상 `LOCKED`/`AVAILABLE` 같은 서로 다른 상태 이벤트의 역전은 재현할 수 없다. 이 duplicate fixture 자체에는 부분 transaction failure를 주입하지 않았으며, controlled rollback 결과는 아래 별도 F05 실행 기록에 있다. V4 RR 정상 부하에서 기록한 SQL 1213은 자연 발생한 별도 진단 관측이다.

재현: `bash experiments/cache-fault-tolerance/scripts/run-f05-writeback-job-order.sh <WRITE_BACK|COALESCING> 3 RC`. Processed: [F05 CSV](../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-job-order-summary.csv). Raw: [V3](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-job-order/v3/RC/) · [V4](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-job-order/v4/RC/).

## F05 · V3/V4 controlled worker transaction rollback and retry

각 mode RC에서 3회 수행했다. 기존 F05 duplicate-job 실험과 별도 fresh fixture를 사용했다. pre-reserve/confirm으로 2개 DB projection job과 confirmed business ledger를 만든 뒤, 격리 MySQL에 테스트 trigger를 설치했다. Trigger는 worker transaction이 physical seat projection을 UPDATE한 다음 `seat_projection_job` row를 삭제하기 직전에 SQLSTATE 45000으로 실패시킨다. Trigger는 해당 전용 lab schema에만 적용됐고, 다른 작업이 실행되지 않는 동안 worker를 4초 polling하게 했다.

| Version | Runs | Injected-failure snapshot | After trigger removal | Recovered map | Result |
|---|---:|---|---|---|---|
| V3 | 3/3 | physical seat `AVAILABLE`; reservation `CONFIRMED`; payment `APPLIED`; attempts/link 1/1; jobs 2 | physical seat `RESERVED`; jobs 0 | `RESERVED` | PASS |
| V4 | 3/3 | physical seat `AVAILABLE`; reservation `CONFIRMED`; payment `APPLIED`; attempts/link 1/1; jobs 2 | physical seat `RESERVED`; jobs 0 | `RESERVED` | PASS |

여섯 run 모두 projection UPDATE가 실행된 뒤 DELETE trigger 오류가 발생해도 transaction이 rollback되어 seat 변경과 job 삭제가 함께 취소됐다. Trigger를 제거한 뒤 scheduler retry가 작업을 반영했고 예약·결제 원장은 보존됐다. 이는 결정적 SQL 오류에 대한 worker transaction atomicity와 재시도 증거다. 앱 SIGKILL, connection loss, COMMIT acknowledgement 모호성이나 실제 MySQL durable-storage loss는 다루지 않았다. 중복 job replay와 함께 보더라도 현재 schema가 seat ID만 저장하므로 서로 다른 상태 payload의 semantic order reversal은 검증 범위 밖이다.

처음 두 harness 시도는 fault 주입 전에 중단되어 판정에서 제외했다. 첫 시도는 DDL 완료 marker 누락, 둘째는 binary logging 활성화 상태의 `imticket` 계정 trigger 권한 부족이었다. 두 임시 fixture는 정확한 manifest로 삭제했고, 이후 DDL은 전용 MySQL container의 root 계정으로 trigger 생성/삭제에만 사용했다. 두 진단은 [첫 harness 시도](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/v3/RC/INCONCLUSIVE_20261215T155817Z-run-1/harness-diagnostic.md)와 [권한 수정 전 시도](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/v3/RC/INCONCLUSIVE_20261215T160110Z-run-1/harness-diagnostic.md)에 남겼다.

재현: `bash experiments/cache-fault-tolerance/scripts/run-f05-writeback-rollback.sh <WRITE_BACK|COALESCING> 3`. Processed: [F05 rollback CSV](../../../experiments/cache-fault-tolerance/processed-results/f05-writeback-rollback-summary.csv). Raw: [V3](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/v3/RC/) · [V4](../../../experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/v4/RC/).

## F13 · V1–V4 Redis eviction and write rejection

전용 OCI stack에서 30-seat disposable fixture, RC DB sessions, seat-map TTL 2초를 사용했다. seat Redis에만 `maxmemory=4 MiB`를 적용하고 `192 × 64 KiB` test key를 pipeline으로 썼다. `allkeys-lru`는 실제 cache data key 축출을, `noeviction`은 write rejection을 각각 V1–V4에서 3회씩 유도했다. MySQL과 Queue Redis 설정/데이터는 변경하지 않았다.

| Version | `allkeys-lru` runs | Evicted keys (median, range) | Map key evicted before TTL | `noeviction` runs | Rejected SETs (median, range) | Forced miss fallback delta | Immediate stale map |
|---|---:|---:|---:|---:|---:|---:|---:|
| V1 Cache-Aside | 3/3 | 161 (161–162) | 3/3 | 3/3 | 160 (160–160) | +1 each | 0/3 |
| V2 Write-Through | 3/3 | 163 (161–163) | 3/3 | 3/3 | 162 (160–162) | +1 each | 0/3 |
| V3 Write-Back | 3/3 | 164 (162–164) | 3/3 | 3/3 | 162 (160–162) | +1 each | 0/3 |
| V4 Coalescing | 3/3 | 164 (162–164) | 3/3 | 3/3 | 162 (160–162) | +1 each | 0/3 |

All 24 qualified runs retained the committed pre-reservation ledger: reservation `PENDING_PAYMENT`, physical seat `LOCKED`, returned API map `LOCKED`. V3/V4 projection queues drained to 0. Under `allkeys-lru`, the warm seat-map data key disappeared while its TTL was still positive; the subsequent booking/map path rebuilt the display from DB without stale response. Under `noeviction`, Redis rejected the synthetic pressure writes and evicted 0 keys. To make the cache-write rejection path deterministic, the probe then set seat Redis maxmemory to 1 byte, deleted only that fixture's map/generation keys, and read the map again; the application recorded `read_fallback` +1 and returned DB-backed `LOCKED`. Every successful trial restored seat Redis to `128 MiB/allkeys-lru`, flushed only the dedicated seat-cache DB, and deleted its disposable fixture after reconciliation.

This was Redis dataset pressure, not host/container OOM, a 1,500-user workload, confirmed payment, or a cache/DB concurrent-writer race. The 1-byte phase is a deterministic fault trigger, not a proposed operating setting. One initial V1 harness attempt is preserved as inconclusive: fixture setup stopped because `K6_PROFILES_FILE` was omitted; no memory fault was injected. The corrected runner supplied it and the qualified matrix passed.

Reproduction: `bash experiments/cache-fault-tolerance/scripts/run-f13-redis-eviction.sh <CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> <allkeys-lru|noeviction> 3`. Processed: [F13 CSV](../../../experiments/cache-fault-tolerance/processed-results/f13-seat-redis-eviction-summary.csv). Raw: [allkeys-lru](../../../experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/allkeys-lru/) · [noeviction](../../../experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/noeviction/).

## F10 · V0–V4 durable provider approval and app SIGKILL during lookup

V0–V4 RC에서 primary 3회씩 실행했다. 각 run은 50-seat fixture와 한 좌석을 사용했다. 결제 준비 뒤 PortOne-shaped lab provider의 별도 named volume에 `PAID`, transaction ID, amount, currency를 fsync해 둔 다음 첫 provider GET을 `lookup_blocked` audit event에서 대기시켰다. MySQL은 `READY` payment order, `READY` attempt, `PENDING_PAYMENT` reservation, `LOCKED` seat, outbox 0, projection jobs 0을 보였고, 이 snapshot이 SIGKILL 뒤에도 그대로 남았다. Kill 대상은 project label을 확인한 app container 하나였으며 종료 code는 137이었다.

| Version | Runs | First verify while app killed | DB after SIGKILL | Recovery verify | Attempts / outbox / jobs | Map | App restart to health median (range) |
|---|---:|---|---|---|---|---|---:|
| V0 | 3/3 | HTTP 502, 3/3 | READY / PENDING_PAYMENT / LOCKED, 3/3 | APPLIED / CONFIRMED / RESERVED, 3/3 | 1 / 1 / 0 | RESERVED, 3/3 | 16.691 s (15.746–16.795) |
| V1 | 3/3 | HTTP 502, 3/3 | READY / PENDING_PAYMENT / LOCKED, 3/3 | APPLIED / CONFIRMED / RESERVED, 3/3 | 1 / 1 / 0 | RESERVED, 3/3 | 15.774 s (15.770–15.845) |
| V2 | 3/3 | HTTP 502, 3/3 | READY / PENDING_PAYMENT / LOCKED, 3/3 | APPLIED / CONFIRMED / RESERVED, 3/3 | 1 / 1 / 0 | RESERVED, 3/3 | 15.738 s (15.722–16.714) |
| V3 | 3/3 | HTTP 502, 3/3 | READY / PENDING_PAYMENT / LOCKED, 3/3 | APPLIED / CONFIRMED / RESERVED, 3/3 | 1 / 1 / 0 | RESERVED, 3/3 | 15.851 s (15.700–16.714) |
| V4 | 3/3 | HTTP 502, 3/3 | READY / PENDING_PAYMENT / LOCKED, 3/3 | APPLIED / CONFIRMED / RESERVED, 3/3 | 1 / 1 / 0 | RESERVED, 3/3 | 15.826 s (15.680–16.813) |

All nine scripted gates passed in all 15 primary runs. On retry the provider lookup was repeated, the same transaction ID was verified once, the payment attempt moved to `VERIFIED`, one confirmation outbox row was committed, write-back jobs drained, and API/map results matched the database. The first request's Nginx HTTP 502 is the observed consequence of the app upstream being killed; it is not evidence that the provider approval was lost. One separate V0 pilot also passed and is kept outside the 15-run primary cohort. The [processed CSV](../../../experiments/cache-fault-tolerance/processed-results/f10-payment-reconciliation-summary.csv) labels that pilot separately; [raw results](../../../experiments/cache-fault-tolerance/raw-results/f10-payment-reconciliation/) contain result JSON, preflight and runner exit code.

The restart duration is app-container start request to the existing Nginx health endpoint returning `UP`; it is a narrow readiness interval, not service RTO. The app was killed while its first provider GET was blocked, before the `PAID` response reached application code. This does not test a crash after the app receives approval but before local DB commit, real PG consistency/availability, provider storage loss, MySQL volume loss, or sustained customer traffic. The outbox relay was disabled for this cell while the transactional outbox writer remained enabled; confirmation-row count and commit were still checked. The exact F10 runtime is in `run-f10-payment-reconciliation.sh` and `payment_reconciliation_probe.py`.

## F11 · V1–V4 Redis callback failure and stale map

F11 used V1–V4 RC, three primary repetitions each. Each run created a 50-seat fixture and two distinct test accounts, warmed the target `AVAILABLE` map, then temporarily denied `EVAL` and `EVALSHA` for the dedicated seat Redis default user. Redis GETs, Queue Redis, MySQL and the app remained available. The ACL rules were restored to the exact stock text and checked before the TTL wait. The cache TTL was set to 20 seconds to make the stale interval observable; the normal 2-second profile was not used.

| Version | Callback failure observed | Stale map at 0.60–0.81s after injection | TTL remaining when stale map read | Competing reservation | Map after expiry | Primary assertions |
|---|---:|---|---:|---|---|---:|
| V1 Cache-Aside | `invalidate_failure`, 3/3 | `AVAILABLE`, 3/3 | 18.871–19.113s | HTTP 409 `SEAT_UNAVAILABLE`, 3/3 | `LOCKED`, 3/3 | 11/11 each run |
| V2 Write-Through | `write_through_failure`, 3/3 | `AVAILABLE`, 3/3 | 18.846–19.068s | HTTP 409 `SEAT_UNAVAILABLE`, 3/3 | `LOCKED`, 3/3 | 11/11 each run |
| V3 Write-Back | `invalidate_failure`, 3/3 | `AVAILABLE`, 3/3 | 18.782–19.097s | HTTP 409 `SEAT_UNAVAILABLE`, 3/3 | `LOCKED`, 3/3 | 11/11 each run |
| V4 Coalescing | `invalidate_failure`, 3/3 | `AVAILABLE`, 3/3 | 18.819–19.076s | HTTP 409 `SEAT_UNAVAILABLE`, 3/3 | `LOCKED`, 3/3 | 11/11 each run |

All 12 primary runs retained exactly one active reservation and one seat link. The second member's request was rejected by the reservation service's DB ledger/row-lock check even though its public map read had said `AVAILABLE`. The worker caught up to physical `LOCKED` and pending jobs were zero at final verification in all runs. At the first post-commit DB snapshot, one V3 run still showed physical `AVAILABLE` with one projection job; the public cache also showed `AVAILABLE` in that interval. This is the expected distinction between write-back projection and the authoritative active reservation ledger.

The cached map key retained an observed 18.47–18.84 seconds of TTL before expiration. The exact stale-display duration was not sampled continuously; the experiment establishes that stale `AVAILABLE` was returned before expiry and that the next map request after expiry rebuilt to `LOCKED`. Two separate V1 pilots are preserved. The first restored effective EVAL/EVALSHA access but its ACL text contained redundant grants and is marked 10/11 by the CSV's exact-ACL check; the second restored the baseline ACL exactly and passed 11/11. Only the 12-run primary cohort is used for the matrix.

This is a Lua permission-error injection, not Redis network loss, Redis process crash, lost command acknowledgement or a multi-instance stale-fill race. The 20-second TTL is ten times the 2-second performance profile and does not establish production stale duration. It confirms the seat-selection ledger prevented a duplicate reservation in these 12 attempts; it does not clear the wider consistency hard gate. See the [F11 summary CSV](../../../experiments/cache-fault-tolerance/processed-results/f11-cache-invalidation-failure-summary.csv), [runner/probe](../../../experiments/cache-fault-tolerance/scripts/README.md), and [raw results](../../../experiments/cache-fault-tolerance/raw-results/f11-cache-invalidation-failure/).

## F12 · V3/V4 delayed duplicate transition-job replay

V3 and V4 ran under RC with three independent 50-seat fixture runs each. The write-back worker was paused at a 10-minute poll interval and batch size 1. Each run created a pending hold, moved only that disposable reservation's expired_at value into the past, then let the actual expiration scheduler and ReservationExpiryTransition expire it and release the seat. A second hold on the same seat was created and confirmed through the configured FAKE payment gateway. This produced four durable projection jobs for one seat across LOCKED → AVAILABLE → LOCKED → RESERVED business transitions. Before replay, the confirmed ledger was current while the physical seat row was still AVAILABLE; the public map showed RESERVED through the ledger path.

The probe added four duplicate seat-ID-only jobs and set all eight created_at values in descending order against ascending job IDs. The app was recreated with a 500ms worker poll and batch size 1. The probe sampled the remaining job IDs and physical status after each committed batch.

| Version | Runs | Jobs staged → replayed | ID / created_at relation | App restart request → queue empty, median (range) | First observed completion → empty, median (range) | Final ledger / payment / physical / map / jobs | Gates |
|---|---:|---:|---|---:|---:|---|---:|
| V3 WRITE_BACK | 3/3 | 4 → 8 | ID ascending; created_at descending | 23.540s (23.110–23.789) | 3.581s (3.546–3.587) | EXPIRED / CONFIRMED / APPLIED / RESERVED / RESERVED / 0 | 5/5 each |
| V4 COALESCING | 3/3 | 4 → 8 | ID ascending; created_at descending | 23.950s (23.832–24.023) | 3.762s (3.621–3.814) | EXPIRED / CONFIRMED / APPLIED / RESERVED / RESERVED / 0 | 5/5 each |

All six runs ended with one active reservation, one active seat link, one verified payment attempt, one confirmation outbox row, physical seat RESERVED, public map RESERVED, and zero pending jobs. The first job completion changed the physical projection from AVAILABLE to RESERVED; each later job re-read the same current reservation ledger and left the seat RESERVED. The observed ID sequence drained one row at a time in ascending ID order despite the inverted timestamps.

The app restart request→queue-empty interval includes container recreation/startup, not only worker SQL time. The first-completion→empty interval is the sampled remaining-job drain, not an API latency or throughput measurement. The only direct SQL mutation was changing the first disposable reservation's expiry deadline; the actual expiration and seat-release business transition ran through the application scheduler.

The job schema stores only seat IDs, with no requested status, version, or generation. Thus these runs verify delayed duplicate jobs projecting from the latest DB ledger, but cannot prove that a future payload-bearing queue would reject stale AVAILABLE after RESERVED. Concurrent workers, process SIGKILL during a batch, uncertain commit acknowledgements, RR and durable DB loss were not part of F12. The fake provider is the existing local FAKE gateway, not a real PG.

Processed rows: [F12 summary CSV](../../../experiments/cache-fault-tolerance/processed-results/f12-writeback-transition-order-summary.csv). Raw run JSON, preflight and runner exit codes: [V3 RC](../../../experiments/cache-fault-tolerance/raw-results/f12-writeback-transition-order/v3/RC/) · [V4 RC](../../../experiments/cache-fault-tolerance/raw-results/f12-writeback-transition-order/v4/RC/). Reproduce: bash experiments/cache-fault-tolerance/scripts/run-f12-writeback-transition-order.sh WRITE_BACK 3 and the same command with COALESCING 3.

## V2-only · booking writes under MySQL egress delay

After the read-only F08 delay matrix, V2 `WRITE_THROUGH` ran a separate RC single-request pre-reserve probe on the dedicated OCI lab with a disposable 1,000-seat fixture. Three repeats at each delay reconciled one `PENDING_PAYMENT` reservation, idempotency row, seat link, physical `LOCKED` seat, same-key replay and public map in all six runs. Delayed request latency was 1,349.3ms median (1,346.6–1,351.7ms) under 100ms egress delay and 13,055.3ms median (13,054.7–14,136.1ms) under 1,000ms delay. The map TTL was 2s: at 100ms the write-through callback updated the warm map; at 1,000ms it expired and the callback took the DB-backed cold path. Hikari timeout delta and sampled pending peak were 0/0 in all runs. The probe used a 120s request timeout with no concurrency; the 1,000ms timing is near the separately configured 15s workload request timeout but does not establish timeout probability or booking capacity. Two initial harness failures are preserved and excluded. [V2 Exec](../versions/v2/booking-write-delay-exec.md) · [raw JSON](../../../experiments/cache-fault-tolerance/raw-results/v2-booking-write-delay/v2/RC/) · [processed CSV](../../../experiments/cache-fault-tolerance/processed-results/v2-booking-write-delay.csv).
