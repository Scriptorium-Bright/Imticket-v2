# Phase 1 재측정 Exec · V1 Cache-Aside · 1,000석 / 1,500명

## 상태

V1 Cache-Aside를 `REPEATABLE READ`와 `READ COMMITTED`에서 각각 3회 측정했다. 여섯 실행의 workload validation과 MySQL 좌석 대사가 완료됐다. 통합 결과는 [재측정 비교](P1_Rerun_1000_1500_Comparison.md)에 있으며, 다음은 성능 기록과 분리된 장애 내성 검증이다.

## 조건

- [공통 재측정 Plan](P1_Rerun_1000_1500_Plan.md)의 1,000석·1,500명 부하, 대기열, 요청 분포, 재선택 정책을 적용했다.
- 애플리케이션은 `CACHE_ASIDE`, TTL 2초로 실행했다. Queue Redis와 좌석 Redis를 분리했다.
- 좌석 Redis: 128 MiB maxmemory, `allkeys-lru`, AOF 비활성, eviction 카운터 측정.
- MySQL, Redis, Prometheus 계측은 각 k6 프로세스 시작·종료 시각에 가까운 5초 scrape 지점을 사용해 Counter delta를 계산했다. DB Counter는 전체 서버 값이며 좌석 테이블에 한정되지 않는다.
- 성공 예매 p50/p95와 seat-map p95는 k6 측정값이다. 시스템 오류를 좌석 충돌로 재시도하지 않았다.

## API 실행 결과

완료 / 매진 / 시스템 오류의 합은 매회 1,500이다. 완료 여정 지연은 성공 예매 API 여정 기준이다.

| 격리 | 회차 | 완료 / 매진 / 시스템 오류 | 성공 예매 p50 / p95 (ms) | seat-map p95 (ms) | 좌석 충돌 재선택 |
|---|---:|---:|---:|---:|---:|
| RR | 1 | 603 / 624 / 273 | 5,222 / 16,967.9 | 15,001.5 | 129 |
| RR | 2 | 629 / 842 / 29 | 5,493 / 16,970.6 | 9,878.6 | 308 |
| RR | 3 | 618 / 882 / 0 | 5,188.5 / 13,225.8 | 10,129.0 | 230 |
| RC | 1 | 620 / 668 / 212 | 6,444.5 / 16,136.1 | 15,001.5 | 219 |
| RC | 2 | 616 / 832 / 52 | 4,817.5 / 14,250.0 | 13,182.3 | 124 |
| RC | 3 | 614 / 882 / 4 | 5,208 / 13,219.4 | 10,729.9 | 132 |

여섯 실행 모두 1,500개 여정이 시작·종료되고 runner validation이 통과했다. 시스템 오류 로그는 대부분 seat-map의 15초 요청 timeout으로 분류됐다. RR/RC의 반복별 오류 수가 크게 달라 단일 평균을 대표값으로 쓰지 않는다.

## Redis 및 MySQL 측정

좌석 Redis hit ratio는 각 k6 시간 구간의 keyspace hit/miss Counter delta로 계산했다. 메모리는 구간 내 sampled `used_memory` 최댓값이다.

| 격리 | 회차 | Redis hits / misses | Hit ratio | Evictions | Redis used_memory peak (bytes) | MySQL `Com_select` Δ / `Innodb_rows_read` Δ / `Com_update` Δ |
|---|---:|---:|---:|---:|---:|---:|
| RR | 1 | 2,118 / 1,468 | 59.1% | 0 | 1,772,368 | 15,558 / 511,711 / 5,747 |
| RR | 2 | 2,211 / 1,280 | 63.3% | 0 | 1,887,800 | 16,751 / 428,487 / 6,082 |
| RR | 3 | 2,138 / 1,196 | 64.1% | 0 | 1,793,744 | 16,076 / 429,658 / 5,938 |
| RC | 1 | 2,198 / 1,471 | 59.9% | 0 | 1,888,024 | 16,374 / 501,691 / 5,939 |
| RC | 2 | 2,071 / 1,271 | 62.0% | 0 | 1,888,496 | 15,654 / 470,015 / 5,820 |
| RC | 3 | 2,045 / 1,201 | 63.0% | 0 | 1,776,800 | 15,571 / 436,027 / 5,816 |

| 격리 | 회차 | `Innodb_buffer_pool_reads` Δ | `Innodb_os_log_written` Δ (bytes) | `Innodb_data_written` Δ (bytes) |
|---|---:|---:|---:|---:|
| RR | 1 | 6 | 13,812,736 | 121,048,576 |
| RR | 2 | 1 | 13,711,872 | 141,628,928 |
| RR | 3 | 0 | 12,772,864 | 139,644,928 |
| RC | 1 | 2 | 14,233,088 | 136,011,776 |
| RC | 2 | 0 | 13,980,160 | 136,753,152 |
| RC | 3 | 1 | 13,467,648 | 137,373,184 |

`Innodb_buffer_pool_reads`는 buffer pool miss에 의해 발생한 물리 읽기 Counter delta다. SQL 실행 횟수와 물리 디스크 I/O는 같은 지표로 해석하지 않는다. 전체 `iostat`, MySQL status, Redis sampled series와 Prometheus report는 아래 원자료에 보존했다.

## 애플리케이션 자원 및 정합성

Prometheus collection은 여섯 실행 모두 수집됐고, Tomcat busy thread와 Hikari active/pending series가 다중 표본으로 확인됐다.

| 격리 | 회차 | Tomcat busy threads peak | Hikari active peak / pending peak |
|---|---:|---:|---:|
| RR | 1 | 200 | 15 / 0 |
| RR | 2 | 162 | 30 / 11 |
| RR | 3 | 147 | 29 / 22 |
| RC | 1 | 200 | 20 / 0 |
| RC | 2 | 191 | 17 / 0 |
| RC | 3 | 175 | 18 / 0 |

각 run의 MySQL read-only inventory snapshot에서 좌석 1,000개가 모두 `RESERVED`, 잠금 좌석 0개, 중복 초과판매 0건, 중복 reservation mapping 0건으로 확인됐다. `oversell_invariant`와 `inventory_identity_invariant`는 전부 통과했고, DB 확정 예매 수는 `payment_applied`와 일치했다.

각 `seat-inventory.json`의 별도 API 조회는 사후 GET 1건에서 HTTP 403으로 실패했다. API inventory의 이 오류는 부하 구간이 끝난 뒤 발생했으며 MySQL snapshot은 정상 완료됐다. API 사후 대사 권한 문제는 별도 계측 결함으로 남긴다.

## 결과 해석과 한계

- 확인한 Redis hit ratio는 59.1~64.1%이고 eviction은 없었다. 이 결과는 cache-aside가 좌석 조회를 Redis에서 처리한 사실을 보여주지만, V0 대비 DB나 지연 감소를 단독으로 입증하지는 않는다.
- seat-map p95는 9.88~15.00초였고 RR/RC 모두 시스템 오류가 반복됐다. 높은 동시 부하에서 좌석 지도 API가 주요 병목 후보로 보인다. 다만 k6와 애플리케이션이 같은 OCI 호스트에서 동작하므로 호스트 자원 경합이 포함돼 있다.
- 좌석 정합성은 여섯 snapshot에서 통과했다. 이는 해당 무장애 부하 실행의 결과이며 Redis 장애나 비동기 복구까지 보장하지 않는다.
- Prometheus에서 Hikari acquisition histogram, DB lock wait, MySQL Host, OCI Host, deadlocked thread 지표는 수집할 수 없었다. 각 run의 k6 report는 API 403 및 Prometheus collection detail을 보존한다.

## 원자료

OCI 프로젝트 루트는 `/home/ubuntu/imticket-seat-cache-lab/`이다. 각 디렉터리의 `report.md`, `k6-summary.txt`, `k6-points.json`, `run-metadata.json`, `seat-inventory.json`, `seat-inventory-db-snapshot.json`을 보존했다.

- RR-1: `k6/results/20261215T182328.533083KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/`
- RR-2: `k6/results/20261215T182550.679040KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-02/`
- RR-3: `k6/results/20261215T182807.755709KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-03/`
- RC-1: `k6/results/20261215T183104.467961KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/`
- RC-2: `k6/results/20261215T183329.865763KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-02/`
- RC-3: `k6/results/20261215T183536.048914KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-03/`
- RR 외부 계측: `seat-cache-observations/20261215T092237286283975Z-rerun-CACHE_ASIDE-RR-baseline/` 및 하위 `20261215T092237893277254Z-baseline/`
- RC 외부 계측: `seat-cache-observations/20261215T093013864164090Z-rerun-CACHE_ASIDE-RC-baseline/` 및 하위 `20261215T093014467502734Z-baseline/`

## 다음 단계

V0~V4 성능 재측정은 완료됐다. V1의 정상 부하 결과는 cache 장애와 stale-fill 경계에 대한 검증으로 확대 해석하지 않는다.
