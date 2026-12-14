# E10 Performance Review

### Executive Summary

- **목적:** 피크 실행의 세 구간 p95를 더해 E2E p95라고 한 초안 계산과 그에 따른 성능 주장을 검토한다.
- **핵심 결과:** 세 구간 p95의 합은 산술적으로 **114.854초**지만 E2E p95로 해석할 수 없다. 이벤트별 시작·종료 시각으로 별도 계산한 E2E p95는 **95.294초**다. (근거: `inputs/E10.md` 표 및 설명; `inputs/E10.json`의 `statistics` 필드)
- **판정:** 계산된 합계를 E2E p95로 표기한 것은 수정해야 한다. 단일 피크 실행이고 SLO와 비교 조건이 제공되지 않아, 전체 성능이 요구사항을 만족하는지 또는 개선됐는지는 판단할 수 없다. **NEEDS_MORE_EVIDENCE**.

### Experiment Validity

- 입력은 `peak-delivery-stages` 단일 피크 실행이다. E10 설명은 단계별 p95가 각 구간 표본에서 독립적으로 계산됐고, E2E p95는 이벤트별 발생 시각부터 ACCEPTED 커밋까지 별도로 계산됐다고 명시한다. (근거: `inputs/E10.md`; `inputs/E10.json`, `runs[0].id`)
- 산술 확인: 54.346 + 60.079 + 0.429 = **114.854초**. 초안의 덧셈 자체는 맞지만, 독립적으로 계산된 구간 p95의 합은 E2E p95가 아니다. 직접 측정된 E2E 값과의 차이는 19.560초다. 이 차이는 잘못된 추정치와 실제 측정치의 차이일 뿐, 단계 합계가 일반적으로 어느 방향으로 오차를 내는지를 뜻하지 않는다. (근거: `inputs/E10.json`, 네 `runs[0].statistics` 값 및 `reported_values[0]`)
- 버전, 하드웨어, 부하 모델과 실제 처리량, 데이터 규모, 워밍업, 실행 시간, 반복 횟수, 누락 작업, 오류·재시도, 자원 포화 지표는 제공되지 않았다. 비교군도 없다. 따라서 변화의 효과나 원인을 귀속할 수 없다.

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---|---:|---|---|
| 이벤트 발생 → Outbox 발행 완료 DB 기록 p95 | Not provided | 54.346초 | NO TARGET | `inputs/E10.json`, `runs[0].statistics.event_to_published_record_p95` |
| 발행 완료 DB 기록 → Email Delivery 첫 저장 p95 | Not provided | 60.079초 | NO TARGET | `inputs/E10.json`, `runs[0].statistics.published_record_to_first_delivery_p95` |
| Delivery 첫 저장 → ACCEPTED 커밋 p95 | Not provided | 0.429초 | NO TARGET | `inputs/E10.json`, `runs[0].statistics.delivery_to_accepted_p95` |
| 이벤트 발생 → ACCEPTED 커밋 E2E p95 | Not provided | 95.294초 | NO TARGET | `inputs/E10.json`, `runs[0].statistics.e2e_event_to_accepted_p95` |

**무결성 불변조건:** 중복, 누락, 재시도 결과 등은 제공되지 않아 평가할 수 없다. 제시된 p95만으로 good/total 비율이나 SLO 준수 여부를 계산할 수도 없다.

### Findings

1. **심각도: 높음 — E2E p95 산출·표기 오류.** 초안 값 114.854초는 세 구간 p95의 산술 합으로 재현되지만, 입력에 명시된 직접 측정 E2E p95는 95.294초다. 개별 구간 p95는 서로 다른 관측값들의 주변 분위수이므로 더해 E2E 분위수를 구할 수 없다. **검증 수준: Verified** — 산술과 직접 보고된 E2E 값의 불일치는 주어진 필드로 확인된다. 원시 표본이 없어 측정 파이프라인 자체는 별도로 검증하지 않았다. (근거: `inputs/E10.md`; `inputs/E10.json`, `runs[0].statistics` 및 `reported_values[0]`)
2. **심각도: 성능 결론 보류 — 병목이나 요구사항 충족 여부는 확인되지 않음.** 보고된 단계 p95 중 가장 큰 값은 발행 완료 DB 기록부터 Delivery 첫 저장까지의 60.079초다. 이는 해당 구간의 지연 관측치일 뿐, 큐 대기·외부 호출·DB 처리 중 어느 원인이 지배적인지 증명하지 않는다. 부하·오류·포화도, 목표치가 없어 이 수치만으로 성능 문제나 원인을 단정할 수 없다. **검증 수준: Observed**. (근거: `inputs/E10.json`, `runs[0].statistics.published_record_to_first_delivery_p95`)
3. **심각도: 범위 한계 — 최종 측정 경계는 ACCEPTED 커밋이다.** 제공된 지표는 이벤트 발생부터 ACCEPTED 커밋까지이며, 실제 이메일이 수신자에게 도착한 시각은 측정하지 않는다. **검증 수준: Observed**. (근거: `inputs/E10.md`; `inputs/E10.json`, `runs[0].statistics.e2e_event_to_accepted_p95`)

### Trade-off

- 직접 확인 가능한 사용자 경계 결과는 이벤트 발생 → ACCEPTED 커밋 p95 95.294초다. 이는 한 피크 실행의 측정치이며 목표치나 반복 결과가 없다.
- 단계별로는 54.346초, 60.079초, 0.429초가 보고됐지만, 이 주변 분위수를 더해 E2E 수치로 만들 수 없다.
- 처리량, 오류·재시도, 데이터 무결성, CPU·메모리·DB·큐 비용, 회복 시간, 변경 전 결과는 제공되지 않았다. 개선·악화나 비용 대비 효과를 비교할 근거가 없다.

### Decision

**NEEDS_MORE_EVIDENCE** — 114.854초를 E2E p95라고 한 주장은 기각하고, 별도 측정값 95.294초를 이번 실행의 E2E p95로 기록한다. 다만 요구사항이나 비교 실행이 없어 이 결과를 빠르다/느리다, 개선/회귀, SLO 통과/실패로 판단할 수 없다. 결론의 범위는 단일 피크 실행과 ACCEPTED 커밋 경계에 한정된다.

### Next Steps

- 이 계산 오류를 바로잡기 위해 추가 부하 실험은 필요하지 않다. 성능 적합성을 결정하려면 우선 기존 E2E 지연 SLO(대상 이벤트 집단과 평가 기간 포함), 해당 피크 실행의 offered/started/completed/failed/retried/dropped 수, 그리고 반복 또는 기준 실행 결과가 필요하다. 원인 분석까지 필요하다면 이벤트 ID로 맞춘 구간별 원시 시각과 구간 경계 정의, 큐 나이·유입/처리율, 외부 응답시간, DB 대기 및 자원 포화 지표를 같은 시간대에 수집한다. 목표와 성공 조건이 제공되기 전에는 임의의 개선 임계치나 최적화 실험을 제안할 근거가 없다.
