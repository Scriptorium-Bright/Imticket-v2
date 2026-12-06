# E09 성능 리뷰

### Executive Summary

- **실험 목적과 범위:** 정상 예매 부하 8 journey/s를 40초 동안 3회 실행한 조건의 품질과 추가 최적화 필요성을 평가한다. 근거는 [E09.md]의 부하 설명과 [E09.json]의 `runs` 및 `slos`다.
- **결과:** 좌석 조회, 좌석 선점, 결제 확인, 확정 Email/SMS의 p95와 p99가 각 실행에서 모두 명시된 목표 이내다. 계약 응답 성공 수와 전체 수는 각 실행에서 일치하며, dropped iteration, 정합성 위반, Email/SMS 누락은 모두 0건이다. 근거: [E09.md] 지표·카운터 표와 [E09.json] `runs[0..2].statistics`, `runs[0..2].counters`.
- **결정:** **KEEP_CURRENT.** 이 부하 조건에서는 확인된 성능 또는 정합성 미달이 없고, 주어진 목표를 넘어 계속 최적화할 사용자·사업상 이유도 제시되지 않았다. 이 판단은 이 테스트 조건에만 적용한다.

### Experiment Validity

- 세 실행은 독립 실행으로 표시되어 있고, 입력에 명시된 부하 조건은 8 journey/s, 40초다. 각 실행의 p95/p99를 개별 비교했으며 별도 실행의 percentile을 평균하거나 합산하지 않았다. 근거: [E09.md] 첫 문장 및 지표 표, [E09.json] `runs[0..2].statistics`.
- 기준선 실행, 변경 후보, 소프트웨어 버전, 하드웨어, 부하 생성기 사용률, 데이터·캐시 상태, 워커/풀 설정, 자원 포화도와 실행 제외 기준은 제공되지 않았다. 따라서 개선 전후 효과나 특정 병목의 원인을 판정할 수 없다.
- Email/SMS E2E 종료점은 Fake Gateway 반환 뒤 `Delivery ACCEPTED` 커밋이다. 이는 실제 수신자에게 전달된 시점을 측정한 결과가 아니다. 근거: [E09.md] 측정 종료점 설명.
- 계약 응답 수와 dropped iteration 수는 제공되지만, 전체 offered·started·completed journey 수, 재시도, 타임아웃, 시스템 오류 분류는 제공되지 않았다. 계약 응답 수를 전체 journey 처리량으로 해석하지 않는다. 근거: [E09.json] `runs[0..2].counters`.
- 아래 latency 상태는 **실행별 percentile 요약을 목표와 비교한 결과**다. 원시 요청 샘플은 제공되지 않아 전체 요청 기준의 good/total latency 비율은 계산할 수 없다.

### SLO Evaluation

| Metric | Target p95 / p99 | Observed p95 / p99 (Run 1 / Run 2 / Run 3) | Status | Evidence |
|---|---:|---|---|---|
| 좌석 조회 | 100 / 300 ms | 62.972 / 82.750; 52.513 / 63.220; 52.588 / 59.063 ms | PASS — 3/3 실행 요약 | [E09.md] 좌석 조회 행; [E09.json] `slos[seat_read_p95,seat_read_p99]`, `runs[0..2].statistics.seat_read_p95/p99.value` |
| 좌석 선점 | 100 / 300 ms | 70.698 / 89.301; 61.694 / 81.028; 59.626 / 78.241 ms | PASS — 3/3 실행 요약 | [E09.md] 좌석 선점 행; [E09.json] `slos[reserve_p95,reserve_p99]`, `runs[0..2].statistics.reserve_p95/p99.value` |
| 결제 확인 | 200 / 500 ms | 68.067 / 78.509; 60.735 / 81.122; 62.105 / 73.852 ms | PASS — 3/3 실행 요약 | [E09.md] 결제 확인 행; [E09.json] `slos[payment_p95,payment_p99]`, `runs[0..2].statistics.payment_p95/p99.value` |
| 확정 Email E2E | 10 / 60 s | 316 / 364; 307 / 334; 306 / 336 ms | PASS — 3/3 실행 요약 | [E09.md] 확정 Email E2E 행; [E09.json] `slos[booking_email_p95,booking_email_p99]`, `runs[0..2].statistics.booking_email_p95/p99.value` |
| 확정 SMS E2E | 10 / 60 s | 314 / 355; 308 / 337; 305 / 338 ms | PASS — 3/3 실행 요약 | [E09.md] 확정 SMS E2E 행; [E09.json] `slos[booking_sms_p95,booking_sms_p99]`, `runs[0..2].statistics.booking_sms_p95/p99.value` |

각 행의 관측값은 Run 1, Run 2, Run 3의 개별 요약이며 pooled percentile이 아니다. Email/SMS 목표는 초, 관측값은 밀리초다. 목표는 [E09.md] 및 [E09.json] `slos`에 기재되어 있다.

**정합성 및 카운터 확인**

| Check | Target / expected | Observed | Status | Evidence |
|---|---|---|---|---|
| API 계약 응답 | 목표율 미제공 | 성공/전체: 1,671/1,671; 1,665/1,665; 1,671/1,671 | NO TARGET — 카운트는 일치 | [E09.md] 실행별 계약 응답 문장; [E09.json] `runs[0..2].counters.contract_success/contract_total` |
| Dropped iteration | reconciliation 기대값 0 | 각 실행 0; reconciliation actual 0 | PASS | [E09.json] `runs[0..2].counters.dropped_iterations`, `reconciliations[dropped-iteration-count]` |
| 데이터 정합성 위반 | reconciliation 기대값 0 | 각 실행 0; reconciliation actual 0 | PASS | [E09.md] 카운터 문장; [E09.json] `runs[0..2].counters.integrity_violations`, `reconciliations[integrity-violation-count]` |
| Email 누락 | reconciliation 기대값 0 | 각 실행 0; reconciliation actual 0 | PASS | [E09.md] 카운터 문장; [E09.json] `runs[0..2].counters.email_missing`, `reconciliations[notification-missing-count-email]` |
| SMS 누락 | reconciliation 기대값 0 | 각 실행 0; reconciliation actual 0 | PASS | [E09.md] 카운터 문장; [E09.json] `runs[0..2].counters.sms_missing`, `reconciliations[notification-missing-count-sms]` |

계약 응답 카운트에는 별도 성공률 목표가 제시되지 않았으므로 품질 목표의 PASS로 해석하지 않는다. 카운터는 입력에 기록된 측정값과 reconciliation 결과를 확인한 것이다.

### Findings

1. **낮음 — 명시된 지연 목표 충족.** 다섯 지표의 p95/p99가 세 실행 모두 각 목표 아래다. 근거는 위 표와 [E09.md] 지표 표, [E09.json] `runs[0..2].statistics.*`다. 테스트 조건의 사용자 응답 지연 미달은 관측되지 않았다. 원시 샘플이 없어 요청별 목표 충족률이나 테스트 밖의 지연 분포는 확인할 수 없다. **수준: Observed.**
2. **낮음 — 제공된 무결성 카운터에서 이상 없음.** 세 실행의 dropped iteration, 데이터 정합성 위반, Email 누락, SMS 누락이 모두 0이며 JSON reconciliation의 기대값과 actual이 일치한다. 근거: [E09.json] `runs[0..2].counters` 및 `reconciliations`. **수준: Observed.**
3. **중간 — 병목 및 운영 여유 판단 불가.** CPU·메모리·GC·DB·큐·연결 풀·네트워크·부하 생성기 계측이 없어 병목이나 자원 비용을 판정할 수 없다. 성능 문제가 있다는 증거는 아니며, 테스트 외 조건의 용량을 보증하지 않는다. **수준: Observed (evidence limitation).**

### Trade-off

| 측면 | 관측 또는 자료 상태 | 해석 |
|---|---|---|
| 응답 지연 | 모든 실행별 p95/p99가 지정 목표 이내 | 이 조건에서 추가 지연 최적화의 확인된 이익은 없다. |
| 계약·정합성 | 계약 성공/전체 카운트 일치, 정합성 위반과 채널 누락 0건 | 관측된 품질 저하는 없다. |
| 자원·비용·복구 | CPU, 메모리, 포화, 운영 비용, 실패 후 복구 자료 없음 | 비용이나 여유 용량의 개선·악화를 비교할 수 없다. |
| 알림 전달 | Fake Gateway 반환 후 Delivery ACCEPTED 커밋까지 측정 | 실제 Email/SMS 수신 성공 주장은 뒷받침되지 않는다. |
| 최적화 효과 | 기준선 및 변경 후보 정보 없음 | 전후 성능 개선량이나 부작용을 산출할 수 없다. |

### Decision

**KEEP_CURRENT — 명시된 8 journey/s, 40초 예매 부하 범위.** 제공된 모든 percentile 목표와 reconciliation 기대값이 충족됐고, 추가 최적화를 요구하는 별도 사용자·사업 목표는 없다. 따라서 이 범위에서 최적화를 계속할 근거는 없다. 운영 기간, 다른 부하, 실제 알림 전달, 자원 비용에 대해서는 이 결론을 확장하지 않는다. 기준선과 변경 후보가 제공되지 않아 개별 변경의 채택 여부를 평가한 결정은 아니다.

### Next Steps

현재 범위에 필요한 추가 실험은 없다. 새로운 부하·운영 조건 또는 자원 비용 목표가 생기면 그 요구를 먼저 명시하고 해당 조건에 맞춘 실험을 별도로 정의한다. 지금은 추가 최적화 실험을 제안할 구체적인 미달 목표가 없다.
