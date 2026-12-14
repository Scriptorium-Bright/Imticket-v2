# E01 독립 성능 리뷰

### Executive Summary

- **실험 목적:** 3,000 VU로 보고된 두 실행에서 관측된 p95 차이를 비교하고, B의 개선을 특정 설정 변경에 귀속할 수 있는지 평가한다. (E01.md; E01.json `runs`)
- **관측 결과:** 보고된 여섯 run-level p95가 모두 B에서 낮다. `performance_review.py`의 비교 결과는 join −98.50%, status −86.98%, queue wait −51.82%, seat read −45.58%, seat reserve −53.92%, payment −56.86%다. 이는 두 실행의 기술통계 비교이지, pooled 요청 분포나 원인 분석은 아니다.
- **판정:** **NEEDS_MORE_EVIDENCE.** B가 이 표의 비교 수치에서 더 낮은 p95를 보였다는 관측은 가능하지만, admission 한도와 앱·MySQL CPU 제한이 동시에 바뀌어 어느 설정이 차이를 일으켰는지 결론 낼 수 없다. SLO와 오류·무결성 자료도 없어 운영 채택 여부를 판정할 수 없다.

### Experiment Validity

- **공통으로 보고된 조건:** 동일 코드와 1,500석(E01.md), 3,000 VU(E01.md), `active_permits=200`, `load_path=ssh-tunnel-12`(E01.json `runs[*].config`).
- **동시에 바뀐 설정:** `admission_per_s` 25→300, `app_cpu_vcpu_limit` 2→null, `mysql_cpu_vcpu_limit` 1.25→null(E01.json `runs[*].config`; 스크립트 `config_differences`). 세 설정이 함께 달라 단일 변경의 효과를 분리하지 못한다. JSON의 null은 명시된 CPU 제한이 없다는 뜻으로만 해석할 수 있으며, 실제 호스트 자원이 무제한이었다고 볼 근거는 없다.
- **비교를 제한하는 누락 정보:** 반복 횟수와 실행 순서, 실행 시간·워밍업·캐시 및 데이터 초기화, 실제 제공·시작·완료·실패·재시도·드롭 건수, 부하 생성기와 SSH 터널 사용률, 실제 CPU 포화/스로틀링, DB 대기·잠금·커넥션 풀, p95의 모집단과 측정 경계가 제공되지 않았다. 같은 코드·좌석 수·부하 경로의 보고만으로 해당 조건들이 동일하게 통제됐거나 실제 달성 부하가 같았다고 확인할 수 없다.
- 한 실행당 하나의 요약 p95만 있어 반복 간 변동성을 평가할 수 없다. 내부 단계 p95를 더해 E2E p95로 해석하지 않는다.

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Join p95 | Not provided | A 21.533s → B 0.323s; 스크립트 Δ −21,210ms (−98.50%) | NO TARGET | E01.json `runs[*].statistics.join_p95`; 스크립트 `comparisons.metrics` |
| Status p95 | Not provided | A 8.661s → B 1.128s; Δ −7,533ms (−86.98%) | NO TARGET | E01.json `runs[*].statistics.status_p95`; 스크립트 `comparisons.metrics` |
| Queue wait p95 | Not provided | A 153.974s → B 74.183s; Δ −79,791ms (−51.82%) | NO TARGET | E01.json `runs[*].statistics.queue_wait_p95`; 스크립트 `comparisons.metrics` |
| Seat read p95 | Not provided | A 6.011s → B 3.271s; Δ −2,740ms (−45.58%) | NO TARGET | E01.json `runs[*].statistics.seat_read_p95`; 스크립트 `comparisons.metrics` |
| Seat reserve p95 | Not provided | A 9.634s → B 4.439s; Δ −5,195ms (−53.92%) | NO TARGET | E01.json `runs[*].statistics.seat_reserve_p95`; 스크립트 `comparisons.metrics` |
| Payment p95 | Not provided | A 10.677s → B 4.606s; Δ −6,071ms (−56.86%) | NO TARGET | E01.json `runs[*].statistics.payment_p95`; 스크립트 `comparisons.metrics` |

표의 수치는 각 실행에서 보고된 p95 요약이며, 요청별 원자료는 없다. 따라서 이벤트 단위 good/total SLI나 SLO 준수율을 계산할 수 없다. 스크립트의 `slo_checks`와 `histograms`는 비어 있다. 오류·가용성 목표도 제공되지 않았다. **무결성 불변 조건**(예: 중복 판매·초과 판매 여부)은 별도 항목이며 자료가 없어 평가할 수 없다.

### Findings

1. **중요도: 높음(원인 귀속의 신뢰성). — 관측됨.** 여섯 개 p95가 모두 B에서 낮고, 스크립트는 설정 차이 세 개를 확인했다. 두 설정 변경과 CPU 제한 해제가 한꺼번에 적용됐으므로 특정 변경이 개선 원인이라는 주장은 이 비교로 검증되지 않는다. (E01.json `comparisons.metrics`, `config_differences`)
2. **중요도: 높음(사용자 체감 및 SLO 판단). — 관측됨.** B의 queue wait p95도 74.183초로 보고됐다. 목표와 측정 경계가 없으므로 이를 SLO 통과·실패 또는 사용자에게 허용 가능한 수준으로 판정할 수 없다. 다른 단계 p95를 합산해 종단 간 지연으로 간주할 수도 없다. (E01.json `runs[*].statistics.queue_wait_p95`)
3. **중요도: 중간(원인 가설). — 가설.** 앱·DB CPU 제한을 제거하면 CPU 스로틀링이 있었던 환경에서 지연이 줄 수 있고, admission 상향은 진입 속도와 큐 대기 패턴을 바꿀 수 있다. 그러나 CPU 사용률·스로틀링, admission/대기열 시계열, DB 대기, 요청 경로 계측이 없어 어떤 메커니즘도 검증되지 않았다. 상관된 설정 차이를 원인으로 확정하지 않는다.
4. **중요도: 중간(처리량·비용·정확성). — 자료 부족.** 두 실행의 시작/완료 처리량, 실패·재시도·드롭, 자원 비용 및 무결성 결과가 없다. 지연 감소가 더 많은 작업의 성공적 완료와 동반됐는지, 자원 사용량을 얼마나 늘렸는지 판단할 수 없다.

**분석 스크립트 진단:** 지정된 `performance_review.py E01.json` 실행은 여섯 p95 차이를 기술통계로 출력하고 인과 추론을 하지 않는다고 명시했다. `limitations`에는 run-level p95는 실행 간 pooled 값이 아니며, 요약 통계만으로 이벤트 단위 SLI를 계산할 수 없고, 관측 차이와 설정 변경은 인과를 증명하지 않으며, 누락 샘플·이벤트·메트릭을 보정하지 않는다고 기록돼 있다. 두 실행 모두 `counters`가 비어 있고 `reconciliations`, `reported_value_checks`도 비어 있다.

### Trade-off

- **개선된 것으로 관측:** B에서 여섯 p95가 모두 낮다. 이는 주어진 두 실행의 보고값에 한정된다.
- **비용·위험이 될 수 있으나 미측정:** B에는 앱과 MySQL의 명시적 CPU 제한이 없다. 자원 사용량, 비용, 다른 작업에 미치는 영향은 측정되지 않았다. admission 25→300/s 변경이 처리량·실패·대기열 회복에 미친 영향도 카운터와 시계열이 없어 분리할 수 없다.
- **미확인:** p95 외의 처리량, 오류율, 데이터 정확성, 자원 포화와 회복 동작은 어느 실행이 나았는지 알 수 없다. 따라서 관측된 p95 개선을 전체 시스템의 무조건적인 개선으로 확대하지 않는다.

### Decision

**NEEDS_MORE_EVIDENCE** — 두 실행의 보고된 p95는 B에서 낮지만, 세 설정이 동시에 바뀌었고 반복·실제 달성 부하·오류·무결성·자원 정보가 없어 개선을 특정 설정에 귀속하거나 설정 채택을 결정할 수 없다. 이 판정은 원인 귀속과 해당 시험 조건의 채택에 한정된다. 요구된 latency/error SLO와 무결성 기준이 제공되지 않아 합격 여부도 판단할 수 없다.

### Next Steps

설정별 효과를 확인하려면 각 실험에서 **하나의 변수만** 바꾸고, 반복된 짝지은 실행으로 비교한다. 성공 기준을 운영 채택 기준으로 사용하려면 먼저 실제 사용자 요구에서 latency·오류 SLO와 무결성 불변 조건을 정해야 한다. 그 전까지는 다음 실험이 원인 귀속을 지지할 수는 있어도 운영상 합격을 증명하지는 않는다.

1. **Admission 한도 실험**
   - **가설 / 변경 변수:** admission 25/s와 300/s 차이가 join 및 queue wait에 영향을 준다. admission만 변경한다.
   - **통제:** 코드/이미지, 200 active permits, 앱 2 vCPU 제한, MySQL 1.25 vCPU 제한, 1,500석과 초기 데이터 상태, 3,000 VU 시나리오, 부하 생성기·SSH 경로, 실행 시간과 워밍업을 동일하게 유지한다. 실행 순서를 섞고 조건별 반복을 사전에 정한다.
   - **측정:** 제공·시작·완료·실패·재시도·드롭 건수와 달성 부하, 요청별 E2E 및 각 단계 지연, 오류/타임아웃, admission 결과와 큐 깊이·나이, 생성기·SSH 사용률, 앱 및 DB 포화 지표를 시간 정렬해 기록한다.
   - **성공 및 중단:** 비교 가능한 부하에서 반복 실행마다 사전 지정한 목표 지표가 일관된 방향으로 변하면 admission의 효과를 지지한다. 부하 생성기 포화나 달성 부하 차이가 생기면 비교를 무효로 보고 재설계한다. 오류 또는 무결성 위반이 관측되면 해당 조건을 중단한다. SLO 기준 없이는 채택 합격을 선언하지 않는다.

2. **앱 CPU 제한 실험**
   - **가설 / 변경 변수:** 앱 CPU 제한 제거가 앱 측 지연에 영향을 준다. 앱 제한만 2 vCPU와 제한 없음으로 바꾼다.
   - **통제:** admission 25/s, MySQL 제한 1.25 vCPU, 나머지는 admission 실험과 같은 조건으로 맞춘다.
   - **측정:** 위 실험의 RED 및 E2E/단계 지연에 더해 앱 CPU 사용량·스로틀링·메모리/GC와 스레드/커넥션 대기를 기록한다.
   - **성공 및 중단:** 반복 가능한 지표 변화를 확인하고, 오류·무결성 회귀나 부하 비비교성이 생기면 중단한다. CPU 사용 증가와 비용도 결과에 포함한다. SLO 없는 상태에서 설정 채택을 확정하지 않는다.

3. **MySQL CPU 제한 실험**
   - **가설 / 변경 변수:** MySQL CPU 제한 제거가 DB 관련 지연에 영향을 준다. MySQL 제한만 1.25 vCPU와 제한 없음으로 바꾼다.
   - **통제:** admission 25/s, 앱 제한 2 vCPU, 데이터·부하·실행 절차는 동일하게 유지한다.
   - **측정:** 위 지표에 DB CPU/스로틀링, 커넥션 획득 대기, 쿼리·트랜잭션 시간, 잠금 대기, I/O와 복제/저장 상태(해당 시)를 추가한다.
   - **성공 및 중단:** 반복 가능한 지표 변화를 확인한다. 오류·무결성 회귀 또는 달성 부하 불일치가 생기면 중단하고, DB 자원 비용 및 회복 동작을 함께 평가한다. 실제 SLO와 무결성 기준이 충족되는지 확인하기 전에는 운영 채택을 판정하지 않는다.
