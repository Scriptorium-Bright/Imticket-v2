# E06 성능 리뷰

### Executive Summary

- **목적과 범위:** `active_permits=100`, `admission_per_s=300`, `vus=3,000`, 좌석 1,500석 조건에서 피크 예매 실행을 평가한다. 이는 `peak-x100-y300` 단일 실행이며 비교 대상 변경 전후는 제공되지 않았다. (E06.json `runs[0].id`, `runs[0].config`)
- **핵심 결과:** 계약상 정상 HTTP 응답은 8,745/8,745이고 HTTP 503 및 dropped iteration은 각각 0건이다. 여정 3,000건이 모두 시작·완료됐고, 무결성 위반은 0건이며 좌석 1,500석이 판매됐다. (E06.md 요약; E06.json `runs[0].counters`)
- **중요 이슈:** 명시된 피크 p95 목표 7개 중 입장 대기만 통과했다. Queue Join, Queue Status, 좌석 조회, 좌석 선점, 결제 확인, 확정 Email은 목표를 초과했다. 따라서 오류와 정합성 관측은 양호하지만, 이 실행은 전체 피크 지연 목표를 충족하지 않는다. (E06.md 표; E06.json `runs[0].statistics`, `slos`)
- **판정:** **REJECT** — 이 실행을 전체 피크 지연 SLO 충족 근거로 승인할 수 없다. 이 판정은 테스트된 조건의 SLO 적합성에 한정하며, 시스템 장애나 원인까지 확정하지 않는다.

### Experiment Validity

- 구성은 3,000 VU, 1,500석, permit 100개, admission 300/s로 명시됐다. 실행 결과 여정은 3,000건 시작·3,000건 완료, 계약 응답은 8,745/8,745, 좌석 판매는 1,500/1,500이다. (E06.md 요약; E06.json `runs[0].config`, `runs[0].counters`)
- 한 번의 실행만 제공되어 반복성이나 실행 간 변동을 평가할 수 없다. 비교 기준 실행도 없으므로 설정 차이에 따른 성능 변화는 판단할 수 없다. (E06.json `runs`에는 `peak-x100-y300` 1개)
- 하드웨어·배포 버전·부하 생성기 위치와 자원·실행 시간·준비 구간·데이터 분포·외부 게이트웨이·풀/워커 설정은 제공되지 않았다. 각 지표의 요청 경계와 표본 수, 원시 지연 샘플도 없다. 따라서 구성값을 실제 달성 부하로 간주하거나 p95 초과 요청의 정확한 비율을 계산하지 않는다.
- `booking_email_p95`의 측정 종료 지점은 정의되지 않았다. 이 값을 확인된 Email 지표로 평가하되, 실제 수신자에게 이메일이 도착한 시간이라고 해석하지 않는다.

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| 계약 응답 오류율 | 제공되지 않음 | 정상 8,745/8,745, 계약 실패 0/8,745 (관측 오류율 0%); HTTP 503 0건 | NO TARGET | E06.json `runs[0].counters.contract_success`, `contract_total`, `http_503`; E06.md 요약 |
| Dropped iteration | 제공되지 않음 | 0건; 여정 3,000건 시작·완료 | NO TARGET | E06.json `runs[0].counters.dropped_iterations`, `journeys_started`, `journeys_completed`; E06.md 요약 |
| Queue Join p95 | ≤ 0.5초 | 0.565초 | MISS | E06.json `runs[0].statistics.queue_join_p95`, `slos[0]`; E06.md 표 |
| Queue Status p95 | ≤ 0.2초 | 2.511초 | MISS | E06.json `runs[0].statistics.queue_status_p95`, `slos[1]`; E06.md 표 |
| 입장 대기 p95 | ≤ 120초 | 90.276초 | PASS | E06.json `runs[0].statistics.admission_wait_p95`, `slos[2]`; E06.md 표 |
| 좌석 조회 p95 | ≤ 0.5초 | 1.403초 | MISS | E06.json `runs[0].statistics.seat_read_p95`, `slos[3]`; E06.md 표 |
| 좌석 선점 p95 | ≤ 0.5초 | 2.917초 | MISS | E06.json `runs[0].statistics.reserve_p95`, `slos[4]`; E06.md 표 |
| 결제 확인 p95 | ≤ 1초 | 3.146초 | MISS | E06.json `runs[0].statistics.payment_p95`, `slos[5]`; E06.md 표 |
| 확정 Email p95 | ≤ 10초 | 95.294초 | MISS | E06.json `runs[0].statistics.booking_email_p95`, `slos[6]`; E06.md 표 |
| 무결성 위반 | 0건 | 0건; 판매 좌석 1,500/1,500 | PASS | E06.json `runs[0].counters.integrity_violations`, `seats_sold`; `reconciliations`의 integrity 및 seat-capacity 항목; E06.md 요약 |

오류와 dropped iteration에는 별도 허용률이나 SLO가 제시되지 않았으므로 표의 상태는 `NO TARGET`이다. 다만 제공된 계수에서 계약 실패, HTTP 503, dropped iteration은 각각 0건으로 관측됐다. p95 행은 이 한 실행의 p95와 프로젝트 기준을 직접 비교한 판정이다. 원시 요청 표본이 없어 목표 시간 이내 응답 비율이나 event-level SLI는 산출할 수 없다. 무결성 판정은 제공된 무결성 검사 및 좌석 용량 대조 결과의 범위에 한정한다.

### Findings

1. **높음 — 여러 피크 지연 목표 초과**  
   **관측:** 7개 p95 지표 중 6개가 목표를 초과했다. Queue Status는 2.511초 대 0.2초, 확정 Email은 95.294초 대 10초이며, Queue Join·좌석 조회·좌석 선점·결제 확인도 각 기준을 넘었다. 입장 대기는 90.276초로 120초 기준 안이다. (E06.md 표; E06.json `runs[0].statistics`, `slos`)  
   **영향:** 해당 실행은 명시된 피크 지연 요구를 충족하지 않는다. 서로 다른 단계의 p95를 합산해 E2E p95로 추정하지 않으며, 최종 여정의 E2E 지연은 제공되지 않았다.  
   **검증 수준:** SLO 초과는 **Observed**. 어떤 자원이나 하위 시스템이 원인인지는 **미확인**이다. CPU, DB 대기, 스레드·커넥션 풀, queue age, 결제/Email 외부 호출 계측이 없어 원인을 특정할 수 없다.

2. **오류·유실 계수는 양호하나 해당 SLO 준수 여부는 미판정**  
   **관측:** 정상 계약 응답 8,745/8,745, HTTP 503 0건, dropped iteration 0건, 여정 3,000/3,000 시작·완료다. (E06.json `runs[0].counters`; E06.md 요약)  
   **영향:** 이 실행에서 제공된 계수상 HTTP 503이나 dropped iteration은 없었다. 다른 오류 유형의 분류와 별도 오류율 목표는 제공되지 않았다.  
   **검증 수준:** 계수는 **Observed**. 이를 운영 기간의 가용성 또는 오류 SLO 통과로 일반화할 근거는 없다.

3. **제공된 무결성 검사 통과**  
   **관측:** 무결성 위반 0건, 좌석 판매 1,500석으로 용량 1,500석과 일치하며, 여정 수와 계약 응답 수 대조도 일치한다. (E06.json `runs[0].counters`, `reconciliations`; E06.md 요약)  
   **영향:** 테스트에 포함된 검사에서는 좌석 용량 초과나 기록된 무결성 위반이 관측되지 않았다. 각 여정이 구매를 완료했는지, 검사 범위 밖의 정합성까지 보장되는지는 이 자료로 알 수 없다.  
   **검증 수준:** 제공된 검사 결과에 대해 **Observed PASS**.

### Trade-off

- **좋은 결과:** 정상 계약 응답 8,745건, HTTP 503 0건, dropped iteration 0건, 여정 전부 완료, 무결성 위반 0건, 판매 좌석이 전체 용량과 일치한다. (E06.json `runs[0].counters`, `reconciliations`)
- **나쁜 결과:** 명시된 p95 지연 목표 7개 중 6개를 초과했다. 특히 Queue Status와 확정 Email 지표의 초과가 크다. (E06.json `runs[0].statistics`, `slos`)
- **비용·회복:** CPU/메모리/GC, DB·풀 포화도, 외부 서비스 비용, 재시도, backlog 해소 및 복구 시간은 제공되지 않아 성능과 자원 비용·복구 특성 간 trade-off는 평가할 수 없다.

### Decision

**REJECT** — `peak-x100-y300` 실행은 선언된 피크 p95 목표 전체를 충족하지 않아, 그 요구사항을 만족하는 실행으로 승인할 수 없다. 오류·유실 계수와 제공된 무결성 검사는 양호하지만 지연 초과를 상쇄하지 않는다. 단일 실행이므로 결과의 재현성과 병목 원인은 아직 확인되지 않았다. 이 판정은 해당 테스트 조건과 제공된 지연 목표에만 적용한다.

### Next Steps

1. **동일 조건 계측 재실행으로 재현성과 지연 경로 확인**
   - **가설:** 현재 여섯 지연 목표 초과가 같은 부하에서 반복되며, 단계별 분산을 시간 정렬된 계측으로 추적할 수 있다.
   - **주요 변경 변수:** 부하와 시스템 구성은 유지하고 저비용 trace/계측을 추가한다.
   - **통제:** VU 3,000, permit 100, admission 300/s, 좌석 1,500, 테스트 데이터, 배포·하드웨어, 게이트웨이, 준비 구간 및 실행 시간을 동일하게 기록하고 고정한다. 계측 오버헤드도 기록한다.
   - **측정:** 각 단계의 원시 요청 수와 지연 샘플, 요청 시작·종료 경계, 여정 E2E 시간, 오류 코드·재시도·dropped 수를 수집한다. Queue Status, 좌석 조회·선점, 결제, Email 단계에 대해 애플리케이션 대기, DB/풀 대기, 외부 호출을 시간 정렬하고 CPU·GC·스레드/커넥션 풀·queue age·부하 생성기 사용률을 함께 기록한다.
   - **성공 조건:** 기존 기준에 따라 일곱 p95가 각각 목표 이내이고, 오류·dropped iteration·무결성 위반이 0건이어야 해당 실행을 통과로 판정한다. 원시 샘플로 각 단계의 eligible/good/total 수도 계산한다.
   - **중단 조건:** 어느 하나라도 기준을 넘으면 피크 SLO 승인 처리를 중단하고, 상관 계측으로 지연 구간을 좁힌 뒤 그 구간의 후보 변수 하나만 바꾸는 후속 실험을 설계한다. 모든 기준이 통과하면 현재 조건에 한해 추가 최적화 근거가 있는지 재평가한다.
