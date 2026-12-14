# Performance Review — E06

### Executive Summary

- **목적:** 피크 예매 조건(3,000 VU, 좌석 1,500석, active permit 100, admission 300/s)에서 프로젝트 지연 목표와 처리 결과를 판정한다. 근거는 제공된 E06 입력 두 파일이며, 실행 식별자는 `peak-x100-y300`이다. [E06.md, 첫 문단; E06.json, `runs[0].id` 및 `config`]
- 여정은 3,000건 시작·완료했고, 계약상 정상 HTTP 응답은 8,745/8,745, HTTP 503은 0건, dropped iteration은 0건이었다. 좌석 1,500석이 모두 판매됐고 무결성 위반은 0건이다. [E06.md, 결과 요약; E06.json, `runs[0].counters` 및 `reconciliations`]
- 명시된 피크 p95 목표 7개 중 입장 대기만 통과했고, 나머지 6개는 초과했다. 따라서 이 실행 조건은 프로젝트 피크 지연 목표를 충족하지 못했다.
- **판정: `REJECT` — 이 테스트 조건을 피크 지연 목표 충족으로 승인할 수 없다.** 이는 해당 실행점에 대한 판정이며 원인이나 다른 환경의 성능을 확정하지 않는다.

### Experiment Validity

- 입력은 단일 실행 `peak-x100-y300`의 설정, 요약 p95, 카운터 및 재조정 결과다. 비교 실행이나 변경 전후 자료는 없다. [E06.json, `runs`]
- 버전/배포 이미지, 호스트 자원, 부하 생성기 위치와 사용률, 실제 요청 도착률, 테스트 시간과 워밍업, 데이터 분포, 외부 의존성, 재시도, 반복 횟수 및 제외 기준은 제공되지 않았다. 따라서 환경 간 비교, 반복 재현성, 원인 귀속은 평가할 수 없다.
- 3,000 VU와 3,000건의 시작·완료는 기록돼 있지만 예정된/offered iteration 수나 요청률은 없다. dropped iteration 0건은 관측된 건수이며, 분모가 없어 drop 비율은 계산할 수 없다.
- 지연값은 각 단계의 실행 요약 p95다. 원시 이벤트 표본과 구체적인 측정 경계가 없어 각 p95 목표의 이벤트별 만족 비율이나 종단 간 p95를 계산할 수 없다. 단계별 p95를 합산해 종단 간 지연으로 해석하지 않는다.

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| 계약상 정상 HTTP 응답 오류율 | 제공되지 않음 | 0/8,745 실패, 관측 오류율 0%; HTTP 503 0건 | NO TARGET | E06.json `runs[0].counters.contract_success`, `contract_total`, `http_503`; E06.md 결과 요약 |
| Journey 완료 | 제공되지 않음 | 3,000/3,000 완료 | NO TARGET | E06.json `runs[0].counters.journeys_started`, `journeys_completed` |
| Dropped iteration | 제공되지 않음 | 0건; 분모 미제공으로 비율은 계산 불가 | NO TARGET | E06.json `runs[0].counters.dropped_iterations`; E06.md 결과 요약 |
| Queue Join p95 | ≤ 0.5초 | 0.565초 | MISS | E06.json `runs[0].statistics.queue_join_p95`, `slos[0]` |
| Queue Status p95 | ≤ 0.2초 | 2.511초 | MISS | E06.json `runs[0].statistics.queue_status_p95`, `slos[1]` |
| 입장 대기 p95 | ≤ 120초 | 90.276초 | PASS | E06.json `runs[0].statistics.admission_wait_p95`, `slos[2]` |
| 좌석 조회 p95 | ≤ 0.5초 | 1.403초 | MISS | E06.json `runs[0].statistics.seat_read_p95`, `slos[3]` |
| 좌석 선점 p95 | ≤ 0.5초 | 2.917초 | MISS | E06.json `runs[0].statistics.reserve_p95`, `slos[4]` |
| 결제 확인 p95 | ≤ 1초 | 3.146초 | MISS | E06.json `runs[0].statistics.payment_p95`, `slos[5]` |
| 확정 Email p95 | ≤ 10초 | 95.294초 | MISS | E06.json `runs[0].statistics.booking_email_p95`, `slos[6]` |

오류율 0%는 입력에 기록된 계약 응답 모집단(8,745건)에 한정한다. 여정별 실패 수와 타임아웃·재시도 등 전체 오류 분류는 별도 제공되지 않았다. p95 판정은 실행 요약값을 목표와 비교한 것이며, 원시 표본이 없어 이벤트 수준 SLI 비율은 산출하지 않았다.

**무결성 불변 조건**은 지연/가용성 목표와 분리해 판정한다. 무결성 위반 0건, 판매 좌석 1,500/1,500이며 입력의 무결성 검사는 통과했다. JSON 재조정에서도 여정 3,000/3,000, 계약 응답 8,745/8,745, HTTP 503 0/0, dropped iteration 0/0, 무결성 위반 0/0, 좌석 용량 1,500/1,500으로 일치한다. 제공된 검사 범위에서는 **PASS**다. [E06.md, 결과 요약; E06.json, `runs[0].counters`, `reconciliations`]

### Findings

1. **Severity: 높음 — 피크 지연 목표 다수 미달.**
   - **관측:** 7개 p95 목표 중 6개가 초과됐다. Queue Join 0.565초/0.5초, Queue Status 2.511초/0.2초, 좌석 조회 1.403초/0.5초, 선점 2.917초/0.5초, 결제 확인 3.146초/1초, 확정 Email 95.294초/10초다. 입장 대기는 90.276초/120초로 통과했다. [E06.json, `runs[0].statistics` 및 `slos`; E06.md, p95 표]
   - **영향:** 프로젝트가 정한 피크 지연 목표를 이 실행이 충족하지 못한다. 특히 Queue Status 및 확정 Email의 요약 p95가 각 목표보다 높다.
   - **검증 수준:** Observed. 입력값과 목표를 직접 비교한 결과이며 원인 검증은 아니다.
   - **남은 불확실성:** 단계별 측정 경계, 원시 표본, 시간대별 부하 및 자원 지표가 없어 지연이 발생한 내부 메커니즘과 종단 간 사용자 지연은 확정할 수 없다.

2. **Severity: 긍정적 운영 관측 — 기록된 HTTP 실패와 iteration drop 없음.**
   - **관측:** 계약 성공/전체 응답 8,745/8,745, HTTP 503 0건, dropped iteration 0건, 여정 완료 3,000/3,000이다. [E06.json, `runs[0].counters`]
   - **영향:** 기록된 응답 모집단에서 계약상 실패가 없고 실행 중 drop은 관측되지 않았다. 다만 목표나 planned/offered 작업 분모는 없으므로 오류율 SLO 또는 drop 비율의 준수 판정은 할 수 없다.
   - **검증 수준:** Observed. 집계 카운터와 재조정 결과에 한정된다.
   - **남은 불확실성:** 여정별 성공/실패 분류, 재시도 및 타임아웃, 부하 생성기의 의도된 부하량은 제공되지 않았다.

3. **Severity: 무결성 관측 PASS.**
   - **관측:** 무결성 검사 통과, 위반 0건, 판매 좌석과 좌석 용량 모두 1,500이다. [E06.md, 결과 요약; E06.json, `runs[0].counters.integrity_violations`, `seats_sold`, `reconciliations[5]`]
   - **영향:** 제공된 검사 범위에서 좌석 용량 초과나 기록된 무결성 위반은 없다.
   - **검증 수준:** 입력에서 PASS로 보고됐고 카운터 및 용량 조정 결과가 일치한다. 검사 세부 항목은 제공되지 않았다.
   - **남은 불확실성:** 위반 카테고리와 검사 방법은 입력에 없다.

### Trade-off

- **좋은 결과:** 계약 응답 전부 정상으로 집계됐고 HTTP 503 및 dropped iteration이 없었다. 좌석 용량이 모두 판매됐으며 제공된 무결성 검사도 통과했다. [E06.json, `runs[0].counters`, `reconciliations`]
- **나쁜 결과:** 명시된 단계 p95 목표 7개 중 6개가 미달했다. 지연 목표 기준으로는 이 피크 실행을 수용할 수 없다.
- 비교 설정이 없으므로 성능 향상/악화 폭이나 설정 간 trade-off는 판정할 수 없다. CPU, 메모리/GC, DB·연결 풀, 네트워크, 큐 backlog 및 운영 비용 자료도 제공되지 않아 자원 비용과 포화도는 알 수 없다. `확정 Email`이 gateway 승인, DB 기록 또는 실제 수신 중 어느 경계까지 측정하는지도 명시되지 않아 실제 이메일 전달 시간으로 해석하지 않는다.

### Decision

**REJECT — `peak-x100-y300` 실행점을 프로젝트 피크 지연 목표를 만족하는 조건으로 승인하지 않는다.** 7개 p95 목표 중 6개가 MISS다. 계약 응답 오류, iteration drop, 무결성 결과는 양호하게 기록됐지만 지연 목표 미달을 상쇄하지 않는다. 이 결정은 해당 테스트 조건과 제공된 지표에 한정되며, 원인이나 프로덕션의 장기 SLO 상태를 판정하지 않는다.

### Next Steps

1. **동일 조건 계측 재실행.**
   - **가설:** 현재 단계 p95 집계만으로는 미달 구간에서 지연이 어느 처리 경계에 누적되는지 알 수 없다. 요청별 경계 시각과 자원 대기 시각을 수집하면 원인 후보를 구분할 수 있다.
   - **주 변경 변수:** 설정은 그대로 두고 계측 세부도만 추가한다.
   - **통제:** 3,000 VU, 좌석 1,500, active permit 100, admission 300/s, 동일 데이터·배포·부하 경로·워밍업을 유지하고 실행 조건과 제외 기준을 기록한다. 재실행 횟수와 환경 메타데이터도 남긴다.
   - **측정:** 요청별 단계 원시 지연과 명확한 시작/종료 경계, offered/started/completed/failed/retried/dropped 수, queue 깊이·대기 나이, 연결 획득/보유 시간, DB lock wait, thread pool 대기, CPU/GC·I/O, 그리고 Email enqueue부터 provider 응답 및 최종 기록까지의 경계를 수집한다. 실제 수신을 주장하려면 수신 확인이 별도 필요하다.
   - **성공 조건:** 비교 가능한 실행에서 기존 프로젝트 p95 목표를 각각 충족하고, HTTP 503 0건, dropped iteration 0건, 무결성 위반 0건을 유지한다. 각 결과는 단계별 원시 표본으로 확인한다.
   - **중단 조건:** 어느 기존 p95 목표든 미달하면 이 조건을 목표 충족으로 승인하지 않는다. 시간 정렬된 계측으로 병목 후보가 구분되기 전에는 동시 설정 변경으로 원인을 귀속하지 않는다.
