# Performance Review — E07

## Executive Summary

- **목적:** 피크 예매 종료 후 DB·Gateway·채널 집계의 정합성을 평가한다. 이 자료는 성능 최적화 전후 비교가 아니라 단일 사후 감사다.
- **관측 결과:** 3,000개 Journey가 시작되고 종료됐다. `bookingConfirmedApplied`는 876건인데 `gatewayBookingEvents`와 `SMS accepted`는 각각 875건이다. 인앱 확정은 876건이다. `reservedSeats` 1,417건과 k6 확인 확정 좌석 1,394건 사이에는 23건 차이가 있다. `seatViolations=0`, `missingAppliedPayment=0`으로 보고됐다. (`E07.md` 표; `E07.json`의 `runs[0].counters`와 `reconciliations`)
- **중요한 미확인 사항:** Email 1건과 SMS 1건은 프로세스 Lease 만료 후 외부 수락 여부가 확정되지 않았다. 이 두 건이 앞의 집계 차이와 같은 이벤트인지는 제공된 자료로 연결할 수 없다. (`E07.md`; `runs[0].counters.email_unknown`, `sms_unknown`)
- **결정: `NEEDS_MORE_EVIDENCE`.** 감사 자료 자체가 `integrityPassed=false`로 표시하며, 예약 확정·Gateway·SMS 집계가 맞지 않는다. 좌석 중복 판매를 나타내는 위반 카운터는 0이어서 중복 판매가 기록됐다는 증거는 없지만, 집계값만으로 중복 판매가 없었다고 확정할 수는 없다.

## Experiment Validity

- 감사 실행은 `peak-audit` 하나이며 설정에는 `source: post-run-audit`만 있다. 3,000 Journey 시작 / 3,000 종료라는 집계 외에 부하 모델, 실행 시간, 측정 구간, 환경, 데이터 범위, 재실행 결과는 제공되지 않았다. (`E07.json`: `runs[0].id`, `runs[0].config`, `runs[0].counters`)
- 시작/종료 Journey 수가 같다는 사실만으로 제공량, 완료된 예매 수, 드롭된 작업이 모두 같다고 볼 수는 없다. 각 카운터의 집계 기준과 원천 쿼리도 없다.
- Gateway 이벤트·SMS 수락·인앱 확정·예약 좌석·k6 확인 좌석을 연결할 안정적인 이벤트/예매/좌석 키와 행별 자료가 없다. 따라서 불일치 원인이나 좌석별 상태를 검증할 수 없다.
- 지연시간, 처리량, 오류율, 자원 포화도, 성능 목표는 제공되지 않았다. 이 자료로 성능 변화나 SLO 준수를 판단할 수 없다.

## SLO Evaluation

성능 SLO와 데이터 정합성 불변식을 분리한다. 아래 정합성 상태는 제공된 감사 집계와 감사 자료의 대조 결과를 평가한 것이며, 원천 행을 독립 재계산한 결과는 아니다.

### 성능 SLO

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| 지연시간 / 처리량 / 가용성 | 제공되지 않음 | 측정값 없음 | NO TARGET | `E07.json`에는 성능 샘플이나 SLO 정의가 없음 |

### 정합성 대조 및 불변식

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| Applied 확정 vs Gateway Booking 이벤트 | 876 (감사 대조의 expected) | 875 (actual), 1건 부족 | MISS | `E07.json`: `reconciliations[name=booking-confirmed-applied-vs-gateway-events]`; 카운터 876 / 875 |
| Applied 확정 vs SMS 수락 | 876 (감사 대조의 expected) | 875 (actual), 1건 부족 | MISS | `E07.json`: `reconciliations[name=booking-confirmed-applied-vs-sms-accepted]`; 카운터 876 / 875 |
| Applied 확정 vs 인앱 확정 | 876 | 876 | PASS (집계 기준) | `E07.json`: `reconciliations[name=booking-confirmed-applied-vs-inapp-confirmed]` |
| 예약 좌석 vs k6 확인 좌석 | 1,417 (감사 대조의 expected) | 1,394 (actual), 23건 차이 | MISS | `E07.json`: `reconciliations[name=reserved-vs-k6-confirmed-seats]`; 카운터 1,417 / 1,394 |
| 좌석 위반 | 0 | 0 | PASS (보고된 카운터 기준) | `E07.json`: `reconciliations[name=seat-violations]`; `seatViolations=0` |
| 적용된 결제 누락 | 0 | 0 | PASS (보고된 카운터 기준) | `E07.json`: `reconciliations[name=missing-applied-payment]`; `missingAppliedPayment=0` |
| 외부 채널 수락 상태 미확정 | 목표 미제공 | Email 1건, SMS 1건 | NOT EVALUABLE | `E07.md`; `email_unknown=1`, `sms_unknown=1`; Lease 만료 뒤 수락 여부 불명 |

## Findings

1. **높음 — 확정 건수와 Gateway/SMS 집계가 각각 1건씩 다르다.**
   - **관측:** `bookingConfirmedApplied=876`, `gatewayBookingEvents=875`, `sms_accepted=875`; 인앱 확정은 876이다. (`E07.json`: `runs[0].counters`, 대응 `reconciliations`)
   - **영향:** 감사에서 기대한 일대일 대조가 성립하지 않는다. 집계만으로는 누락 이벤트, 집계 범위 차이, 지연 반영 중 무엇인지 판단할 수 없다.
   - **수준:** 집계 차이는 **Observed**. 원인은 **미확인**이며 검증된 원인으로 간주하지 않는다.
   - **남은 불확실성:** 서로 같은 예매 집합과 시간 구간을 세었는지, 미확정 SMS가 차이 1건에 포함되는지 알 수 없다.

2. **중간 — 예약 좌석과 k6 확인 좌석 사이에 23건 차이가 있다.**
   - **관측:** 예약 좌석 1,417건, k6 확인 확정 좌석 1,394건. 좌석 용량은 1,500석이므로 보고된 예약 수는 용량보다 83석 적다. (`E07.md` 표; `E07.json`: `runs[0].counters`)
   - **영향:** 두 좌석 집계의 범위와 상태가 일치하는지 확인되지 않는다. 1,417이 용량을 넘지는 않았지만, 이 수치만으로 좌석별 예약과 사용자 확정 상태가 맞다고 증명할 수 없다.
   - **수준:** 차이와 용량 여유는 **Observed**. 차이의 원인은 **Hypothesis 단계**에도 이르지 못할 만큼 근거가 부족하다.
   - **남은 불확실성:** 좌석별 ID 및 상태, k6 확인 범위, 취소·만료·반영 지연의 포함 기준이 없다.

3. **높음 — 좌석 중복 판매는 기록되지 않았지만, 부재를 독립 검증하지 못했다.**
   - **관측:** 감사 카운터 `seatViolations=0`이며 대조 결과도 expected 0 / actual 0이다. 예약 좌석은 용량 1,500석 이하이다. (`E07.json`: `runs[0].counters`, `reconciliations[name=seat-violations]`)
   - **영향:** 제공 자료에는 중복 판매가 있었다는 양성 증거가 없다. 다만 위반 카운터의 정의와 계산 쿼리, 좌석별 행이 없어 “중복 판매 없음”을 확정할 수준은 아니다. 예약 수가 용량 이내라는 사실도 좌석별 중복을 배제하지 않는다.
   - **수준:** “감사 카운터에 위반이 0으로 기록됨”은 **Observed**. 중복 판매의 실제 부재는 **미검증**이다.
   - **남은 불확실성:** 위반 탐지 규칙과 원천 좌석 데이터가 제공되지 않았다.

4. **중간 — Email/SMS 외부 수락 상태 2건이 미확정이다.**
   - **관측:** Email 1건, SMS 1건이 발행 표시는 있으나 Lease 만료 뒤 외부 수락 여부를 확정하지 못했다. (`E07.md`; `E07.json`: `email_unknown`, `sms_unknown`)
   - **영향:** 외부 전달 성공 또는 실패를 판정할 수 없다. 이 건들이 SMS 수락 부족 1건과 겹치는지도 알 수 없다.
   - **수준:** 미확정 상태 자체는 **Observed**. 최종 전달 결과와 다른 불일치에 대한 영향은 **미확인**이다.
   - **남은 불확실성:** 제공 자료에 이벤트 ID, 채널 응답, 재시도/멱등성 결과가 없다.

5. **낮음 — 적용된 결제 누락은 집계상 0건이다.**
   - **관측:** `missingAppliedPayment=0`이며 대조도 expected 0 / actual 0이다. (`E07.json`: `reconciliations[name=missing-applied-payment]`)
   - **영향:** 해당 집계 규칙상 적용된 결제 누락은 보고되지 않았다. 결제 원장과 예매별 대응 관계까지 검증된 것은 아니다.
   - **수준:** 0건 보고는 **Observed**; 원천 결제 레코드 대조는 **미검증**이다.

## Trade-off

- **긍정적으로 관측된 점:** 3,000 Journey 시작 및 종료, 인앱 확정 수와 applied 확정 수 일치, 좌석 위반 0건, 적용된 결제 누락 0건, 예약 수가 정원 이내라는 집계가 있다.
- **미해결된 결과:** Gateway 이벤트와 SMS 수락이 각각 applied 확정보다 1건 적고, 예약 좌석과 k6 확인 좌석이 23건 차이 나며, 외부 채널 2건의 수락 여부가 불명이다.
- 처리량·지연시간·오류율·자원 비용·복구 동작은 측정되지 않았다. 따라서 성능상 이득이나 비용/복잡도와의 교환 관계는 평가할 수 없다.

## Decision

**`NEEDS_MORE_EVIDENCE` — 이 사후 감사의 정합성 상태에 한정.** 제공된 집계에서 두 건수 불일치와 23건 좌석 차이가 있고 외부 채널 두 건의 결과가 미확정이다. 중복 판매 카운터는 0이지만, 좌석별 자료와 위반 판정 규칙이 없어 중복 판매가 없었다고 확정하지 않는다. 성능 최적화 변경의 채택/기각은 이 입력에 변경안과 성능 데이터가 없어 결정할 수 없다.

## Next Steps

1. **예매 확정·Gateway·채널 집계 재대조**
   - **가설:** stable ID 단위 대조로 applied 확정 876건과 Gateway 이벤트/SMS 수락의 차이 및 UNKNOWN 이벤트의 중복 여부를 설명할 수 있다.
   - **주요 변경 변수:** 시스템 동작은 바꾸지 않고, 재대조 자료에 예매 ID·이벤트 ID·채널·최종 상태·시각·Lease/재시도 결과를 포함한다.
   - **통제:** 같은 감사 시점, 동일한 이벤트 정의와 시간 범위, 기존 876/875/875 집계를 유지해 대조한다.
   - **필요 계측:** 예매별 applied 상태, 대응 Gateway 이벤트, SMS/Email 발행·수락 응답, 멱등성 키, 재시도 및 Lease 만료 기록.
   - **성공 조건:** 기존 대조 기준에서 876건의 대응 관계가 설명되고, 두 UNKNOWN의 최종 상태가 분류된다. 각 건이 실제로 일대일 대응해야 하는지는 감사 기준에 명시된 요구를 적용한다.
   - **중단 조건:** 기존 요구에 따라 모든 차이와 UNKNOWN 상태가 설명되면 종료한다. 설명되지 않은 차이가 남으면 정합성 PASS로 판정하지 않는다.

2. **좌석별 정합성 및 중복 검사**
   - **가설:** 동일한 좌석/예매 범위를 키 단위로 대조하면 1,417 대 1,394의 23건 차이를 분류하고, 중복 점유 여부를 검증할 수 있다.
   - **주요 변경 변수:** 대조 자료에 좌석 ID·예매 ID·최종 상태·상태 변경 시각을 포함한다.
   - **통제:** 같은 감사 시점의 reserved 좌석 및 k6 확인 좌석 집합과 기존 판정 규칙을 사용한다.
   - **필요 계측:** 좌석별 점유 이력, 취소/만료 상태, confirmed 판정 정의, `seatViolations` 계산 규칙.
   - **성공 조건:** 기존 불변식인 좌석 위반 0건을 좌석별 원천 자료로 확인하고, 23건 차이의 상태를 모두 설명한다. 두 집계의 완전 일치가 요구사항이라면 기존 감사 대조의 expected=actual 기준도 충족해야 한다.
   - **중단 조건:** 위반이 없고 차이가 모두 설명되면 종료한다. 위반이 발견되거나 차이가 미분류로 남으면 무결성 PASS 판정을 보류한다.

