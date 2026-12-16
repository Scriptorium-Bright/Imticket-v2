# Phase 1 재측정 Exec · V3 Write-Back · 1,000석 / 1,500명

## 상태

V3 Write-Back을 RR과 RC에서 각각 3회 실행했다. 여섯 실행의 k6 validation, projection queue drain, MySQL inventory audit가 통과했다. 통합 성능 비교는 [재측정 비교](P1_Rerun_1000_1500_Comparison.md)에 있으며, 이제 fault injection과 복구 검증을 진행한다.

## 조건 및 쓰기 반영 경계

- 공통 부하 조건은 [재측정 Plan](P1_Rerun_1000_1500_Plan.md)을 따랐다. 예매와 결제 원장은 기존처럼 업무 트랜잭션에서 MySQL에 기록하고, 좌석 상태 projection은 `seat_projection_job`을 통해 비동기 반영한다.
- 모드는 `WRITE_BACK`, worker poll delay는 100ms, V3 worker batch는 회당 1개다. 좌석 Redis는 128 MiB maxmemory, `allkeys-lru`, AOF 비활성이다.
- k6 종료 후 러너가 MySQL `seat_projection_job` 잔여 건수가 0이 될 때까지 대기한 다음 inventory snapshot을 취하고 fixture를 삭제했다. drain 제한은 120초다.
- Counter delta는 각 k6 구간 전후의 가장 가까운 5초 표본으로 계산했다. API p50/p95는 성공 예매 여정 기준이며 시스템 오류와 seat-map p95를 별도 기록했다.

## API 및 drain 결과

각 행의 완료 / 매진 / 시스템 오류 합계는 1,500이다. `pending 시작→종료`는 k6 종료 후 projection drain 시점의 DB 작업 행 수다.

| 격리 | 회차 | 완료 / 매진 / 시스템 오류 | 성공 예매 p50 / p95 (ms) | seat-map p95 (ms) | 좌석 충돌 재선택 | pending 시작→종료 | drain 시간 |
|---|---:|---:|---:|---:|---:|---:|---:|
| RR | 1 | 608 / 547 / 345 | 6,252 / 17,124.6 | 15,002.7 | 147 | 689→0 | 75.63 s |
| RR | 2 | 600 / 764 / 136 | 4,903 / 15,668.1 | 15,000.9 | 78 | 663→0 | 72.25 s |
| RR | 3 | 617 / 790 / 93 | 4,460 / 13,910.2 | 15,000.2 | 73 | 709→0 | 76.72 s |
| RC | 1 | 614 / 551 / 335 | 5,944.5 / 18,378.4 | 15,003.4 | 80 | 705→0 | 76.74 s |
| RC | 2 | 617 / 758 / 125 | 5,149 / 14,241.4 | 15,000.5 | 90 | 700→0 | 75.61 s |
| RC | 3 | 631 / 786 / 83 | 5,262 / 14,704.5 | 14,984.3 | 143 | 732→0 | 80.01 s |

모든 drain이 제한 시간 이내에 끝났다. 시스템 오류는 83~345건으로 여섯 실행에서 반복됐고, k6 로그는 seat-map 요청 timeout을 기록했다. 모든 실행은 1,500개 여정을 종료하고 runner workload validation을 통과했다.

## Redis 및 MySQL 측정

| 격리 | 회차 | Redis hits / misses | Hit ratio | Evictions | Redis used_memory peak (bytes) | MySQL `Com_select` Δ / `Innodb_rows_read` Δ / `Com_update` Δ |
|---|---:|---:|---:|---:|---:|---:|
| RR | 1 | 3,360 / 1,877 | 64.2% | 0 | 1,897,184 | 20,795 / 925,274 / 4,919 |
| RR | 2 | 3,035 / 1,904 | 61.4% | 0 | 1,941,632 | 20,019 / 950,871 / 4,810 |
| RR | 3 | 3,041 / 1,940 | 61.1% | 0 | 1,889,240 | 20,294 / 986,921 / 4,904 |
| RC | 1 | 3,252 / 1,845 | 63.8% | 0 | 1,887,896 | 20,501 / 990,497 / 4,884 |
| RC | 2 | 3,054 / 1,888 | 61.8% | 0 | 1,964,048 | 20,502 / 918,324 / 4,936 |
| RC | 3 | 3,089 / 1,901 | 61.9% | 0 | 1,892,624 | 20,977 / 858,492 / 5,084 |

| 격리 | 회차 | `Innodb_buffer_pool_reads` Δ | `Innodb_os_log_written` Δ (bytes) | `Innodb_data_written` Δ (bytes) |
|---|---:|---:|---:|---:|
| RR | 1 | 2 | 14,746,624 | 165,733,376 |
| RR | 2 | 0 | 14,040,576 | 170,317,824 |
| RR | 3 | 0 | 13,707,264 | 166,303,232 |
| RC | 1 | 0 | 14,811,136 | 159,865,344 |
| RC | 2 | 0 | 14,365,696 | 170,387,968 |
| RC | 3 | 0 | 13,686,784 | 175,830,528 |

MySQL `Innodb_rows_read`는 858k~990k로 측정됐다. 이 Counter는 DB 전체 값이며 좌석 테이블 단독 값이 아니다. 물리 buffer-pool read delta는 0~2였고, 이를 전체 디스크 읽기가 없었다는 뜻으로 해석하지 않는다.

## 애플리케이션 자원 및 정합성

| 격리 | 회차 | Tomcat busy threads peak | Hikari active peak / pending peak |
|---|---:|---:|---:|
| RR | 1 | 200 | 11 / 0 |
| RR | 2 | 200 | 13 / 0 |
| RR | 3 | 200 | 9 / 0 |
| RC | 1 | 200 | 14 / 0 |
| RC | 2 | 200 | 22 / 4 |
| RC | 3 | 200 | 29 / 14 |

여섯 종료 시점 MySQL snapshot에서 좌석 1,000개가 `RESERVED`, 잠금 좌석 0개, 중복 초과판매 0건, 중복 reservation mapping 0건이었다. `oversell_invariant`와 `inventory_identity_invariant`가 통과했고, `seat_projection_job`은 각 실행에서 0건이 된 후 fixture cleanup이 시작됐다.

각 `seat-inventory.json`의 사후 좌석 API GET은 HTTP 403을 한 번씩 기록했다. MySQL snapshot은 별도로 성공했다. 이 API audit 권한 문제는 부하 구간 오류와 구분해 남긴다.

## 결과 해석과 한계

- k6 성공 예매 지연만 보면 후속 반영 비용이 빠진다. V3는 여기에 회차당 72.25~80.01초 drain을 더 기록해야 전체 쓰기 완료 시점을 볼 수 있다.
- Redis hit ratio는 61.1~64.2%였고 eviction은 없었다. `Innodb_rows_read`, `Com_select`, data-write bytes를 포함한 DB 비용은 최종 비교에서 V0~V2와 함께 평가해야 한다.
- 모든 회차에서 seat-map p95가 약 15초로 관측됐고 시스템 오류도 남았다. 높은 timeout 비율이 있는 상태에서 성공 요청 지연만으로 전략의 처리 능력을 판단하지 않는다.
- 정상 부하에서는 write-back 작업이 모두 DB에 반영되고 중복 판매가 관측되지 않았다. Redis 장애, worker crash, 네트워크 단절에 대한 내구성은 이 실행으로 검증되지 않았다.
- drain validator는 queue row count를 확인한다. 장애 주입 단계에서는 drain 외에도 MySQL 원장, Redis 상태, 미처리와 중복 반영 여부를 대사해야 한다.

## 원자료

OCI 프로젝트 루트: `/home/ubuntu/imticket-seat-cache-lab/`. 각 run의 report, k6 원자료, drain JSON, inventory DB snapshot은 각 결과 디렉터리에 보존했다.

- RR-1: `k6/results/20261215T190500.155032KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/`
- RR-2: `k6/results/20261215T190841.884537KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-02/`
- RR-3: `k6/results/20261215T191203.745010KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-03/`
- RC-1: `k6/results/20261215T191614.750299KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/`
- RC-2: `k6/results/20261215T191955.987528KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-02/`
- RC-3: `k6/results/20261215T192321.425323KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-03/`
- RR 계측: `seat-cache-observations/20261215T100409668906664Z-rerun-WRITE_BACK-RR-baseline/`
- RC 계측: `seat-cache-observations/20261215T101523994921423Z-rerun-WRITE_BACK-RC-baseline/`

## 다음 단계

V0~V4 성능 재측정은 완료됐다. 정상 부하 queue drain 결과를 Redis 유실이나 worker crash 이후 복구 보장으로 확대 해석하지 않는다.
