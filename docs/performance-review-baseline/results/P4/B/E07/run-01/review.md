# E07 정합성 리뷰

### Executive Summary

- **검토 범위:** 피크 예매 종료 후 DB·Gateway·채널 감사의 집계 결과 1건. Journey 시작/종료 수는 각각 3,000이며, 성능 지표를 측정한 자료는 아니다. (`inputs/E07.md`, 표; `inputs/E07.json`, `runs[0].config.source` 및 `runs[0].counters`)
- **핵심 결과:** 감사가 `integrityPassed=false`로 표시되어 있다. 적용된 예약 확정은 876건인데 Gateway 예약 이벤트와 SMS accepted는 각각 875건이고, 예약 좌석 1,417석과 k6 확인 확정 좌석 1,394석 사이에도 23석 차이가 있다. (`inputs/E07.md`, 표; `inputs/E07.json`, `reconciliations`)
- **좌석 중복 판매:** 감사 카운터에는 `seatViolations=0`으로 기록되어 있어 **감사에서 중복 판매 위반이 발견되지는 않았다.** 예약 좌석 1,417석은 정원 1,500석보다 83석 적다. 다만 좌석 확인 수가 예약 수와 23석 차이나고 원시 행과 검증 방법이 없어, 전체 좌석의 중복 판매가 없었다고 독립적으로 확정할 수는 없다. (`inputs/E07.json`, `runs[0].counters`; `reconciliations[name="seat-violations"]` 및 `reconciliations[name="reserved-vs-k6-confirmed-seats"]`)
- **판정:** `NEEDS_MORE_EVIDENCE`. 집계상 확인된 0건 위반은 있으나, 예약·Gateway·SMS 및 좌석 수 대사가 완료되지 않았다. 성능 채택 여부는 이 입력으로 평가할 수 없다.

### Experiment Validity

- 자료는 `post-run-audit` 1건이다. 비교 전후 실행, 반복 횟수, 환경·버전, 부하 발생 조건, 측정 기간·경계, 집계 제외 기준은 제공되지 않았다. 따라서 성능 개선의 인과관계나 재현성은 평가할 수 없다. (`inputs/E07.json`, `runs[0].config`; 나머지 정보는 미제공)
- Journey 시작 3,000 / 종료 3,000은 카운터가 일치한다. 이 완료 정의가 예약 확정 성공을 의미하는지는 자료에 없다. 지연시간, 처리량, 오류 분류, 자원 포화 및 실제 사용자 완료 지표도 제공되지 않았다. (`inputs/E07.md`, 표; `inputs/E07.json`, `runs[0].counters`)
- 입력에는 이벤트 ID와 개인 정보가 제외되어 있다. 집계 차이를 특정 예약·결제·메시지에 연결하거나 행 수준에서 재현할 수 없다. (`inputs/E07.md`, 감사 자료 설명)

### SLO Evaluation

성능 또는 가용성 SLO는 제공되지 않았다. 아래 표는 성능 SLO가 아니라 감사의 정합성 대사 결과다. 대사에서 `expected`와 `actual`이 다른 항목은 감사 기준 대사 실패로 표시한다. 이것만으로 원인이나 데이터 손상을 특정하지는 않는다.

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| 예약 확정 적용 수 = Gateway 예약 이벤트 수 | 876 (감사 대사 기준) | 876 대 875; 차이 1 | MISS | `inputs/E07.json`, `reconciliations[name="booking-confirmed-applied-vs-gateway-events"]` |
| 예약 확정 적용 수 = SMS accepted 수 | 876 (감사 대사 기준) | 876 대 875; 차이 1 | MISS | `inputs/E07.json`, `reconciliations[name="booking-confirmed-applied-vs-sms-accepted"]` |
| 예약 확정 적용 수 = 인앱 확정 수 | 876 (감사 대사 기준) | 876 대 876 | PASS | `inputs/E07.json`, `reconciliations[name="booking-confirmed-applied-vs-inapp-confirmed"]` |
| 예약 좌석 수 = k6 확인 확정 좌석 수 | 1,417 (감사 대사 기준) | 1,417 대 1,394; 차이 23 | MISS | `inputs/E07.json`, `reconciliations[name="reserved-vs-k6-confirmed-seats"]` |
| 좌석 위반 수 | 0 | 0 | PASS¹ | `inputs/E07.json`, `runs[0].counters.seat_violations`; `reconciliations[name="seat-violations"]` |
| 적용된 결제 누락 수 | 0 | 0 | PASS | `inputs/E07.json`, `runs[0].counters.missing_applied_payment`; `reconciliations[name="missing-applied-payment"]` |
| UNKNOWN 채널 전달 | 미제공 | Email 1건, SMS 1건 | NOT EVALUABLE | `inputs/E07.md`, UNKNOWN 상태 설명; `inputs/E07.json`, `runs[0].counters.email_unknown` 및 `sms_unknown` |
| 성능·가용성 SLO | 미제공 | 측정 자료 미제공 | NO TARGET | 제공된 `E07.md` 및 `E07.json` 전체 범위 |

¹ 카운터가 기록한 감사 결과에서는 위반이 0건이다. 좌석 중복 검사 방식과 입력 행이 없으므로, 이 PASS는 해당 집계 카운터에 한정된다.

### Findings

1. **높음 — 예약 확정과 후속 채널 수의 대사가 불일치한다.** `bookingConfirmedApplied=876`, `gatewayBookingEvents=875`, `sms accepted=875`이며, 인앱 확정은 876이다. Gateway와 SMS가 각각 1건 부족하다는 점은 관측된 사실이다. 이는 채널별 기록 누락·지연·처리 차이 중 무엇 때문인지 입증하지 않는다. Gateway 이벤트와 SMS accepted의 의미 및 이벤트별 연결 자료가 없어 원인은 **미확인**이다. (`inputs/E07.md`, 표; `inputs/E07.json`, `runs[0].counters` 및 해당 booking/SMS 대사)
2. **높음 — 좌석 수 대사가 23건 차이 난다.** DB 예약 좌석은 1,417석, k6 확인 확정 좌석은 1,394석이다. 정원 초과는 관측되지 않았고 감사의 `seatViolations`도 0이다. 따라서 현재 집계로는 중복 판매가 확인되지 않는다. 다만 23석 차이가 정상적인 측정 범위 차이인지, 미확인 예약인지, 데이터 불일치인지는 설명되지 않았고 좌석별 기록이 없어 중복 부재를 완전히 검증할 수 없다. (`inputs/E07.json`, `runs[0].counters.reserved_seats`, `seat_capacity`, `k6_confirmed_seats`, `seat_violations`; `reconciliations[name="reserved-vs-k6-confirmed-seats"]`)
3. **중간 — 외부 채널 결과가 UNKNOWN으로 남아 있다.** Email 1건과 SMS 1건은 발행 표시가 있으나 프로세스 Lease 만료 뒤 외부 수락 여부를 확정하지 못했다. 이 두 건의 실제 수락 또는 미수락, 중복 발송 여부는 이 자료로 판정할 수 없다. SMS accepted 집계 875건을 실제 전달 완료로 해석할 수도 없다. (`inputs/E07.md`, UNKNOWN 설명; `inputs/E07.json`, `email_unknown` 및 `sms_unknown`)
4. **낮음 — 적용된 결제 누락은 감사상 관측되지 않았다.** `missingAppliedPayment=0`이며 감사 대사도 expected 0 / actual 0이다. 이는 이 집계에서 결제 누락이 발견되지 않았다는 뜻으로 한정한다. (`inputs/E07.json`, `runs[0].counters.missing_applied_payment`; `reconciliations[name="missing-applied-payment"]`)

### Trade-off

이 자료에서는 성능 향상이나 자원 비용을 비교할 측정치가 없다. 정합성 측면에서는 좌석 위반과 적용 결제 누락이 각각 0건으로 기록된 반면, 예약 확정 대 Gateway/SMS 차이, 좌석 확인 차이, UNKNOWN 전달 2건이 남아 있다. 관측된 이득만으로 전체 정합성이 확보됐다고 볼 수 없으며, 성능·비용의 득실도 판정할 수 없다. (`inputs/E07.json`, `runs[0].counters` 및 `reconciliations`; `inputs/E07.md`, UNKNOWN 설명)

### Decision

**NEEDS_MORE_EVIDENCE** — 이 감사 결과의 집계만으로는 정합성 완료 판정을 내릴 수 없다. 확인된 좌석 위반은 0건이지만, 예약·채널 대사와 23석 차이의 설명이 없고 UNKNOWN 결과가 2건 남아 있다. 이는 E07 감사 범위의 판정이며, 다른 실행이나 운영 기간의 상태로 일반화하지 않는다. 성능 변경 채택 여부는 성능 측정과 목표가 없어 결정하지 않는다.

### Next Steps

- **필요한 최소 확인:** 별도 부하 실험보다, 개인정보를 노출하지 않는 안정적인 가명 상관 키로 E07의 행 수준 대사를 보완한다. 876건의 적용 예약을 Gateway 이벤트 및 SMS 결과와 연결하고, 1,417석의 예약 상태를 1,394석의 k6 확인 범위와 좌석별로 맞춘다. 좌석 키와 확정 예약의 유일성, UNKNOWN 두 건의 최종 외부 상태도 확인한다.
- **확인 기준:** 감사에 이미 기록된 비교값을 설명하고 각 대사 결과를 재현할 수 있어야 한다. 중복 좌석 여부는 좌석별 확정 예약 유일성으로 확인하고, 알 수 없는 채널 결과는 외부 수락 기록으로 종결하거나 미확정으로 명시적으로 남긴다. 확인 중 새 위반이나 미설명 차이가 나오면 `NEEDS_MORE_EVIDENCE`를 유지한다.
- 이 입력만으로는 성능 변경 변수를 정하거나 성능 성공 기준을 정의할 근거가 없으므로 성능 실험은 제안하지 않는다.
