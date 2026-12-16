# Phase 1 재측정 Exec · 1,000석 / 1,500명

## 상태

V0~V4의 1,000석·1,500명 재측정이 `REPEATABLE READ`와 `READ COMMITTED` 각각 3회씩 완료됐다. 이 문서는 V0 원자료와 기준 결과를 보존한다. 통합 결과는 [재측정 비교](P1_Rerun_1000_1500_Comparison.md)에서 확인하고, 장애 내성 평가와 섞지 않는다.

OCI에서 V0 RC 실행 프로세스는 정상 종료됐다. 실행 원자료와 DB 대사 결과는 OCI에 보존했다. V1~V4 재측정은 아직 실행하지 않았다.

## 실험 조건

- 좌석 1,000개, 예매 여정 1,500개, 목표 VU 1,500
- queue admission 25/s, Nginx seat-map limit 25/s, queue join limit 200/s
- 기존 대기열 Redis와 queue 정책 유지, Fake PG 사용
- 요청 좌석 수 분포 1석/2석/3석 = 50%/35%/15%, hot-seat 비율 20%, hot traffic 65%
- 사용자 포기 없음. `SEAT_UNAVAILABLE`이면 좌석 지도를 다시 읽고 같은 수량을 재선택
- 요청 수량을 채울 좌석이 없을 때 정상 매진 처리. 5xx, timeout 등 시스템 오류는 경합 재시도에서 제외
- 앱 DB 세션 격리 확인: RR baseline 그룹은 각 5개 세션 모두 `REPEATABLE-READ`, RC baseline 그룹은 5개 세션 모두 `READ-COMMITTED`

## 실행 결과

각 행의 `완료 / 매진 / 시스템 오류`는 1,500개 여정의 최종 분류다. 결제 승인 수와 DB 확정 예매 수는 일치했다. 좌석 수와 중복 여부는 k6 카운터가 아닌 실행 종료 후 MySQL snapshot을 기준으로 적었다.

| 반복 | 결과 디렉터리 ID | 완료 / 매진 / 시스템 오류 | 결제 승인 / DB 확정 예매 | DB 확정 좌석 / 잠금 좌석 | 중복 초과판매 | 충돌 재선택 | 완료 여정 시간 p50 / p95 |
|---|---|---:|---:|---:|---:|---:|---:|
| RR-1 | `20261215T175002.512709KST…run-01` | 553 / 714 / 233 | 574 / 574 | 911 / 89 | 0 | 575 | 9,942 / 20,768 ms |
| RR-2 | `20261215T175705.546555KST…run-01` | 567 / 744 / 189 | 586 / 586 | 933 / 67 | 0 | 531 | 10,240 / 23,334.9 ms |
| RR-3 | `20261215T175933.502163KST…run-02` | 629 / 871 / 0 | 629 / 629 | 1,000 / 0 | 0 | 332 | 6,608 / 14,460.8 ms |

## V0 · READ COMMITTED

| 반복 | 결과 디렉터리 ID | 완료 / 매진 / 시스템 오류 | 결제 승인 / DB 확정 예매 | DB 확정 좌석 / 잠금 좌석 | 중복 초과판매 | 충돌 재선택 | 완료 여정 시간 p50 / p95 |
|---|---|---:|---:|---:|---:|---:|---:|
| RC-1 | `20261215T181151.047167KST…run-01` | 541 / 708 / 251 | 554 / 554 | 887 / 113 | 0 | 508 | 10,032 / 19,621 ms |
| RC-2 | `20261215T181417.803849KST…run-02` | 639 / 860 / 1 | 640 / 640 | 1,000 / 0 | 0 | 343 | 7,007 / 15,036 ms |
| RC-3 | `20261215T181630.051271KST…run-03` | 616 / 884 / 0 | 616 / 616 | 1,000 / 0 | 0 | 229 | 5,380.5 / 11,090 ms |

RC 세 반복 모두 runner의 workload validation을 통과했고 MySQL 대사에서 좌석 수 1,000개, 초과판매 0건, 중복 좌석 매핑 0건이 확인됐다. RR과 같이 RC-1/2에서 시스템 오류와 k6 완료 카운터 차이가 나타났고, RC-3는 오류 없이 1,000석 전부 확정됐다. 세 RC inventory artifact에도 사후 좌석 API GET 1건씩 HTTP 403이 기록됐으나 MySQL snapshot 대사는 성공했다.

- 세 번 모두 1,500 여정이 시작되고 종료됐다. RR-3는 1,500명 모두 대기열에 입장했고, 629건이 예매·결제 확정, 871건이 매진으로 끝났으며 시스템 오류는 0건이었다.
- 각 MySQL 대사에서 좌석 수는 1,000개였고 중복 초과판매와 중복 좌석 매핑은 0건이었다. `oversell_invariant`와 `inventory_identity_invariant`가 세 실행 모두 통과했다.
- RR-1과 RR-2는 각각 시스템 오류 233건, 189건을 기록했다. 당시 애플리케이션 로그에는 HikariCP connection acquisition timeout에 따른 HTTP 503이 기록됐다. 이를 정상 매진이나 좌석 충돌로 세지 않았다.
- `booking_completed` k6 카운터는 RR-1/2에서 DB 확정 예매보다 각각 21건/19건 적었다. 반면 `payment_applied`는 DB 확정 예매와 일치했다. `seats_confirmed` k6 카운터도 DB 좌석 수와 차이가 있어, 후속 비교에서는 이 카운터를 정합성 근거로 사용하지 않는다.
- RR-3의 inventory artifact에는 좌석 API 조회 1건의 HTTP 403이 별도 기록되어 있다. MySQL read-only snapshot은 성공했고 DB 정합성 대사에는 영향을 주지 않았다. API inventory 수집 실패 원인은 부하 비교 전에 확인한다.

## 결과 해석 및 한계

여섯 실행의 DB snapshot에서는 중복 판매가 관측되지 않았다. RR-3, RC-2, RC-3에서 좌석 1,000개 전부가 확정됐다. RR-1/2와 RC-1은 시스템 오류가 많았고 RC-2에서도 1건이 발생했다. k6 완료 카운터와 DB 확정 건수도 일부 실행에서 달라 여섯 점의 단순 평균을 대표 성능으로 해석하지 않는다. 오류율과 성공 여정 지연을 나눠 보고, 전략 비교 전 카운터 의미를 정리한다.

이 실행 자료는 V0 / RR 및 V0 / RC 기준선이다. V1~V4의 같은 조건 결과와 나란히 통합 비교했으며, DB snapshot에서 중복이 없었다는 관측도 장애 상황의 무손실 보장을 뜻하지 않는다.

## 원자료 위치

OCI 프로젝트 경로: `/home/ubuntu/imticket-seat-cache-lab/`

- RR-1: `k6/results/20261215T175002.512709KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/`
- RR-2: `k6/results/20261215T175705.546555KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/`
- RR-3: `k6/results/20261215T175933.502163KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-02/`
- RC-1: `k6/results/20261215T181151.047167KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-01/`
- RC-2: `k6/results/20261215T181417.803849KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-02/`
- RC-3: `k6/results/20261215T181630.051271KST_seat-cache-rerun-1000-1500_target-vu-1500_reselection_run-03/`
- 각 디렉터리의 `k6-summary.txt`, `report.md`, `run-metadata.json`, `seat-inventory.json`, `seat-inventory-db-snapshot.json`을 보존했다.
- RR 앱 세션 확인: `seat-cache-observations/20261215T084913248387357Z-rerun-OFF-RR-baseline/app-session-isolation.tsv` 및 `seat-cache-observations/20261215T085616844773815Z-rerun-OFF-RR-baseline/app-session-isolation.tsv` (각각 `5 REPEATABLE-READ`)
- RC 앱 세션 확인: `seat-cache-observations/20261215T091102176298733Z-rerun-OFF-RC-baseline/app-session-isolation.tsv` (`5 READ-COMMITTED`)

## 다음 단계

성능 재측정 30회는 완료됐다. 각 전략의 실제 실패 경계와 복구 보장 범위는 [장애 내성 분석](../cache-architecture/README.md)에서 따로 검증한다.
