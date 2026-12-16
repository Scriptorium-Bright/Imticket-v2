# 최종 평가 기준

본 기준은 장애 실험 시작 전에 고정한다. 사용자 요구의 가중치와 안전조건을 그대로 적용한다. 측정값이 없거나 재현 증거가 부족한 항목을 0점 또는 pass로 바꾸지 않는다.

## 필수 hard gate

다음 중 하나라도 발생하면 후보에서 제외한다. 재현이 아니라도 확정 예매 원장, 중복 좌석 매핑, 추적 불가능한 결제, 업무 불변식 위반, 복구 불능 상태가 관측되면 fail이다. 실행하지 않았거나 로그가 없어 판단할 수 없으면 `HOLD / Unverified`다.

- 중복 예매·좌석 초과판매가 0건
- 확정 예약/결제의 영구 유실이 0건
- 성공 응답 후 복구 불가능한 예약 유실이 0건
- 추적 불가능한 PG 승인·결제가 0건
- recovery 종료 후 미해결 업무 데이터 불일치가 0건

캐시 화면 상태가 짧게 stale한 것은 업무 원장 손상과 별도로 재고/요구 계약에 따라 기록한다. stale 상태가 좌석 중복 판매를 허용하면 hard gate failure다.

## Balanced 가중치

| 항목 | 가중치 |
|---|---:|
| Data Integrity & Consistency | 25% |
| Fault Tolerance | 20% |
| Performance | 20% |
| Availability | 10% |
| Recoverability | 10% |
| Resource Efficiency | 10% |
| Operability & Maintainability | 5% |

hard gate를 통과한 버전에만 가중합을 계산한다. `score = Σ(weight_i × score_i) / 100`. 근거 부족 항목은 `N/A`로 두고, 기본 총점은 발행하지 않는다. 최종 판정에 필요한 범위를 충분히 검증하지 못했다면 점수 계산을 보류한다.

## 지표 및 정규화

| 항목 | 관측 값 | score 방법 |
|---|---|---|
| Integrity & Consistency | I01~I08 위반, stale 반환 및 지속시간, 복구 이후 잔존 mismatch, PG 대사 | hard gate 통과 후에도 적용 가능한 필수 scenario의 증거 완전성과 위반 건수로 사전 고정 rubric(100: 3회 이상 모든 적용 경계에서 위반 없음; 75: 일부 비핵심 경계 미실행; 그 미만/미검증: hold). 위반 발생은 hard gate와 분리 점수로 보상하지 않음 |
| Fault Tolerance | fault 중 request success/fail-closed, 기능 범위, 영향 전파, 기준 throughput 감소 | 적용 가능한 fault×3회 중 사전에 정의한 안전 반응을 만족한 비율 ×100. 단순히 서버가 살아 있는 것만으로 pass하지 않음 |
| Performance | V0~V4의 completed booking throughput, booking p95, seat-map p95, timeout/system error | 동일 RR/RC profile 내 V0를 기준으로 각 실행 중앙값의 baseline 상대 비율을 계산한다. `performance index = 100 × (throughput_ratio × min(1, V0_p95/candidate_p95) × success_ratio)^(1/3)`, 상한 100. 성공률은 `1 - system_error_journeys/1500`. hard errors와 측정한 오류를 숨기지 않고 지수와 raw metrics를 함께 제시 |
| Availability | 정상/장애/복구 요청 성공률, 장애 영향 범위 | 각 phase에서 완료 또는 사전에 정의한 안전 거절 비율. numerator/denominator, 95% CI와 구간 길이 기재. Nginx 429와 cache fallback을 별도 표시 |
| Recoverability | 실측 RPO/RTO, DB/Redis rebuild, 미처리 job 종료, PG unresolved, 복구 throughput | 사용자가 보장한 committed-ledger RPO=0을 hard gate로 적용. 시간 target은 기존 SLO가 없으므로 측정치와 상대 순위를 표시하고, 절대 RTO pass 점수는 서비스 목표가 발견되기 전 hold |
| Resource Efficiency | 성공 1건당 MySQL rows read/write/redo, Redis ops/bytes, CPU·memory·network·device I/O, connection·thread 사용량 | 같은 workload/host의 baseline 대비 요청당 자원 비율을 항목별 공개. host/service attribution 불가 metric은 점수에서 제외하고 전체 점수를 산출하지 않음 |
| Operability & Maintainability | 구성요소·state store·recovery step 수, monitor coverage, manual action, code/test burden | 고정 rubric: 100=기존 관리 구성요소만 쓰고 자동 대사·복구 runbook이 재현됨; 75=소수 추가 설정과 제한된 수동 단계; 50=새 persistent state/worker와 수동 reconciliation; 25=여러 저장소 순서·fencing을 수동 운영; 0=복구 불능. 근거 목록과 함께 독립 리뷰 |

V0 baseline 성능 실험 결과는 이미 발생했으므로 baseline 상대 성능 지수는 이전 절대 SLO를 만들 수 없다. 이 공식을 최종 점수에 쓸 때는 V0가 상대 기준이라는 사실을 명시하고, 절대 SLO가 없는 throughput·RTO를 합격으로 부르지 않는다. `Innodb_buffer_pool_reads=0`은 disk read zero로 보지 않는다. shared host iostat은 service별 resource score에 사용할 수 없다.

## Sensitivity Analysis 가중치

모든 대안 벡터는 합계 100이며 분석 전 고정한다.

| 관점 | Integrity | Fault tolerance | Performance | Availability | Recoverability | Resource | Operability |
|---|---:|---:|---:|---:|---:|---:|---:|
| Balanced | 25 | 20 | 20 | 10 | 10 | 10 | 5 |
| Performance First | 15 | 10 | 40 | 10 | 5 | 15 | 5 |
| Reliability First | 35 | 25 | 10 | 10 | 10 | 5 | 5 |
| Resource Efficiency First | 20 | 10 | 15 | 10 | 5 | 35 | 5 |
| Operability First | 20 | 10 | 15 | 10 | 10 | 10 | 25 |

Hard gate fail/hold 후보는 모든 관점에서 채택 rank가 되지 않는다. 민감도 분석은 가중치 변경이 통과 후보의 순위에 미치는 영향만 설명한다.

## Pareto

통과/검증된 후보만 데이터 integrity, availability, performance, resource efficiency, recovery time, operability의 원 지표 벡터로 비교한다. 모든 비교 가능한 축에서 나쁘지 않고 하나 이상에서 엄격히 더 나은 후보가 있으면 다른 후보는 지배된다. N/A 축은 우월성의 근거로 사용하지 않고, 해당 축이 빠져 frontier를 결정할 수 없으면 부분 frontier라고 명시한다.
