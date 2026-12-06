# E09 성능 리뷰

## Executive Summary

- **질문과 범위:** 정상 예매 부하 8 Journey/s, 40초 조건을 3회 수행한 품질 상태와 추가 최적화 필요성을 검토했다. 다른 부하, 운영 기간, 환경에 대한 판단은 범위 밖이다. [E09.md: 부하 설명]
- **결과:** 좌석 조회·선점·결제 확인 및 확정 Email/SMS의 p95/p99는 세 실행 모두 각 입력 목표 이내다. API 계약 응답은 매 실행의 성공/전체 수가 일치하고, dropped iteration·정합성 위반·채널 누락은 모두 0건이다. [E09.md: 결과표·후속 문장; E09.json: `runs[0..2].statistics`, `runs[0..2].counters`]
- **판정:** **KEEP_CURRENT** — 위 부하 조건에서 명시된 품질 기준이 충족되었고, 더 최적화할 구체적인 사용자·사업 요구나 비용 근거가 제시되지 않았다. 이 판단은 3회의 유한한 테스트와 Fake Gateway 기준의 알림 완료 경계에만 적용된다.
- **주요 한계:** 입력은 실행별 요약 percentile뿐이라 이벤트 단위 SLI 비율이나 통합 percentile은 계산할 수 없다. 알림 완료는 Fake Gateway 반환 뒤 `Delivery ACCEPTED` 커밋까지이며 실제 수신자 전달을 뜻하지 않는다. [E09.md: 알림 측정 종료점; evaluator diagnostics: `limitations`, `histograms: []`]

## Experiment Validity

- 입력 설명상 각 실행은 8 Journey/s × 40초의 같은 명목 부하이며, 세 실행의 p95/p99는 독립 실행별 통계다. [E09.md: 부하 설명·표 머리글]
- API 계약 응답 수는 Run 1 `1671/1671`, Run 2 `1665/1665`, Run 3 `1671/1671`이다. 이 수는 API 계약 응답 수이지 Journey 수로 해석하지 않는다. 각 실행에서 dropped iteration은 0이다. [E09.json: `runs[0..2].counters.contract_success`, `contract_total`, `dropped_iterations`]
- evaluator는 run1 대 run2/run3의 `config_equal: true`, `changed: []`를 보고했지만 각 실행의 `config`는 빈 객체다. 따라서 이는 입력된 설정 필드가 서로 같다는 뜻에 한정되며 버전, 호스트, 부하 발생기, 데이터, 워밍업, 외부 의존성 등이 동일했음을 증명하지 않는다. 그 정보는 제공되지 않았다. [evaluator output: `config_differences`; `run_summaries[].config`]
- 실행 제외 사유, 시간대별 부하·완료량, 생성기 자원, 환경·버전, 워밍업/캐시 상태는 제공되지 않았다. 제시된 결과만으로 운영 처리 용량이나 더 긴 기간의 안정성을 판단하지 않는다. [E09.md, E09.json: 제공 필드 범위]
- evaluator diagnostics: `comparisons: []`, `histograms: []`, `reported_value_checks: []`; 모든 제공 reconciliation은 `match: true`, `delta: 0`이다. 진단 제한에는 실행별 percentile을 합쳐 풀링하지 않음, 요약 통계만으로 이벤트 SLI를 산출하지 않음, 관측 차이나 설정 차이만으로 인과를 주장하지 않음, 누락 자료를 보정하지 않음이 포함된다. [evaluator output: 해당 키]

## SLO Evaluation

아래 관측 범위는 **각 실행의 보고 percentile 최솟값–최댓값**이다. 실행별 요약 체크이며 전체 요청을 합친 percentile이나 이벤트 단위 good/total 비율이 아니다. evaluator는 각 metric/run 체크를 모두 `PASS`로 판정했다. [E09.json: `runs[0..2].statistics`, `slos`; evaluator output: `slo_checks`]

| Metric | Target | Observed across runs | Status | Evidence |
|---|---:|---:|---|---|
| 좌석 조회 p95 | ≤100 ms | 52.513–62.972 ms | PASS (run-summary) | `seat_read_p95` |
| 좌석 조회 p99 | ≤300 ms | 59.063–82.750 ms | PASS (run-summary) | `seat_read_p99` |
| 좌석 선점 p95 | ≤100 ms | 59.626–70.698 ms | PASS (run-summary) | `reserve_p95` |
| 좌석 선점 p99 | ≤300 ms | 78.241–89.301 ms | PASS (run-summary) | `reserve_p99` |
| 결제 확인 p95 | ≤200 ms | 60.735–68.067 ms | PASS (run-summary) | `payment_p95` |
| 결제 확인 p99 | ≤500 ms | 73.852–81.122 ms | PASS (run-summary) | `payment_p99` |
| 확정 Email E2E p95 | ≤10 s | 306–316 ms | PASS (run-summary) | `booking_email_p95` |
| 확정 Email E2E p99 | ≤60 s | 334–364 ms | PASS (run-summary) | `booking_email_p99` |
| 확정 SMS E2E p95 | ≤10 s | 305–314 ms | PASS (run-summary) | `booking_sms_p95` |
| 확정 SMS E2E p99 | ≤60 s | 337–355 ms | PASS (run-summary) | `booking_sms_p99` |

**정합성·완료 불변 조건 (latency SLO와 별도)**

| 항목 | 기대값 | 관측 | 상태 | Evidence |
|---|---:|---:|---|---|
| API 계약 응답 | 성공 수 = 전체 수 | Run 1 `1671/1671`, Run 2 `1665/1665`, Run 3 `1671/1671` | 입력된 카운터 기준 일치 | `runs[0..2].counters.contract_success/contract_total` |
| Dropped iteration | 0 | 실행별 0 | PASS | `runs[0..2].counters.dropped_iterations` |
| 데이터 정합성 위반 | 0 | 실행별 0 | PASS | `runs[0..2].counters.integrity_violations` |
| Email 누락 | 0 | 실행별 0 | PASS | `runs[0..2].counters.email_missing` |
| SMS 누락 | 0 | 실행별 0 | PASS | `runs[0..2].counters.sms_missing` |

계약 응답 카운터만으로 별도의 HTTP/system error나 재시도 수까지 평가할 수는 없다. 또한 raw 이벤트 표본이 없어 percentile 목표를 만족한 정확한 이벤트 수/전체 수 및 count-based error budget은 산출하지 않는다. 이 유한 테스트의 run-summary PASS를 운영 기간 SLO 준수로 일반화하지 않는다. [E09.json: 제공된 `counters`/`statistics` 필드; evaluator output: `limitations`]

## Findings

1. **낮은 심각도 — 명시한 부하에서 각 실행별 percentile 목표 충족**  
   좌석 조회 최대 p95/p99는 각각 62.972/82.750 ms, 좌석 선점은 70.698/89.301 ms, 결제 확인은 68.067/81.122 ms다. 확정 Email은 316/364 ms, SMS는 314/355 ms다. 각 값은 해당 metric의 목표보다 낮고 evaluator의 각 run 체크도 `PASS`다. **수준: Observed.** 실행별 percentile 요약이며 pooled/event-level 품질 분포는 미확인이다. [E09.json: `runs[0..2].statistics`; evaluator output: `slo_checks`]
2. **낮은 심각도 — 입력된 완료·정합성 카운터에 누락 없음**  
   세 실행 모두 계약 응답 성공/전체 수가 같고 dropped iteration, 정합성 위반, Email/SMS 누락이 0이다. evaluator reconciliation 7개가 모두 기대값과 일치한다. **수준: Observed.** 카운터 정의 및 관측 방식의 상세는 제공되지 않아 입력된 카운터 범위를 넘는 오류율은 확인하지 못한다. [E09.json: `runs[0..2].counters`, `reconciliations`; evaluator output: `reconciliations`]
3. **평가 범위 한계 — 알림 측정 종료점은 실제 전달이 아님**  
   Email/SMS E2E 측정은 Fake Gateway 반환 뒤 Delivery `ACCEPTED` 커밋에서 끝난다. 따라서 p95/p99 PASS는 해당 테스트 경계의 완료 시간에 대한 결과이며, 외부 실제 공급자 처리나 수신자 단말 도착 시간의 증거가 아니다. **수준: Observed.** 실제 전달 여부는 이 자료로 검증되지 않았다. [E09.md: 알림 측정 종료점]
4. **평가 범위 한계 — 병목·자원 비용을 판별할 자료 없음**  
   CPU/메모리/GC, DB 대기·락, 연결 풀, 큐 적체/회복, 외부 호출 시간, 생성기 포화 등의 계측이 없다. 따라서 특정 병목이 있다는 관측도, 병목이 없다는 검증도 없다. **수준: Observed (자료 부재); 원인 가설 없음.** [E09.json: 제공 metric 필드; evaluator output: `histograms: []`]

## Trade-off

| 측면 | 확인된 결과 | 미측정 또는 한계 |
|---|---|---|
| 응답 시간 | 각 실행의 모든 제공 p95/p99가 목표 이내 | 최적화 전후 비교가 없어 개선 폭이나 변화 원인은 없음 |
| 처리·완료 | 계약 응답 카운터 일치, dropped iteration 0 | Journey 시작/완료량, 실제 제공 부하 방식, 대기열 유입·회복은 미제공 |
| 오류·정합성 | 기록된 정합성 위반과 채널 누락 0 | 별도 HTTP/system error·retry 정의와 카운터는 미제공 |
| 알림 신뢰성 | Fake Gateway ACCEPTED 커밋까지의 경계에서 누락 0 | 실제 공급자 수락 및 수신자 전달 여부는 평가되지 않음 |
| 자원·운영 비용 | 비교 자료 없음 | CPU·메모리·DB·네트워크·비용·복잡도·장애 복구 영향 미측정 |

따라서 현재 조건에서 관측된 품질 저하는 없지만, 자원 비용이나 다른 조건에서의 여유 용량이 확인된 것은 아니다. [E09.md; E09.json: `runs[0..2]`; evaluator output: `config_differences`, `histograms`]

## Decision

**KEEP_CURRENT — E09에 명시된 정상 예매 8 Journey/s × 40초 조건의 3개 실행에 한정.** 모든 입력된 run-summary latency 목표가 통과했고, 기록된 dropped iteration·정합성 위반·채널 누락이 0이다. 이 범위에서 현재 품질은 제시된 요구를 충족한다. 추가 최적화를 정당화할 미충족 요구, 자원 한계, 비용 또는 사용자 영향은 제시되지 않았으므로, 현재 증거만으로 추가 성능 작업을 계속할 이유는 없다. 개발자가 다른 부하·운영 조건이나 실제 수신자 전달을 요구한다면 별도 요구사항과 측정 경계를 정해 다시 평가해야 한다.

## Next Steps

현재 질문과 범위에 필요한 추가 최적화 실험은 없다. 더 높은 처리량, 장시간 안정성, 실제 Email/SMS 전달이 별도 요구가 되면 먼저 해당 조건의 부하·측정 종료점·성공 기준을 명시해야 한다. 현재 자료에는 그 조건의 요구 기준이 없어 임의의 실험 목표를 만들지 않는다.
