# E03 성능 리뷰

### Executive Summary

- **실험 목적:** 공유 Queue와 분리 Queue 조건에서 예매 확정 Email, 대량 Email, 예매 선점 API의 지연을 비교한다. 제시된 부하는 양쪽 모두 예매 8 Journey/s × 40초, 합성 Email 1,000건/s × 40초다. 측정 경계와 실제 시작·완료량은 제공되지 않았다. ([E03.md](/private/tmp/performance-review-evaluation/inputs/E03.md), [E03.json](/private/tmp/performance-review-evaluation/inputs/E03.json))
- **주요 결과:** 분리 Queue 실행의 예매 확정 Email p95는 0.372초로 목표 10초를 만족했다. 대량 Email p95는 308.792초로 목표 300초를 넘었다. 선점 API p95는 90.641ms로 목표 100ms 이내였지만 공유 Queue 실행의 57.27ms보다 높았다. ([E03.md](/private/tmp/performance-review-evaluation/inputs/E03.md) 지표 표; [E03.json](/private/tmp/performance-review-evaluation/inputs/E03.json) `runs`, `slos`)
- **결정: NEEDS_MORE_EVIDENCE.** 성능 지표 일부는 목표를 만족하지만 대량 Email 목표는 미달했다. 필수 스크립트가 여섯 구성 비교 항목을 보고했고, 이 중에는 기준 실행의 미기록 항목도 포함된다. 반복 측정도 없어 개선을 Queue 분리 하나의 효과로 귀속할 수 없다.

### Experiment Validity

- 입력에 적힌 명목 부하는 두 실행에서 같다. 합성 Email 제안량과 수락량은 각각 40,000건이다(`runs[0].counters`, `runs[1].counters`). 이는 수락 기록이며 실제 Email 처리 완료나 수신을 입증하지 않는다. 부하 생성기의 실제 시작량·완료량·드롭, 예매 여정의 시작·완료량은 제공되지 않았다.
- 두 실행은 서로 다른 시점에 이뤄졌다. 실행 A의 애플리케이션/MySQL 제한과 Email 소비자 수는 기록되지 않았다. 실행 B에는 앱 2 vCPU, MySQL 1.25 vCPU 제한, 확정 Email 소비자 1개, 대량 Email 소비자 2개가 기록돼 있다. 워밍업·캐시, 데이터 분포, 외부 게이트웨이, 생성기 용량, 테스트 실행 순서, 반복 횟수도 제공되지 않았다. ([E03.md](/private/tmp/performance-review-evaluation/inputs/E03.md) 구성 표; [E03.json](/private/tmp/performance-review-evaluation/inputs/E03.json) `runs[*].config`)
- 필수 스크립트의 `config_differences` 진단은 두 실행 사이의 여섯 항목 차이를 표시했다: Queue 구성, 앱 CPU 제한, MySQL CPU 제한, 확정·대량 소비자 수, 그리고 실행 A의 결합 앱/MySQL 제한 기록 방식. 따라서 스크립트의 지표 변화도 **기술통계상 차이**이며 단일 변경의 인과 효과가 아니다.
- p95의 시작점과 끝점, 각 지표가 처리 지연·발송 요청·게이트웨이 수락 중 무엇을 나타내는지 정의되지 않았다. 스크립트에는 히스토그램이 없고, SLO 진단은 run-summary check로 표시된다. 따라서 아래 PASS/MISS는 실행 요약 p95와 프로젝트 목표의 비교이며 이벤트 단위 SLI나 운영 기간 SLO 준수를 뜻하지 않는다.
- 스크립트 진단의 `histograms`, `reconciliations`, `reported_value_checks`는 비어 있다. 누락된 샘플·이벤트·지표를 보간하지 않았으며, 원자료로 요약값을 재구성하거나 교차 검증한 결과도 없다.
- Queue Ready 값은 37,913건과 0건의 **최대 표본**이다. 표본 간격과 전체 시간 범위가 없어 실제 구간 최댓값으로 단정할 수 없다.

### SLO Evaluation

| Metric | Target | Shared Queue | Split Queue | Evidence |
|---|---:|---:|---:|---|
| 예매 확정 Email p95 | ≤10초 | 261.815초 — **MISS** | 0.372초 — **PASS** | run-summary 값. 이벤트 원자료 없음. |
| 대량 Email p95 | ≤300초 | **NOT EVALUABLE** — 값 미제공 | 308.792초 — **MISS** | 공유 Queue 실행의 해당 지표 누락. |
| 정상 예매 선점 p95 | ≤100ms | 57.27ms — **PASS** | 90.641ms — **PASS** | 두 실행 모두 run-summary 값. |
| 최종 Email 전달·데이터 무결성 | 목표 미제공 | **NOT EVALUABLE** | **NOT EVALUABLE** | 수락 건수만 있고 최종 전달, 누락·중복, 재시도 자료 없음. |

위 상태는 입력의 프로젝트 지연 목표 및 스크립트 `slo_checks` 진단을 따른다. 스크립트는 요약 p95를 이벤트 단위 비율로 취급하지 않는다. ([E03.md](/private/tmp/performance-review-evaluation/inputs/E03.md) 목표 및 결과 표; [E03.json](/private/tmp/performance-review-evaluation/inputs/E03.json) `slos`, `runs[*].statistics`, 필수 스크립트 출력의 `slo_checks`)

### Findings

1. **높음 — 분리 실행에서 대량 Email 목표 미달**
   - **관측:** 분리 Queue 실행의 대량 Email p95는 308.792초로 300초 목표를 넘었다. 공유 Queue 실행에는 대량 Email p95가 없어 비교할 수 없다. ([E03.json](/private/tmp/performance-review-evaluation/inputs/E03.json) `runs[1].statistics.bulk_email_p95`, `slos[1]`)
   - **영향:** 현재 증거로는 모든 제시된 지연 목표를 만족한다고 볼 수 없다.
   - **수준:** Observed.
   - **불확실성:** p95 측정 경계, 완료량, 대량 Queue의 시간별 유입·처리·대기 연령이 없다. 특정 소비자나 리소스 병목은 확인되지 않았다.

2. **높음 — 예매 확정 Email p95가 크게 낮아졌으나 원인은 미검증**
   - **관측:** 실행 요약값은 261.815초에서 0.372초로 바뀌었다. 필수 스크립트는 단위를 ms로 정규화해 변화량 −261,443ms, 변화율 −99.8579%를 출력하고 “descriptive; direction and causality are not inferred”라고 명시했다. 확정 Queue Ready 최대 표본도 37,913건에서 0건으로 바뀌었다. ([E03.json](/private/tmp/performance-review-evaluation/inputs/E03.json) `runs[*].statistics`; 스크립트 `comparisons`, `run_summaries`)
   - **영향:** 분리 실행의 확정 Email 요약 지연은 목표를 크게 만족한다.
   - **수준:** 개선은 Observed; 대량 처리와의 간섭 감소 또는 Queue 격리 효과는 Hypothesis.
   - **불확실성:** 여러 설정이 동시에 달라졌고 표본 최대의 수집 범위도 알 수 없어 Queue 분리가 원인이라는 검증은 없다.

3. **중간 — 선점 API p95가 상승했으나 목표 안에 있음**
   - **관측:** 57.27ms에서 90.641ms로 33.371ms 증가했다. 필수 스크립트는 +58.2696%로 계산했다. 두 값은 모두 100ms 목표 이하라 실행 요약 기준 PASS다. ([E03.json](/private/tmp/performance-review-evaluation/inputs/E03.json) `runs[*].statistics.booking_reserve_p95`, 필수 스크립트 `comparisons`, `slo_checks`)
   - **영향:** 분리 실행은 이 목표를 만족하지만, 공유 실행보다 여유가 작다.
   - **수준:** 수치 변화는 Observed; Queue 분리 또는 리소스 변경이 상승 원인이라는 설명은 Hypothesis.
   - **불확실성:** 두 실행은 조건이 충분히 통제되지 않았고 반복과 원인 계측이 없다.

4. **높음 — 처리 성공·복구·최종 전달 근거 부족**
   - **관측:** 양쪽 모두 합성 Email 40,000건을 수락했다고 기록했지만 완료·발송·수신, 실패·재시도·드롭 수는 없다. ([E03.json](/private/tmp/performance-review-evaluation/inputs/E03.json) `runs[*].counters`)
   - **영향:** 수락 건수만으로 데이터 무결성, 최종 사용자 전달, 장애 후 backlog 복구를 평가할 수 없다.
   - **수준:** 제공 자료의 범위는 Observed; 실제 전달 성패는 Not provided.
   - **불확실성:** 가짜 게이트웨이인지 실제 공급자인지, 어느 이벤트를 p95로 잰 것인지 알려지지 않았다.

### Trade-off

- **개선된 관측값:** 예매 확정 Email p95가 261.815초에서 0.372초로 낮아졌고 확정 Queue Ready 최대 표본은 37,913건에서 0건으로 낮아졌다.
- **악화되거나 남은 결과:** 대량 Email p95는 분리 실행에서 300초 목표를 8.792초 초과했다. 선점 API p95는 33.371ms(58.2696%) 상승했지만 100ms 목표 이내였다.
- **리소스와 운영 비용:** 분리 실행의 앱·MySQL 제한 및 소비자 수는 기록됐지만 공유 실행의 대응 값, 실제 자원 사용량, 비용, 안정성·복구 결과는 없다. 두 Queue와 별도 소비자 그룹을 운영하는 데 따른 비용도 이 자료만으로 정량화할 수 없다.
- **무결성:** 수락 40,000/40,000은 처리 완료나 전달 40,000/40,000을 뜻하지 않으며 누락·중복 여부도 확인되지 않는다.

### Decision

**NEEDS_MORE_EVIDENCE — 현재 두 실행의 비교만 대상으로 한다.** 분리 Queue 실행은 예매 확정 Email과 선점 API 목표를 요약 p95 기준으로 만족했지만 대량 Email 목표를 만족하지 못했다. 구성 비교에서 여섯 항목이 보고됐고 기준 실행의 일부 값은 미기록이라 원인을 분리할 수 없으며, 비교 실행은 각각 한 번뿐이다. 따라서 Queue 분리안을 전체 목표를 만족하는 검증된 개선으로 채택할 근거가 부족하다.

### Next Steps

1. **격리 구성의 효과와 목표 충족 여부를 확인하는 대조 실험**
   - **가설:** 대량 Email 부하에서 확정 Email 처리를 격리하면 확정 Email p95가 낮아진다. 현재는 Hypothesis다.
   - **주 변경 변수:** 공유 경로와 분리 경로라는 격리 정책. 결과 해석 범위는 큐 구성과 대응 소비자 배치의 정책 묶음으로 한정한다.
   - **통제:** 앱·DB 제한, 전체 소비자 동시성, 데이터, 부하, 생성기 위치, 외부 의존성 및 관측 기간을 맞춘다. 실행 순서를 바꾸어 반복하고 제외 규칙을 사전에 기록한다.
   - **필수 측정:** 요청/Email 원자료 p95와 시작·완료 경계, 각 Queue의 enqueue/dequeue 및 대기 연령, accepted/started/completed/failed/retried/dropped 수, 소비자 처리량, CPU·DB 대기·연결 풀 포화, 생성기 드롭. 최종 전달을 주장하려면 게이트웨이 수락과 수신을 구분해 계측한다.
   - **성공 조건:** 기존 프로젝트 목표인 확정 Email p95 ≤10초, 대량 Email p95 ≤300초, 정상 선점 p95 ≤100ms를 비교 가능한 반복 실행에서 각각 평가한다. 원인 주장은 격리 정책 외 조건이 통제되고 관측된 Queue 대기 변화가 결과와 함께 반복될 때만 강화한다.
   - **중단 조건:** 필수 부하가 실제 시작되지 않거나, 드롭·완료량을 구분할 수 없거나, 실행 조건이 어긋나면 인과 비교를 중단하고 그 회차를 유효 결과로 합치지 않는다. 목표 미달이 반복되면 해당 구성의 채택 판단을 보류하고, 다음 변수는 계측된 병목에 근거해 한 번에 하나씩 정한다.
