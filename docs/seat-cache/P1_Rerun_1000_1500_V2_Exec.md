# Phase 1 재측정 Exec · V2 Write-Through · 1,000석 / 1,500명

## 상태

V2 Write-Through를 RR과 RC 각각 3회 측정했다. 여섯 실행 모두 workload validation과 MySQL 좌석 대사를 통과했다. 통합 결과는 [재측정 비교](P1_Rerun_1000_1500_Comparison.md)에 있으며, 다음은 성능 기록과 분리된 장애 내성 검증이다.

## 조건

- [공통 재측정 Plan](P1_Rerun_1000_1500_Plan.md)의 동일한 1,000석·1,500명 workload, 대기열 rate, 요청 분포, 재선택 정책을 적용했다.
- 애플리케이션은 `WRITE_THROUGH`, TTL 2초로 실행했다. Queue Redis와 좌석 Redis를 분리했다.
- 좌석 Redis 설정: 128 MiB maxmemory, `allkeys-lru`, AOF 비활성.
- Redis/MySQL Counter는 k6 구간 전후의 가장 가까운 5초 scrape 표본으로 delta를 계산했다. MySQL Counter는 좌석 테이블만의 값이 아니라 서버 전체 값이다.
- p50/p95는 k6 성공 예매 여정 기준이고 seat-map p95는 해당 API 요청 기준이다. 시스템 오류는 seat conflict 재시도로 계산하지 않았다.

## API 실행 결과

각 실행의 완료 / 매진 / 시스템 오류 합계는 1,500이다.

| 격리 | 회차 | 완료 / 매진 / 시스템 오류 | 성공 예매 p50 / p95 (ms) | seat-map p95 (ms) | 좌석 충돌 재선택 |
|---|---:|---:|---:|---:|---:|
| RR | 1 | 630 / 641 / 229 | 4,628 / 17,776.4 | 15,007.6 | 260 |
| RR | 2 | 631 / 869 / 0 | 5,924 / 18,509.0 | 7,160.9 | 413 |
| RR | 3 | 618 / 882 / 0 | 5,596 / 14,412.9 | 7,142.4 | 338 |
| RC | 1 | 609 / 671 / 220 | 4,799 / 14,347.2 | 15,002.3 | 220 |
| RC | 2 | 614 / 886 / 0 | 6,303.5 / 16,530.5 | 7,764.5 | 399 |
| RC | 3 | 619 / 881 / 0 | 6,013 / 14,386.2 | 6,960.0 | 315 |

시스템 오류 229건과 220건은 각 격리 수준의 첫 실행에 집중됐고, 로그상 좌석 지도 API timeout으로 관측됐다. 나머지 네 실행은 시스템 오류 0건이었다. 모든 실행에서 1,500 여정이 종료됐고 안전 watchdog 종료는 없었다.

## Redis 및 MySQL 측정

Hit ratio는 좌석 Redis `keyspace_hits`와 `keyspace_misses`의 run-window delta로 계산했다. `used_memory`는 5초 표본에서 실행 구간 중 최댓값이다.

| 격리 | 회차 | Redis hits / misses | Hit ratio | Evictions | Redis used_memory peak (bytes) | MySQL `Com_select` Δ / `Innodb_rows_read` Δ / `Com_update` Δ |
|---|---:|---:|---:|---:|---:|---:|
| RR | 1 | 4,311 / 1,481 | 74.4% | 0 | 3,692,872 | 16,140 / 248,204 / 6,040 |
| RR | 2 | 4,530 / 1,346 | 77.1% | 0 | 2,998,120 | 16,852 / 152,287 / 6,199 |
| RR | 3 | 4,608 / 1,058 | 81.3% | 0 | 3,474,184 | 16,336 / 138,457 / 6,046 |
| RC | 1 | 4,194 / 1,482 | 73.9% | 0 | 2,980,952 | 15,579 / 281,539 / 5,874 |
| RC | 2 | 4,485 / 1,324 | 77.2% | 0 | 3,001,048 | 16,386 / 143,740 / 6,083 |
| RC | 3 | 4,629 / 957 | 82.9% | 0 | 3,456,864 | 16,147 / 113,305 / 6,029 |

| 격리 | 회차 | `Innodb_buffer_pool_reads` Δ | `Innodb_os_log_written` Δ (bytes) | `Innodb_data_written` Δ (bytes) |
|---|---:|---:|---:|---:|
| RR | 1 | 0 | 14,934,016 | 144,103,424 |
| RR | 2 | 0 | 14,490,624 | 155,776,000 |
| RR | 3 | 0 | 14,425,088 | 154,015,744 |
| RC | 1 | 0 | 14,333,952 | 149,833,728 |
| RC | 2 | 0 | 13,707,264 | 155,446,784 |
| RC | 3 | 0 | 13,827,584 | 149,042,176 |

## 애플리케이션 자원 및 정합성

각 run의 Prometheus report에서 관측한 peak다.

| 격리 | 회차 | Tomcat busy threads peak | Hikari active peak / pending peak |
|---|---:|---:|---:|
| RR | 1 | 200 | 30 / 18 |
| RR | 2 | 179 | 30 / 77 |
| RR | 3 | 131 | 29 / 68 |
| RC | 1 | 200 | 29 / 28 |
| RC | 2 | 162 | 30 / 58 |
| RC | 3 | 100 | 30 / 51 |

여섯 MySQL snapshot 모두 좌석 1,000개가 `RESERVED`, 잠금 좌석 0개, 중복 초과판매 0건, 중복 reservation mapping 0건으로 확인됐다. `oversell_invariant` 및 `inventory_identity_invariant`가 통과했고, DB 확정 예매 건수는 `payment_applied`와 일치했다.

각 `seat-inventory.json`은 실행 후 좌석 API GET 1건에서 HTTP 403을 기록했다. MySQL read-only snapshot은 별도로 성공했다. 이는 부하 시간대의 결과가 아닌 사후 API audit 권한 문제다.

## 결과 해석과 한계

- 좌석 Redis hit ratio는 73.9~82.9%였고 eviction은 0건이었다. 같은 부하에서 측정한 V1 Cache-Aside의 hit ratio보다 높았으며, V2의 `Innodb_rows_read` delta는 실행별 113k~282k 범위였다. 이는 이번 실행의 관측값이며, 아직 최종 전략 채택 근거는 아니다.
- seat-map p95는 일부 실행에서 약 15초였고 다른 실행은 약 7초였다. 첫 RR/RC 실행에서 timeout이 집중됐다. 반복별 변동이 커서 성공 요청의 지연만으로 비교하지 않는다.
- Hikari pending peak는 최대 77이었다. Hikari acquisition histogram과 DB lock wait collector는 사용할 수 없어, pending의 지속 시간 및 정확한 acquisition latency는 알 수 없다.
- Prometheus reports와 `iostat` 원자료는 보존했지만 OCI Host/MySQL Host 및 DB lock wait 일부 collector는 비어 있다. buffer-pool physical read delta 0을 전체 저장소의 디스크 read 0으로 확대 해석하지 않는다.
- 장애 주입 및 Redis와 MySQL 사이 쓰기 실패는 이 부하 실행에서 다루지 않았다. 정합성 결과는 정상 부하 실행의 관측 범위에 한정된다.

## 원자료

OCI 루트: `/home/ubuntu/imticket-seat-cache-lab/`. 각 결과 디렉터리에 `report.md`, `k6-summary.txt`, `k6-points.json`, `run-metadata.json`, `seat-inventory.json`, `seat-inventory-db-snapshot.json`이 있다.

- RR-1: `k6/results/20261215T184550.169713KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/`
- RR-2: `k6/results/20261215T184809.469929KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-02/`
- RR-3: `k6/results/20261215T185026.510213KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-03/`
- RC-1: `k6/results/20261215T185327.936455KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/`
- RC-2: `k6/results/20261215T185545.581550KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-02/`
- RC-3: `k6/results/20261215T185800.554136KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-03/`
- RR 계측: `seat-cache-observations/20261215T094500183724270Z-rerun-WRITE_THROUGH-RR-baseline/`
- RC 계측: `seat-cache-observations/20261215T095237897520078Z-rerun-WRITE_THROUGH-RC-baseline/`

## 다음 단계

V0~V4 성능 재측정은 완료됐다. V2 정상 부하 결과는 DB commit 후 Redis 갱신 실패 상황의 정합성까지 보장하지 않는다.
