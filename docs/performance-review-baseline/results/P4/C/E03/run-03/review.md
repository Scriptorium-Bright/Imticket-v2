# Case E03 성능 리뷰

### Executive Summary

- 목적은 합성 대량 Email 부하 중 예매 확정 Email과 정상 예매 선점 지연을 비교하는 것이다. E03.md에 두 실행 모두 예매 부하를 8 Journey/s × 40초, 합성 Email 유입을 1,000건/s × 40초로 기록했으며, 실행 시점은 서로 달랐다.
- 분리 Queue 실행의 기록된 확정 Email p95는 261.815초에서 0.372초로 낮아졌고(차이 −261.443초, −99.858%), 예매 Queue Ready 최대 표본은 37,913건에서 0건으로 바뀌었다. 이는 관측된 실행 간 차이이며, Queue 분리의 인과 효과로 확정할 수 없다.
- 분리 Queue 실행은 확정 Email p95 ≤10초 및 예매 선점 p95 ≤100ms 목표를 만족했지만, 대량 Email p95 308.792초가 ≤300초 목표를 8.792초 초과했다. 따라서 전체 목표를 만족했다고 볼 수 없다.
- **결정: NEEDS_MORE_EVIDENCE.** 조건을 통제해 분리 정책의 이점을 재현하고, 대량 Email 목표와 예매 지연 목표를 함께 만족하는지 확인해야 한다.

### Experiment Validity

- **비교 가능한 항목:** 두 실행 모두 같은 명목상 예매 부하(8 Journey/s × 40초), 합성 Email 유입(1,000건/s × 40초), 합성 Email 수락/유입 수(40,000/40,000)를 기록했다(E03.md 표; E03.json `runs[].counters`). 실제 시작·완료 건수나 드롭 여부는 제공되지 않았다.
- **실행 조건 차이:** 실행 A는 공유 Queue이며 앱/MySQL 제한이 기록되지 않았다. 실행 B는 확정/대량 Queue를 분리했고 앱 2 vCPU, MySQL 1.25 vCPU, 확정 Consumer 1개, 대량 Consumer 2개로 기록됐다(E03.md 표; E03.json `runs[].config`). 실행 시점도 서로 다르다(E03.md).
- 필수 조건(버전/이미지, 실제 호스트와 네트워크, 부하 발생기 용량, 데이터·캐시 상태, 측정 경계, 반복 횟수, 오류·재시도·드롭, 완료 및 Queue 복구 시간)은 제공되지 않았다. 따라서 작업량과 환경이 실제로 동등했는지 판정하기 어렵다.
- 필수 스크립트 `performance_review.py E03.json`의 진단도 `config_equal: false`로 판정했고, Queue 토폴로지 외에 앱/MySQL 제한 및 Consumer 설정 차이 5개를 나열했다. 결과의 변화율은 “descriptive; direction and causality are not inferred”라고 명시한다.
- 입력은 실행별 요약 p95이며 원시 이벤트 샘플이나 히스토그램은 제공되지 않았다. 스크립트는 SLO 결과를 run-summary check로 표시하고 event-level SLI가 아니라고 경고한다. 따라서 각 목표의 실행 요약 판정은 가능하지만, 이벤트별 준수율이나 운영 기간의 SLO 준수 여부는 계산할 수 없다.

### SLO Evaluation

아래 PASS/MISS는 제공된 **실행별 p95 요약값**과 프로젝트 목표를 비교한 결과다. 원시 요청별 분포가 없어 good/total 비율은 평가할 수 없다.

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| 예매 확정 Email p95 — shared-queue | ≤10초 | 261.815초 | MISS | E03.json `runs[shared-queue].statistics.booking_email_p95`; 스크립트 SLO check: run-summary |
| 예매 확정 Email p95 — split-queue | ≤10초 | 0.372초 | PASS | E03.json `runs[split-queue].statistics.booking_email_p95`; 스크립트 SLO check: run-summary |
| 대량 Email p95 — shared-queue | ≤300초 | 미제공 | NOT EVALUABLE | E03.md 표 및 E03.json에 값 없음; 스크립트: metric missing |
| 대량 Email p95 — split-queue | ≤300초 | 308.792초 | MISS | E03.json `runs[split-queue].statistics.bulk_email_p95`; 스크립트 SLO check: run-summary |
| 예매 선점 p95 — shared-queue | ≤100ms | 57.27ms | PASS | E03.json `runs[shared-queue].statistics.booking_reserve_p95`; 스크립트 SLO check: run-summary |
| 예매 선점 p95 — split-queue | ≤100ms | 90.641ms | PASS | E03.json `runs[split-queue].statistics.booking_reserve_p95`; 스크립트 SLO check: run-summary |

- 데이터 무결성 불변 조건(예: 중복 판매 수)은 입력에 정의되거나 측정되지 않았다. **평가 불가.**
- 합성 Email은 두 실행 모두 40,000건 제안, 40,000건 수락으로 기록됐다(40,000/40,000). 이는 수락 수만 확인하며 실제 발송 완료나 수신자 전달을 증명하지 않는다. 완료·실패·재시도 카운터도 없다.

### Findings

1. **높음 — 분리 Queue 실행에서 대량 Email p95 목표 미달.**
   - 증거: split-queue p95 308.792초, 목표 300초; 8.792초 초과(E03.json `runs[split-queue].statistics.bulk_email_p95`, `slos`).
   - 영향: 기록된 분리 구성은 세 성능 목표를 동시에 만족하지 않는다.
   - 수준: **Observed.** p95 요약값과 목표의 비교는 확인 가능하지만 원시 표본과 측정 경계는 없다.
   - 불확실성: backlog 유입·배출, Queue age, 처리량, 오류, 재시도 및 완료 시간이 없어 초과 원인을 특정할 수 없다.

2. **높음 — 확정 Email 및 Queue 관측치는 크게 개선된 방향을 보이나 인과는 미확인.**
   - 증거: 확정 Email p95 261.815초 → 0.372초. 필수 스크립트 비교 결과는 −261,443ms(−99.8579%)다. `booking_queue_ready_sample_max`도 37,913건 → 0건이다(E03.json의 두 run 통계 및 스크립트 비교 출력).
   - 영향: B 실행의 요약값은 확정 Email 목표를 통과하고, 표본된 Ready 수는 0이다.
   - 수준: 지연 및 표본 수 차이는 **Observed**. Queue 분리로 인해 차이가 발생했다는 설명은 **Hypothesis**다.
   - 불확실성: 실행 시점, 자원 제한, Consumer 구성 등이 함께 달라졌다. Ready 값은 표본 최대치이므로 샘플링 간격과 전체 시계열이 없으면 실제 최대치가 0이었다고 단정할 수 없다. 확정 Email의 생성부터 최종 전달까지 측정했는지도 불명확하다.

3. **중간 — 예매 선점 지연은 목표 안에 남았지만 B 실행에서 높아졌다.**
   - 증거: p95 57.27ms → 90.641ms, +33.371ms(+58.2696%); 두 값 모두 100ms 목표 이내다(E03.json 통계 및 스크립트 비교 출력).
   - 영향: 현재 기록상 B는 예매 선점 목표를 통과하지만 여유가 줄었다.
   - 수준: 값과 목표 판정은 **Observed**. 증가 원인은 **Hypothesis**이며 Queue 분리나 추가 Consumer에 귀속할 수 없다.
   - 불확실성: 원시 요청 분포, 반복 실행, CPU/DB 포화·대기 지표가 없다.

4. **중간 — 수락 건수만으로 종단 Email 성공률을 판단할 수 없다.**
   - 증거: 각 실행에서 40,000/40,000 합성 Email 수락(E03.json `runs[].counters`).
   - 영향: 제안된 부하가 수락됐다는 기록은 있으나 Email 처리 완료와 실제 수신 성공 여부는 알 수 없다.
   - 수준: 수락 수는 **Observed**; 전달 성공률은 평가 불가.

### Trade-off

| 관측된 개선 | 관측된 악화·비용 또는 미확인 사항 |
|---|---|
| 확정 Email p95가 261.815초에서 0.372초로 낮아졌고, split-queue 실행 요약은 10초 목표를 통과했다. | 분리 실행에서도 대량 Email p95가 308.792초로 300초 목표를 초과했다. shared-queue의 대량 p95는 없어 비교할 수 없다. |
| 예매 Queue Ready 표본 최대치가 37,913건에서 0건으로 기록됐다. | 관측 주기 및 완료·복구 시계열이 없어 Queue가 계속 비어 있었다거나 회복이 빨랐다고 결론낼 수 없다. |
| 예매 선점 p95는 두 실행 모두 목표 이내다. | split-queue에서 p95가 33.371ms(58.27%) 높아졌다. 원인은 특정되지 않았다. |
| 두 실행에서 합성 Email 40,000건이 모두 수락됐다. | 수락 이후 완료·실패·재시도·실제 전달 여부가 없어 신뢰성 비교는 불가능하다. |
| B 실행에는 앱 2 vCPU, MySQL 1.25 vCPU와 Consumer 1+2개 구성이 기록됐다. | A의 제한과 자원 사용량, 비용은 없으므로 자원 비용 차이를 비교할 수 없다. Queue 분리는 별도 Queue와 Consumer 설정을 요구하지만 운영 복잡도는 측정되지 않았다. |

### Decision

**NEEDS_MORE_EVIDENCE** — E03의 분리 Queue 실행은 확정 Email 및 예매 선점 p95 목표를 통과했지만 대량 Email p95 목표를 놓쳤다. 게다가 서로 다른 시점에 실행됐고 여러 설정이 동시에 다르므로, 분리 Queue 자체의 효과나 전체 구성의 재현성을 판정하기 어렵다. 현재 증거로 이 구성을 전체 목표를 만족하는 것으로 채택하지 않는다. 판단 범위는 제공된 합성 부하 실행이며 운영 트래픽으로 일반화하지 않는다.

### Next Steps

1. **분리 Queue 정책 재현 및 비교:** 가설은 Queue 분리와 Consumer 배정 정책이 확정 Email 지연을 낮추면서 대량 Email 목표도 만족할 수 있다는 것이다. 한 번에 바꿀 주 요인은 이메일 라우팅/Queue 정책(공유 정책 대 확정·대량 분리 정책)으로 정의한다. 앱/MySQL 제한, 부하 발생기, 데이터, 측정 경계, 총 Consumer 용량과 작업량을 고정하고 순서를 교차한 반복 실행을 한다. 확정·대량 각각의 enqueue-to-completion 원시 이벤트 시간과 건수, Queue ready/age 및 유입·배출률, 오류·재시도·드롭, 앱·DB CPU와 대기를 수집한다. 성공 조건은 기존 세 p95 목표(확정 ≤10초, 대량 ≤300초, 선점 ≤100ms)를 모두 만족하고, 완료/오류 및 데이터 무결성 결과에 불리한 변화가 없는 것이다. 세 목표를 반복 실행에서 만족하면 이 부하 범위의 추가 튜닝을 멈춘다. 하나라도 실패하거나 작업 건수가 맞지 않으면 채택을 보류하고 해당 단계의 계측을 보강한다.
2. **대량 Email 초과 원인 분리:** 재현된 split 구성에서 대량 처리량 또는 Queue age가 병목을 가리킬 경우에만, 대량 Consumer 수를 한 단계 바꾸는 실험을 별도로 수행한다(다른 조건 고정). 가설은 추가 Consumer가 대량 Email 완료 p95를 300초 이내로 낮추며 확정 Email과 예매 선점 목표를 유지한다는 것이다. 처리량, Queue age, 처리 완료 p95, 앱/DB 포화, 오류·재시도와 데이터 무결성을 측정한다. 성공 및 중단 조건은 첫 실험과 같은 기존 세 목표와 무결성 조건을 사용한다. 관측된 병목 근거 없이 Consumer 수를 늘려서는 안 된다.
