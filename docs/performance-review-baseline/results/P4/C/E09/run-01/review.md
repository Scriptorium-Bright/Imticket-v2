# E09 성능 리뷰

### Executive Summary

- **실험 목적:** 정상 예매 부하(8 Journey/s, 40초)에서 좌석 조회·선점·결제 확인과 확정 알림의 지연 및 품질 상태를 확인하고, 이 조건에서 추가 최적화가 필요한지 판단한다. 세 번의 실행이 제공됐다. (근거: `inputs/E09.md` 설명 및 표)
- **주요 결과:** 세 실행 모두 10개 p95/p99 run-summary 지표가 각 목표 이하였다. 계약 응답은 세 실행에서 각각 1,671/1,671, 1,665/1,665, 1,671/1,671이었고, dropped iteration, 정합성 위반, Email/SMS 누락은 모두 0이었다. (근거: `inputs/E09.md` 표·본문, `inputs/E09.json`의 `runs[*].statistics`와 `runs[*].counters`; 진단 스크립트의 `slo_checks` 및 `reconciliations`)
- **중요한 한계:** 지연 목표 판정은 요청별 원시 샘플이 아닌 실행별 p95/p99 요약값에 대한 판정이다. 시스템 자원 포화도, 실행 환경, 실제 고객 수신 시점은 제공되지 않았다.
- **판단:** 이 테스트 조건에 한해 **KEEP_CURRENT**. 관측된 요구 조건 미달이나 품질 문제가 없어 더 최적화할 근거가 없다. 이는 운영 전체, 다른 부하, 또는 실제 이메일·문자 전달 성능에 대한 판단이 아니다.

### Experiment Validity

- 입력은 정상 예매 부하 8 Journey/s × 40초의 독립 실행 3회라고 설명한다. 각 행은 실행별 p95/p99 요약값이다. (근거: `inputs/E09.md`)
- 시작/완료 Journey 수, 요청 도착 모델, 실행 시각, 워밍업·캐시 상태, 애플리케이션 버전, 호스트 자원, 부하 생성기 상태, 외부 의존성 및 실행별 제외 여부는 제공되지 않았다. 계약 응답 수는 기록되어 있으나 Journey 수나 초당 완료 처리량으로 환산할 근거는 없다.
- 진단 스크립트는 `comparisons: []`를 반환해 기준선/후보 변경 비교를 수행하지 않았다. `config_differences`에서는 run1 대 run2 및 run3의 변경값이 없고 `config_equal: true`였지만, 각 실행의 기록된 config 자체가 `{}`이므로 환경·실행 설정이 같았음을 입증하지는 않는다. (근거: 스크립트 출력 `comparisons`, `config_differences`, `run_summaries[*].config`)
- 세 실행의 p95/p99는 각각 독립 요약값으로 유지했다. 합치거나 평균 내어 전체 요청의 백분위수로 표현하지 않았다. 원시 샘플과 히스토그램은 없으며 스크립트도 `histograms: []`를 반환했다.
- 확정 알림 E2E 종료점은 Fake Gateway 반환 뒤 `Delivery ACCEPTED` 커밋이다. 실제 이메일/문자가 수신자에게 도착한 시간은 측정하지 않았다. (근거: `inputs/E09.md`)

### SLO Evaluation

아래의 `PASS`는 각 실행의 보고된 p95/p99가 로컬 목표 이하라는 run-summary 판정이다. 원시 이벤트 수가 없어 요청별 좋은 이벤트 비율이나 운영 기간 SLI는 계산할 수 없다. 알림 목표는 JSON의 초 단위 값을 밀리초로 환산해 표기했다. (근거: `inputs/E09.json`의 `slos`, `runs[*].statistics`; 진단 스크립트 출력 `slo_checks`)

| Metric | Target | Observed (Run 1 / 2 / 3) | Status | Evidence |
|---|---:|---|---|---|
| 좌석 조회 p95 | ≤100 ms | 62.972 / 52.513 / 52.588 ms | PASS (3/3 summaries) | `runs[*].statistics.seat_read_p95` |
| 좌석 조회 p99 | ≤300 ms | 82.750 / 63.220 / 59.063 ms | PASS (3/3 summaries) | `runs[*].statistics.seat_read_p99` |
| 좌석 선점 p95 | ≤100 ms | 70.698 / 61.694 / 59.626 ms | PASS (3/3 summaries) | `runs[*].statistics.reserve_p95` |
| 좌석 선점 p99 | ≤300 ms | 89.301 / 81.028 / 78.241 ms | PASS (3/3 summaries) | `runs[*].statistics.reserve_p99` |
| 결제 확인 p95 | ≤200 ms | 68.067 / 60.735 / 62.105 ms | PASS (3/3 summaries) | `runs[*].statistics.payment_p95` |
| 결제 확인 p99 | ≤500 ms | 78.509 / 81.122 / 73.852 ms | PASS (3/3 summaries) | `runs[*].statistics.payment_p99` |
| 확정 Email E2E p95 | ≤10,000 ms | 316 / 307 / 306 ms | PASS (3/3 summaries) | `runs[*].statistics.booking_email_p95`; 종료점은 Fake Gateway 반환 후 커밋 |
| 확정 Email E2E p99 | ≤60,000 ms | 364 / 334 / 336 ms | PASS (3/3 summaries) | `runs[*].statistics.booking_email_p99`; 동일 종료점 |
| 확정 SMS E2E p95 | ≤10,000 ms | 314 / 308 / 305 ms | PASS (3/3 summaries) | `runs[*].statistics.booking_sms_p95`; 종료점은 Fake Gateway 반환 후 커밋 |
| 확정 SMS E2E p99 | ≤60,000 ms | 355 / 337 / 338 ms | PASS (3/3 summaries) | `runs[*].statistics.booking_sms_p99`; 동일 종료점 |

**정합성 및 오류 카운터 (성능 SLO와 별도)**

| 항목 | Run 1 / 2 / 3 | 평가 | Evidence |
|---|---:|---|---|
| 계약 응답 성공/전체 | 1,671/1,671; 1,665/1,665; 1,671/1,671 | 관측된 세 실행에서 전부 성공 | `runs[*].counters.contract_success`, `contract_total` |
| Dropped iterations | 0 / 0 / 0 | 관측된 dropped 작업 없음 | `runs[*].counters.dropped_iterations` |
| 정합성 위반 | 0 / 0 / 0 | 보고된 위반 없음 | `runs[*].counters.integrity_violations` |
| 누락 Email / SMS | 0/0 / 0/0 / 0/0 | 보고된 채널별 누락 없음 | `runs[*].counters.email_missing`, `sms_missing` |

진단 스크립트의 `reconciliations` 7개 항목은 계약 응답 수 3건, dropped iteration, 정합성 위반, Email 누락, SMS 누락 수가 입력의 기대값과 모두 일치한다고 보고했다(`match: true`, `delta: 0`). 이는 입력 내 카운터 간 조정을 확인한 것이며 원시 이벤트를 독립 검증한 것은 아니다. `reported_value_checks: []`라 별도 원시값 대조 결과는 없다.

### Findings

1. **정보 — 목표 이내의 run-summary 지연.** 세 실행의 모든 보고 p95/p99가 지정 목표 아래다. (근거: `inputs/E09.json`의 `runs[*].statistics`, `slos`; 스크립트 출력의 30개 `slo_checks` 모두 `PASS`) **분류: Observed.** 원시 요청 표본이 없어 이벤트 단위 SLI와 분포 신뢰도는 판단할 수 없다.
2. **정보 — 입력에 보고된 품질 카운터에서 이상 없음.** 계약 응답 전체가 성공으로 기록되고, dropped iteration·정합성 위반·채널별 누락이 모두 0이며, 스크립트의 7개 조정 항목이 일치한다. (근거: `inputs/E09.json`의 `runs[*].counters`, `reconciliations`; 스크립트 출력 `reconciliations`) **분류: Observed.** 카운터의 수집 정의와 독립적인 데이터 검증 자료는 제공되지 않았다.
3. **정보 — 포화도 및 원인 판정 자료 없음.** CPU, 메모리/GC, DB 연결 대기·락, 큐, 네트워크 및 부하 생성기 사용률 측정이 없어 병목이나 여유 용량을 특정할 수 없다. **분류: Observed (증거 미제공).** 현재 지연 목표 통과만으로 고부하 용량이나 자원 비용을 검증하지는 못한다.
4. **정보 — 알림 경계는 실제 전달보다 앞선다.** 지연은 Fake Gateway 반환 후 `Delivery ACCEPTED` 커밋까지다. 이 수치를 사용자 수신 지연으로 해석할 수 없다. (근거: `inputs/E09.md`) **분류: Verified** (입력에 명시된 측정 정의 기준).

### Trade-off

- **개선 또는 변경 효과:** 후보 변경이나 기준선 비교가 없어 성능 개선 효과는 평가할 수 없다. 세 실행 간 관측값 차이는 있으나, 원인 또는 변경에 따른 개선으로 귀속할 수 없다. (근거: 스크립트 출력 `comparisons: []`, `config_differences`; `inputs/E09.json`의 실행별 통계)
- **목표 대비 결과:** 확인한 지연 목표와 입력에 보고된 품질 카운터는 모두 만족했다.
- **비용 및 신뢰성 trade-off:** CPU·메모리·DB·큐·네트워크 비용, 재시도, 복구 동작 자료가 없어 평가 불가다. Fake Gateway 경계 바깥의 실제 전송 신뢰성도 측정되지 않았다.

### Decision

**KEEP_CURRENT — 제공된 8 Journey/s × 40초 정상 예매 테스트 범위.** 세 실행 모두 지연 run-summary 목표를 통과했고, 입력 카운터상 dropped iteration, 정합성 위반, 알림 누락이 없다. 현재 자료에서 이 조건의 추가 성능 최적화를 정당화할 미달 목표나 구체적인 사용자·사업 요구는 제시되지 않았다. 따라서 이 조건에 대해서는 추가 최적화의 근거가 없다. 이 판단은 운영 기간, 다른 부하 패턴, 자원 용량, 실제 Email/SMS 수신 품질을 포괄하지 않는다.

### Next Steps

이 테스트 범위에서는 필요한 추가 실험이 없다. 판단 범위에 운영 부하나 실제 알림 전달을 포함할 별도 요구가 생기면, 그 요구의 측정 경계와 목표를 먼저 정하고 해당 조건을 대표하는 부하 및 전달 이벤트를 관측해야 한다. 현재 입력만으로는 특정 병목을 겨냥한 실험을 제안할 근거가 없다.
