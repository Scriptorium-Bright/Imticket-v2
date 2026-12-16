# Phase 1 재측정 Exec · V4 Write-Back + Coalescing · 1,000석 / 1,500명

## 상태와 실험 설정

V4를 REPEATABLE READ(RR), READ COMMITTED(RC) 각각 3회 실행했다. 여섯 실행 모두 workload validation과 projection queue 확인이 통과했다. 좌석 Redis는 전용 128 MiB, `allkeys-lru`, AOF 비활성이며 TTL 2초, projection poll 100ms, V4 batch limit 32를 사용했다. worker는 batch에서 좌석 ID를 중복 제거하고 현재 MySQL 예약 원장 상태를 기준으로 좌석 projection을 갱신한다. 결제·예약 원장은 동기 MySQL transaction으로 처리한다.

요청 조건은 [재측정 Plan](P1_Rerun_1000_1500_Plan.md)을 따른다. 좌석 점유 충돌은 다른 좌석을 선택해 계속 시도하며, HTTP 5xx와 timeout은 시스템 실패로 분류했다. 각 부하 실행은 서로 다른 1,000석 fixture를 사용했다.

## API 결과 및 정합성

각 행의 `완료 / 매진 / 시스템 오류` 합계는 1,500명이다. p50/p95는 성공한 예매 여정 시간이다. `예약 좌석 / LOCKED`는 부하 종료 뒤 MySQL snapshot의 상태다.

| 격리 | 회차 | 완료 / 매진 / 시스템 오류 | 성공 예매 p50 / p95 (ms) | seat-map p95 (ms) | seat-map / payment-verify 시스템 오류 | 예약 좌석 / LOCKED | pending 종료 / drain |
|---|---:|---:|---:|---:|---:|---:|---:|
| RR | 1 | 599 / 531 / 370 | 5,202 / 18,539.9 | 15,005.7 | 345 / 24 | 959 / 41 | 0 / 0.089 s |
| RR | 2 | 589 / 770 / 141 | 5,673 / 16,008.0 | 15,000.4 | 120 / 21 | 966 / 34 | 0 / 0.088 s |
| RR | 3 | 617 / 782 / 101 | 4,604 / 14,073.8 | 15,000.2 | 92 / 9 | 982 / 18 | 0 / 0.098 s |
| RC | 1 | 621 / 496 / 383 | 5,823 / 19,378.0 | 15,010.7 | 383 / 0 | 1,000 / 0 | 0 / 0.090 s |
| RC | 2 | 621 / 731 / 148 | 5,181 / 16,448.0 | 15,000.8 | 148 / 0 | 1,000 / 0 | 0 / 0.087 s |
| RC | 3 | 634 / 744 / 122 | 5,196 / 15,277.4 | 15,000.8 | 122 / 0 | 1,000 / 0 | 0 / 0.092 s |

RR 세 실행은 결제 검증 HTTP 5xx 24/21/9건과 미완료 선점 41/34/18석을 남겼다. 해당 좌석은 `LOCKED`이고, `RESERVED + LOCKED`는 매회 1,000석이었다. RC 세 실행의 시스템 오류는 seat-map timeout으로 분류됐고 결제 검증 오류와 미완료 잠금은 없었다. 이 실행은 예약 hold가 만료될 때까지 기다려 미완료 잠금의 자동 해제를 검증하지 않았다. 따라서 이를 판매 완료로 계산하지 않는다.

## Coalescing worker 결과

`actuator-prometheus.txt`의 누적 값을 인접한 run artifact 사이에서 빼서 산출했다. Compose 앱은 격리 수준별 3회 반복 중 계속 실행됐으므로 첫 실행 값은 해당 격리 그룹의 시작부터 첫 부하 종료까지의 누적량이다.

| 격리 | 회차 | 처리 작업 | 좌석 변경 후보 | 중복 좌석 병합 | 실제 좌석 UPDATE | batch 실패 Counter 증가 | 완료 작업 평균 lag |
|---|---:|---:|---:|---:|---:|---:|---:|
| RR | 1 | 1,222 | 1,959 | 79 (4.0%) | 1,856 | 16 | 0.304 s |
| RR | 2 | 1,199 | 1,966 | 246 (12.5%) | 1,665 | 39 | 0.457 s |
| RR | 3 | 1,243 | 1,982 | 322 (16.2%) | 1,637 | 50 | 0.263 s |
| RC | 1 | 1,242 | 2,000 | 48 (2.4%) | 1,820 | 0 | 0.306 s |
| RC | 2 | 1,242 | 2,000 | 158 (7.9%) | 1,676 | 0 | 0.316 s |
| RC | 3 | 1,268 | 2,000 | 162 (8.1%) | 1,689 | 0 | 0.225 s |

RR의 `seat_write_back_batch_failures_total`은 누적 증가량으로 16/39/50건이었다. 다음 poll에서 최종 projection queue는 0건이 됐지만, 원래 6개 성능 run artifact에는 stack trace가 없어 원인을 특정하지 못했다. 이를 성공 처리로 간주하지 않는다. RC에서는 이 Counter 증가가 없었다.

### 추가 RR 진단 재실행

예외 수집기가 run 도중 재생성되기 전 앱 container ID를 사용해 첫 진단 artifact의 예외 파일이 비어 있었다. 이를 계측 오류로 기록하고, 2026-12-15 UTC에 동일한 V4/RR 1,000석·1,500명 workload를 한 번씩 세 차례 재실행하면서 각 반복 직후 현재 앱 container 로그를 저장했다. 첫 회차에서 실제 stack trace로 MySQL error 1213 (`Deadlock found when trying to get lock`)이 재현됐다. 호출 경로는 `SeatProjectionScheduler.poll` → `SeatProjectionWorker.drain` → `SeatRepository.findByIdsForUpdate`였다.

같은 진단 run에서 수집한 2026-12-15 12:26:30 UTC `SHOW ENGINE INNODB STATUS`에서는 다음 lock cycle이 관측됐다. 첫 회차 앱 log에는 12:26:09~12:26:30 UTC에 SQL error 1213이 9회 기록됐다.

1. 예약 transaction이 `seat` id 514323의 X lock을 보유하고 `seat_projection_job` INSERT의 insert-intention lock을 기다렸다.
2. projection worker transaction이 `seat_projection_job` 행/인덱스 lock을 보유하고 id 514323의 X lock을 기다렸다.
3. InnoDB가 transaction (2), projection worker를 deadlock victim으로 rollback했다. 스케줄러가 batch failure를 기록했고 후속 polling이 작업을 다시 시도했다.

같은 lock cycle 계열의 worker deadlock은 진단 세 회차 모두 재현됐다. InnoDB 상세 cycle은 대표 시점 하나에서만 보존했으며, 각 deadlock마다 lock graph를 따로 수집한 것은 아니다. 원래 3-run 단일 프로세스에서의 counter delta 16/39/50과 아래 진단의 회차별 절대 counter는 앱 container 수명과 수집 구간이 달라 직접 합산하거나 대체하지 않는다. 기존 결과를 바꾸거나 코드를 수정하지 않았다.

| 별도 진단 회차 | 시스템 오류 여정 | worker batch failure counter | 앱 log의 SQL 1213 | scheduled task exception | 종료 pending / drain |
|---:|---:|---:|---:|---:|---:|
| 1 | 347 | 9 | 9 | 9 | 0 / 0.094 s |
| 2 | 389 | 7 | 26 | 7 | 0 / 0.089 s |
| 3 | 352 | 32 | 34 | 32 | 0 / 0.090 s |

이 세 번은 주 원자료의 RR 3회에 추가한 독립 진단이며, 성능 비교표에 합산하지 않았다. [진단 원자료](../../experiments/cache-fault-tolerance/raw-results/v4-rr-diagnostic/20261215T122403Z/)에는 회차별 전체 app log, exception excerpt, runner output, InnoDB report, exit code가 있다. 첫 수집 시도 `20261215T121314Z`는 교체 전 container ID를 읽어 앱 로그가 빠졌지만, 그 실행도 workload evidence로 보존했고 원인 판정에는 사용하지 않았다.

좌석 map p95가 모든 실행에서 약 15초이며 시스템 오류가 101~383건이었다. 성공 요청의 p95만으로 전체 사용자 경험이나 가용성을 대표할 수 없다. API 직후 inventory GET은 별도 권한 문제로 HTTP 403을 반환했으며, 업무 검증에는 독립적인 MySQL inventory snapshot을 사용했다.

## MySQL 측정

아래는 load interval 중 MySQL 전역 Counter의 구간 내 첫 표본과 마지막 표본 차이다. Counter는 좌석 전용이 아니며 실험 DB 전체를 포함한다.

| 격리 | 회차 | `Com_select` | `Com_update` | `Innodb_rows_read` | `Innodb_rows_updated` | BP physical reads | Redo bytes | `Innodb_data_written` bytes | row lock waits |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| RR | 1 | 19,828 | 4,818 | 915,130 | 6,231 | 0 | 14,320,128 | 162,233,856 | 836 |
| RR | 2 | 19,467 | 4,630 | 791,442 | 6,020 | 0 | 13,411,328 | 160,209,920 | 798 |
| RR | 3 | 19,433 | 4,732 | 920,056 | 6,052 | 0 | 13,181,440 | 162,028,544 | 705 |
| RC | 1 | 20,255 | 4,931 | 1,081,980 | 6,293 | 0 | 15,065,088 | 169,287,680 | 554 |
| RC | 2 | 19,601 | 4,818 | 902,668 | 6,119 | 0 | 13,785,088 | 170,926,592 | 613 |
| RC | 3 | 19,511 | 4,826 | 997,714 | 6,116 | 0 | 13,470,208 | 163,863,552 | 575 |

Buffer pool read miss delta가 0이라는 점은 해당 표본 구간에서의 지표이며 물리 장치의 모든 읽기가 없었다는 뜻은 아니다. OCI 디스크 장치 표본은 공용 host 단위로 기록돼 MySQL과 Redis의 I/O를 독립 귀속할 수 없다.

## Redis 및 앱 자원

| 격리 | 회차 | seat Redis hits / misses | Hit ratio | Evictions | `used_memory` peak | Tomcat busy peak | Hikari active peak / pending peak |
|---|---:|---:|---:|---:|---:|---:|---:|
| RR | 1 | 3,261 / 1,802 | 64.4% | 0 | 1,899,456 B | 200 | 26 / 0 |
| RR | 2 | 3,080 / 1,809 | 63.0% | 0 | 1,896,216 B | 199 | 30 / 44 |
| RR | 3 | 2,989 / 1,877 | 61.4% | 0 | 1,963,560 B | 195 | 16 / 0 |
| RC | 1 | 3,378 / 1,918 | 63.8% | 0 | 1,878,856 B | 200 | 11 / 13 |
| RC | 2 | 3,056 / 1,855 | 62.2% | 0 | 1,901,968 B | 200 | 10 / 0 |
| RC | 3 | 2,966 / 1,843 | 61.7% | 0 | 1,879,208 B | 200 | 18 / 0 |

Tomcat busy peak은 설정 최대 200에 닿았다. RR 2회차 Hikari pending peak 44, RC 1회차 13을 관측했다. Hikari timeout counter는 여섯 실행에서 0이었다. 좌석 Redis의 eviction은 없었지만 AOF는 비활성이라 이 결과는 Redis 상태의 crash durability를 의미하지 않는다.

## 판단과 제한

- V4 coalescing은 확인 시점에 worker queue가 0으로 수렴했다. 부하 종료 직후 pending은 여섯 번 모두 0이며, drain 관측은 0.087~0.098초였다. 다만 RR에서 worker batch 실패가 반복돼 이 결과는 안정된 무실패 처리가 아니다. 이 drain 수치는 확인 시점에 작업이 없었다는 뜻이며 load 동안 projection lag가 0이었다는 뜻도 아니다.
- RR과 RC 사이의 workload 결과가 달랐다. RR에는 결제 검증 5xx와 정상 만료 전 hold가 남았다. 격리 수준 효과라고 단정할 수 없으며, 회차별 변동과 앱 포화 및 부하 오류가 섞여 있다.
- 반복적으로 관측된 seat-map timeout과 Tomcat 최대치 도달은 V4의 이득을 판별하기 전에 설명되어야 할 비교 제한이다. 부하 창에서 MySQL/Redis 비용은 별도 계측했지만 OCI host disk I/O는 서비스별 분리가 되지 않는다.
- 좌석 중복 초과판매와 중복 reservation-seat 매핑은 모두 0이었다. 다만 이 관측만으로 장애 상황의 정합성, Redis 유실 후 복구, 결제 결과 불확실성 또는 미완료 선점 만료를 통과 처리하지 않는다.

## 원자료

OCI root: `/home/ubuntu/imticket-seat-cache-lab/`.

| 격리 | 회차 | Run directory |
|---|---:|---|
| RR | 1 | `k6/results/20261215T202505.580573KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/` |
| RR | 2 | `k6/results/20261215T202733.317860KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-02/` |
| RR | 3 | `k6/results/20261215T202947.452279KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-03/` |
| RC | 1 | `k6/results/20261215T203325.100012KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/` |
| RC | 2 | `k6/results/20261215T203554.814208KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-02/` |
| RC | 3 | `k6/results/20261215T203807.460015KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-03/` |

RR samples: `seat-cache-observations/20261215T112414264740300Z-baseline/`. RC samples: `seat-cache-observations/20261215T113234223332374Z-baseline/`. Run별 workload report, raw k6 summary, seat inventory snapshot, queue drain JSON, Prometheus series와 metadata는 해당 결과 directory에 있다.

## 다음 단계

1,000석·1,500명 재측정은 V0~V4 RR/RC 각각 3회까지 완료됐다. 통합 [재측정 비교](P1_Rerun_1000_1500_Comparison.md)를 확인한 뒤, 별도 [캐시 아키텍처 장애 내성 검증](../cache-architecture/README.md)의 Phase 1 분석과 Phase 2 실험 계획을 진행한다.
