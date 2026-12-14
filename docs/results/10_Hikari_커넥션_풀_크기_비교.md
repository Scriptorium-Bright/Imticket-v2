# Hikari 커넥션 풀 크기 비교

측정일: 2026-12-04 (KST)

## 결론

3,000 VU, 1,500석 조건에서 풀 크기를 30에서 45, 60으로 높이면 Hikari 연결 획득 대기는 줄었다. 하지만 좌석 잠금 쿼리와 트랜잭션 p95는 길어졌다. 풀 60에서는 클라이언트가 본 선점 API p95가 18% 낮아졌지만, 좌석 잠금 점유 p95는 44%, 커밋 트랜잭션 p95는 44% 높아졌다. 예약 처리량도 세 설정이 비슷했다.

따라서 **풀 45는 이득이 확인되지 않았고, 풀 60은 대기 위치를 Hikari에서 MySQL의 동시 실행·잠금 경합 쪽으로 옮겼을 가능성이 크다.** 선점 API p95만 보면 풀 60이 유망하지만, 사전에 정한 좌석 잠금 p95 20% 개선 기준을 통과하지 못했다. 기본값은 30으로 두는 편을 권한다. 풀 60을 채택하려면 DB 자원·잠금 경합·콜드 스타트 연결 생성까지 포함한 별도 검증이 필요하다.

## 조건과 판정 기준

| 항목 | 값 |
|---|---|
| 부하 | musical-high, 재선택, 3,000 VU, VU당 1 Journey |
| 재고 | 실행마다 1,500석을 AVAILABLE로 초기화 |
| 대기열 | X=200 active permit, Y=300 admission/s |
| 앱·DB | OCI의 단일 앱 인스턴스 및 MySQL, DB `max_connections=151` |
| 변경값 | `DB_POOL_MAX_SIZE=30`, `45`, `60` |
| 비교 | 풀별 안정화 워밍업 뒤 유효 측정 3회 |
| 종료 기준 | Journey 3,000개 완료, 시스템 실패·dropped·guard 0, DB 예약 좌석 1,500, 초과 판매 0 |
| 성능 수용 기준 | 좌석 잠금 점유 p95 20% 이상 감소, 선점 API p95 악화 및 무결성 오류 없음 |

세 풀 설정 모두 측정 3회가 기능 종료 기준을 통과했다. 다만 풀 크기를 높였을 때 좌석 잠금 점유 p95가 감소하지 않아 성능 수용 기준은 통과하지 못했다. DB 연결 한도는 이 테스트용 단일 앱에서 확인한 값이며, 다중 앱 인스턴스 운영 시 풀 총합을 따로 산정해야 한다.

## 반복 결과

각 셀은 3회 실행의 중앙값이며 괄호는 실행별 최솟값–최댓값이다. p95는 실행 구간의 rolling histogram p95 중앙값이고 Hikari 획득 시간은 평균이다.

| 풀 최대 | Hikari 획득 평균 | Pending 최대 | 좌석 잠금 쿼리 p95 | 잠금 이후 커밋 p95 | 저장 호출 p95 | 커밋 트랜잭션 p95 | 선점 API p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 30 | 119.4ms (106.1–166.7) | 96 (86–116) | 53.0ms (48.3–84.4) | 139.7ms (132.2–169.5) | 64.3ms (62.1–81.3) | 175.6ms (158.1–213.8) | 1,153ms (1,140–1,405) |
| 45 | 51.9ms (39.1–55.9) | 62 (49–69) | 111.0ms (87.9–122.5) | 189.6ms (183.0–208.1) | 87.3ms (87.3–100.4) | 233.3ms (224.6–260.4) | 1,169ms (1,157–1,171) |
| 60 | 11.0ms (8.5–12.8) | 3 (3–41) | 87.5ms (83.5–102.5) | 200.9ms (197.5–216.1) | 102.8ms (100.3–105.4) | 252.1ms (248.9–275.1) | 946ms (831–948) |

풀 30 대비 중앙값 변화는 다음과 같다.

| 풀 크기 | Hikari 획득 평균 | 잠금 이후 커밋 p95 | 트랜잭션 p95 | 선점 API p95 |
|---:|---:|---:|---:|---:|
| 45 | -56.5% | +35.7% | +32.9% | +1.3% |
| 60 | -90.8% | +43.8% | +43.6% | -18.0% |

풀 45는 Hikari 대기와 pending을 줄였지만 API p95 개선이 없었고 좌석 잠금·트랜잭션 지표가 악화됐다. 풀 60은 선점 API p95를 낮추는 동시에 트랜잭션 안의 처리 구간을 늘렸다. 특히 `SELECT ... FOR UPDATE` p95는 풀 30보다 두 설정에서 모두 길었다. 더 많은 커넥션이 같은 좌석 행을 더 많이 동시에 건드리면서 DB 경합이 커졌을 가능성과 일치한다. 세 번의 관측만으로 인과를 확정할 수는 없다.

## 유효성 및 콜드 스타트

각 풀의 유효 측정 3회는 모두 Journey 3,000/3,000, 시스템 실패 0, dropped iteration 0, guard 종료 0이었다. DB snapshot에서 RESERVED 1,500석, 고유 확정 좌석 1,500개, 초과 판매 0을 확인했다.

| 풀 | 실행 | 처리 |
|---:|---|---|
| 30 | Run01–03 | 기존 기준 측정 3회 |
| 45 | [Run24](../../k6/results/20261204T234132.155516KST_musical-high_target-vu-3000_reselection_run-24/report.md) | 앱 재기동 후 첫 시도. queue join 요청 한 건이 부하 발생기에서 timeout되어 3,000 시작 요건을 채우지 못했다. OCI Nginx에는 해당 요청이 남지 않아 성능 측정에서 제외했다. |
| 45 | [Run25](../../k6/results/20261204T234348.742788KST_musical-high_target-vu-3000_reselection_run-25/report.md) | 유효 워밍업 |
| 45 | Run26–28 | 유효 측정 3회 |
| 60 | [Run29](../../k6/results/20261204T234857.794551KST_musical-high_target-vu-3000_reselection_run-29/report.md) | 첫 고부하 시도에서 Hikari 획득 timeout 5건, 예약 좌석 1,497개로 검증 실패. 앱 기동 직후 풀 연결이 23–34개까지 생성되는 동안 대기자가 110–150명 관측됐다. 측정에서 제외했다. |
| 60 | [Run30](../../k6/results/20261204T235114.336570KST_musical-high_target-vu-3000_reselection_run-30/report.md) | 유효 워밍업 |
| 60 | Run31–33 | 유효 측정 3회 |

Run29는 단순히 결과가 나쁜 실행이라서 버린 것이 아니다. 풀 60의 콜드 스타트에서 실제로 나타난 운영 위험으로 따로 기록한다. 풀 최대치 상향만으로 기동 직후 연결이 즉시 준비되지는 않았다.

## Hikari timeout 대응과 예매 회귀

기본 앱 설정은 pool max 30, min idle 5, connection timeout 3초다. 콜드 스타트 중 연결을 확보하지 못하면 Spring JDBC의 `DataAccessResourceFailureException` 또는 트랜잭션 시작 실패가 발생할 수 있다. 이를 일반 500으로 남기지 않고 `GlobalExceptionHandler`에서 HTTP 503 `DATABASE_UNAVAILABLE` 및 `Retry-After: 1`로 응답하도록 했다. 내부 DB 예외 메시지는 응답 본문에 노출하지 않고 서버 로그에 남긴다. 예약 재시도는 같은 idempotency key를 사용해야 하며 서버가 자동 재시도하지 않는다.

`HikariTimeoutHandlingIntegrationTest`는 풀 크기 1에서 유일한 커넥션을 점유하고 HTTP 요청을 보내 timeout을 재현했다. 요청은 503을 받았고, 커넥션을 반환한 뒤 후속 요청은 200으로 회복했다. 별도로 `ReservationPaymentFlowIntegrationTest` 6개 시나리오를 포함해 `./gradlew test --rerun-tasks` 전체 테스트 8개가 통과했다.

이 처리는 timeout의 응답을 명확히 하지만 콜드 스타트 연결 생성 지연 자체를 없애지는 않는다. 따라서 OCI Run29에서 본 풀 생성 지연은 여전히 기동 직후 부하·readiness 운영에서 다뤄야 한다. 이번 검증은 새 exception mapping을 로컬 H2/Hikari 통합 테스트로 확인했고 OCI 앱에는 재배포하지 않았다.

## 판정과 다음 단계

이번 실험은 Hikari pending을 줄이는 것이 DB 전체 처리량을 바로 높이는 것은 아니라는 점을 보여준다. 풀 45는 적용할 이유가 확인되지 않았다. 풀 60은 API p95의 개선 신호가 있으나, 좌석 잠금 점유·트랜잭션 p95 악화와 콜드 스타트 timeout 때문에 현재 기본값으로 권하지 않는다. 지금은 `DB_POOL_MAX_SIZE=30`으로 복구했다.

다음에 더 확인한다면 풀 크기만 한 번 더 키우기보다 MySQL CPU·디스크·lock wait와 좌석별 동시 요청 수를 함께 수집해 경합 원인을 구분하고, 콜드 스타트 직후에도 성공하는지 포함해 재시험해야 한다. 별도 풀 크기별 측정 결과는 [`pool-metric-summary.json`](../../k6/results/20261204T_seat-reservation-optimization/pool-metric-summary.json)에 저장했다.

## 실행 원자료

- 풀 30 기준: [Run01](../../k6/results/20261204T221637.794697KST_musical-high_target-vu-3000_reselection_run-01/report.md), [Run02](../../k6/results/20261204T221910.930299KST_musical-high_target-vu-3000_reselection_run-02/report.md), [Run03](../../k6/results/20261204T222144.523152KST_musical-high_target-vu-3000_reselection_run-03/report.md)
- 풀 45 측정: [Run26](../../k6/results/20261204T234507.016970KST_musical-high_target-vu-3000_reselection_run-26/report.md), [Run27](../../k6/results/20261204T234615.240123KST_musical-high_target-vu-3000_reselection_run-27/report.md), [Run28](../../k6/results/20261204T234720.296538KST_musical-high_target-vu-3000_reselection_run-28/report.md)
- 풀 60 측정: [Run31](../../k6/results/20261204T235234.650742KST_musical-high_target-vu-3000_reselection_run-31/report.md), [Run32](../../k6/results/20261204T235346.382129KST_musical-high_target-vu-3000_reselection_run-32/report.md), [Run33](../../k6/results/20261204T235451.201196KST_musical-high_target-vu-3000_reselection_run-33/report.md)
