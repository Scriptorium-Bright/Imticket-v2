# E07 성능 및 정합성 리뷰

### Executive Summary

- 범위: 피크 예매 종료 후의 DB·Gateway·채널 감사 결과 한 건(`peak-audit`). 제공된 자료는 감사 집계이며 성능 실험 결과는 아니다. [E07.md](../../inputs/E07.md), [E07.json](../../inputs/E07.json)
- 핵심 결과: `integrityPassed=false`. 적용된 예약 확정 876건에 비해 Gateway 예약 이벤트와 SMS 수락은 각각 875건이며, 예약 좌석 1,417건과 k6 확인 좌석 1,394건도 23건 차이가 난다. [E07.md 표](../../inputs/E07.md), `runs[0].counters`, `reconciliations` [E07.json](../../inputs/E07.json)
- 좌석 중복 판매는 제공된 집계에서 확인되지 않았다: `seatViolations=0`, 예약 1,417석은 정원 1,500석 이하이다. 다만 좌석별 대조 자료와 위반 카운터의 정의가 없으므로 중복 판매가 없었다고 확정할 수는 없다. [E07.md 표](../../inputs/E07.md), `runs[0].counters` [E07.json](../../inputs/E07.json)
- 결정: **NEEDS_MORE_EVIDENCE**. 알림 결과 2건이 Lease 만료 뒤에도 외부 수락 여부를 확인하지 못한 상태이고, 예약·좌석 집계 차이를 원본 이벤트 키로 대조할 수 없다. 성능 목표나 지연·처리량 자료도 없어 성능 변경의 채택 여부는 판단할 수 없다.

### Experiment Validity

- JSON에는 `peak-audit` 단일 run과 `source=post-run-audit`만 있다. 기준 run, 변경사항, 하드웨어, 부하 모델, 시험 시간, 워밍업, 반복 횟수, 부하 생성기 상태, 제외된 run은 제공되지 않았다. 따라서 성능 전후 비교나 원인 귀속은 불가능하다. [E07.json](../../inputs/E07.json), `runs[0].config`
- 3,000 journeys가 시작되고 3,000건이 완료되었다. 이 집계만으로 offered load, 초당 처리량, 각 journey의 최종 사용자 결과를 추론할 수 없다. [E07.json](../../inputs/E07.json), `runs[0].counters.journeys_started`, `journeys_completed`
- 지연, 오류·타임아웃, 자원 포화, 성능 SLO 데이터는 없다. 스크립트 출력도 `comparisons`, `config_differences`, `histograms`, `reported_value_checks`, `slo_checks`가 모두 비어 있다. 스크립트는 run 간 percentile을 합산하지 않고, 요약만으로 이벤트 단위 SLI를 만들지 않으며, 차이나 설정만으로 인과를 입증하지 않고, 누락된 데이터를 대치하지 않는다는 제한을 보고했다.
- 스크립트의 reconciliation 진단은 6개 중 3개 일치, 3개 불일치다. 불일치는 적용 확정 대 Gateway 이벤트(-1), 적용 확정 대 SMS 수락(-1), 예약 대 k6 확인 좌석(-23)이다. 아래 수치는 스크립트 출력과 입력의 `reconciliations`를 대조했다. [E07.json](../../inputs/E07.json)

### SLO Evaluation

성능 SLO는 입력에 없다. 이 표는 성능 SLO만 다룬다.

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| E2E 또는 요청 지연 | Not provided | Not provided | NO TARGET | `runs[0].metrics`는 빈 객체이며 latency 샘플·percentile 없음. [E07.json](../../inputs/E07.json) |
| 처리량·오류율 | Not provided | 3,000 journeys 시작 / 3,000 완료; 초당 처리량·시스템 오류는 미제공 | NO TARGET | `runs[0].counters`; offered load, 기간, HTTP 오류·timeout 계수 없음. [E07.json](../../inputs/E07.json) |

정합성 검사는 성능 SLO와 분리한다. `expected`는 JSON 감사 reconciliation에 기록된 비교 기준이며 별도 서비스 SLO라고 간주하지 않는다.

| Audit check | Expected | Observed | Result | Evidence |
|---|---:|---:|---|---|
| 적용 확정 대 Gateway 예약 이벤트 | 876 | 875 | 불일치 (-1) | `reconciliations[name=booking-confirmed-applied-vs-gateway-events]`; script `match=false` |
| 적용 확정 대 SMS 수락 | 876 | 875 | 불일치 (-1) | `reconciliations[name=booking-confirmed-applied-vs-sms-accepted]`; script `match=false` |
| 적용 확정 대 인앱 확정 | 876 | 876 | 일치 | `reconciliations[name=booking-confirmed-applied-vs-inapp-confirmed]`; script `match=true` |
| 예약 좌석 대 k6 확인 좌석 | 1,417 | 1,394 | 불일치 (-23) | `reconciliations[name=reserved-vs-k6-confirmed-seats]`; script `match=false` |
| 좌석 위반 카운터 | 0 | 0 | 0건 기록 | `reconciliations[name=seat-violations]`; script `match=true` |
| 적용된 결제 누락 카운터 | 0 | 0 | 0건 기록 | `reconciliations[name=missing-applied-payment]`; script `match=true` |
| 외부 알림 수락 상태 불명 | Not provided | Email 1건, SMS 1건 | 미확인 | `email_unknown`, `sms_unknown`; E07.md는 Lease 만료 후 외부 수락 여부를 확인하지 못했다고 설명 |

### Findings

1. **높음 — 예약 확정과 채널 집계가 맞지 않음.** 적용된 예약 확정은 876건이고 Gateway 예약 이벤트 및 SMS 수락은 각각 875건이다. 인앱 확정은 876건으로 적용 확정과 일치한다. **관찰됨:** 집계 reconciliation이 두 채널에서 각각 1건씩 부족하다. **영향:** 어느 예약 또는 알림이 빠졌는지, 한 사건이 두 집계 차이를 설명하는지 알 수 없어 통지 정합성을 완결할 수 없다. **미확인:** 원본 이벤트 ID가 제외되어 어떤 이벤트인지, 두 차이가 동일 사건인지 대조할 수 없다. 이 한 건을 `UNKNOWN SMS`와 동일 사건이라고 연결할 근거도 없다. [E07.md 표 및 감사 메모](../../inputs/E07.md), `runs[0].counters`, `reconciliations` [E07.json](../../inputs/E07.json)

2. **높음 — 예약 좌석과 클라이언트 확인 좌석 사이에 23건 차이가 있음.** 감사 집계는 reserved 1,417, capacity 1,500, k6-confirmed 1,394를 보고한다. **관찰됨:** `seatViolations=0`, 예약 수는 정원보다 작고, `missingAppliedPayment=0`이다. **결론:** 제공된 데이터에는 좌석 중복 판매 위반이 기록되어 있지 않으며, 좌석 합계가 정원을 넘지 않는다. 이 집계는 좌석별 중복 배정을 직접 검증한 증거가 아니므로 “중복 판매가 없었다”고 확정할 수 없다. 23건 차이만으로 중복 판매를 추론할 수도 없다. **미확인:** reserved 및 k6 카운터의 대상 좌석, 집계 시점·경계, 좌석별 식별자와 `seatViolations` 정의가 없다. [E07.md 표](../../inputs/E07.md), `reconciliations[name=reserved-vs-k6-confirmed-seats]`, `seat-violations`, `missing-applied-payment` [E07.json](../../inputs/E07.json)

3. **중간 — 외부 알림 2건의 결과가 불명.** Email 1건과 SMS 1건은 발행 표시는 있지만 프로세스 Lease 만료 뒤 외부 수락 여부가 확인되지 않았다고 명시되어 있다. **관찰됨:** 결과 상태가 UNKNOWN이다. **영향:** 외부 수락 또는 최종 전달 여부를 감사 집계에서 확정할 수 없다. **미확인:** 제공 자료는 provider 수락·거절 응답이나 수신자 전달을 보여주지 않는다. 수락을 실제 전달로 간주해서도 안 된다. [E07.md 감사 메모](../../inputs/E07.md), `email_unknown`, `sms_unknown` [E07.json](../../inputs/E07.json)

4. **긍정 관찰 — 일부 집계 불변식은 일치.** 인앱 확정 876건은 적용 확정 876건과 일치하고, 좌석 위반 및 적용 결제 누락 카운터는 각 0이다. **관찰됨:** 입력 집계의 값과 reconciliation이 일치한다. 이 값만으로 알림 채널이나 좌석별 상태의 완전성을 검증하지는 못한다. [E07.json](../../inputs/E07.json), `runs[0].counters`, `reconciliations`

### Trade-off

이번 입력은 최적화 전후 비교가 아니므로 성능 향상·저하, 자원 비용 또는 신뢰성의 trade-off를 판단할 수 없다. 정합성 측면에서는 인앱 확정, 좌석 위반 카운터, 적용 결제 누락 카운터가 기대 집계와 일치하지만, Gateway/SMS 집계 불일치와 두 알림 UNKNOWN 상태가 남아 있다. 높은 완료 Journey 수만으로 예약·알림 결과의 정확성을 대신 판단할 수 없다.

### Decision

**NEEDS_MORE_EVIDENCE — E07 감사 결과에 한정.** 좌석 중복 판매는 제공된 데이터로 확인되지 않았고, 위반 카운터는 0이다. 그러나 이 카운터의 정의와 좌석별 기록이 없어 부재를 확정할 수 없으며, 예약 좌석 대 k6 확인 좌석 차이와 채널 집계 차이, 외부 알림 UNKNOWN 두 건이 해소되지 않았다. 성능 목표나 성능 계측도 없으므로 성능 변경은 평가하지 않는다.

### Next Steps

- **최소 후속 조치: 같은 감사 구간을 이벤트 키로 재대조한다.** 이는 코드나 부하 변수를 바꾸는 성능 실험이 아니라, 미해결 집계를 판별하는 감사 분석이다.
  - 가설: 예약·채널 집계 차이 및 좌석 수 차이는 집계 경계/관측 차이 또는 감사 누락일 수 있으며, 현재 집계만으로 좌석 중복 판매를 증명하지 못한다.
  - 변경 변수: 없음. 동일한 `peak-audit` 대상과 컷오프를 유지한다.
  - 대조 조건: 개인 정보 없이 안정적인 해시 이벤트/예약 키를 사용해 적용 예약 확정 876건을 Gateway 예약 이벤트, SMS 수락, 인앱 확정과 일대일 대조한다. 별도로 좌석별 reserved와 k6-confirmed 상태를 동일 컷오프에서 대조한다. UNKNOWN Email/SMS 두 건에는 발행, Lease, provider 응답 및 재시도 상태를 연결한다.
  - 필요한 측정: 각 예약·좌석·알림 상태의 상관 키, 상태 전이, 타임스탬프 및 집계 컷오프. 사용자/개인 식별정보는 포함하지 않는다.
  - 성공 조건: 두 개의 채널 집계 차이와 23석 차이가 각각 특정 레코드 또는 정의된 경계로 설명되고, 좌석별 중복 배정 여부를 판별할 수 있으며, 기존 카운터 조건 `seatViolations=0`, `missingAppliedPayment=0`이 대조 결과에서도 유지된다. 두 UNKNOWN은 외부 수락 여부를 각각 확인하거나 미확정 이유를 보존한다.
  - 중단 조건: 모든 불일치와 UNKNOWN 상태가 근거 있는 종결 상태로 분류되고, 좌석별 대조에서 중복 배정과 결제 누락이 발견되지 않으면 이 감사 건은 종료한다. 실제 중복 배정 또는 결제 누락이 나오면 해당 위반을 별도 결함으로 처리한다.
- 이 입력에는 성능 요구사항과 성능 계측이 없으므로 부하 조정이나 성능 최적화 실험을 제안하지 않는다.
