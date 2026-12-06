### Executive Summary

- **실험 목적과 범위:** 피크 예매 부하에서 `active_permits=100`, `admission_per_s=300`, `VUs=3,000`, 좌석 1,500개 조건을 평가한다. [E06.json: `runs[0].config`]
- **주요 결과:** 시작한 journey 3,000건이 모두 완료됐고, 계약상 정상 HTTP 응답은 8,745/8,745, HTTP 503과 dropped iteration은 각각 0건이다. 무결성 위반은 0건이며 좌석 1,500개가 모두 판매됐다. [E06.json: `runs[0].counters`, `reconciliations`]
- **중요 이슈:** 제공된 7개 p95 목표 중 입장 대기만 통과했다. Queue Join, Queue Status, 좌석 조회, 좌석 선점, 결제 확인, 확정 Email은 목표를 넘었다. 이 결과로는 이 실행 조건을 피크 지연 목표 충족 상태로 판정할 수 없다.
- **판정:** **REJECT** — 이 테스트 조건이 명시된 전체 피크 지연 목표를 만족한다는 판정을 거부한다. 판정 범위는 제공된 단일 실행과 지표에 한정한다.

### Experiment Validity

- 비교 대상은 단일 실행 `peak-x100-y300`이다. 변경 전후 비교, 반복 실행, 실행 시간, 워밍업, 데이터 분포, 서버 버전·자원, 부하 생성기 위치·자원 사용량은 제공되지 않았다. [E06.json: `runs`]
- VU 설정은 3,000이며 실제 시작·완료 journey도 각각 3,000건이다. dropped iteration은 0건으로 기록됐다. 별도의 offered arrival rate나 실행 시간은 없어 VU 수만으로 목표 요청률이 지속적으로 제공됐는지는 판단할 수 없다. [E06.json: `runs[0].config`, `runs[0].counters`]
- 지연값은 각 단계의 실행 단위 p95 요약이다. 원시 요청 표본이나 분포가 없어 각 지표의 정확한 목표 이하 이벤트 비율은 계산할 수 없다. 단계별 p95를 더해 E2E p95로 간주하지 않는다. [E06.json: `runs[0].statistics`]
- Email 측정 시작·종료 지점은 명시되지 않았다. 이 수치만으로 수신자에게 이메일이 전달됐는지 판단하지 않는다.

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| 계약상 정상 HTTP 응답 비율 | 제공되지 않음 | 8,745/8,745 정상 (관측 실패 0/8,745, 0%) | NO TARGET | `E06.md`; `runs[0].counters.contract_success`, `contract_total` |
| HTTP 503 | 제공되지 않음 | 0건 | NO TARGET | `E06.md`; `runs[0].counters.http_503` |
| Dropped iteration | 제공되지 않음 | 0건; journey 시작 3,000건, 완료 3,000건 | NO TARGET | `E06.md`; `runs[0].counters` |
| Queue Join p95 | ≤ 0.5초 | 0.565초 | MISS | `slos[]`; `runs[0].statistics.queue_join_p95` |
| Queue Status p95 | ≤ 0.2초 | 2.511초 | MISS | `slos[]`; `runs[0].statistics.queue_status_p95` |
| 입장 대기 p95 | ≤ 120초 | 90.276초 | PASS | `slos[]`; `runs[0].statistics.admission_wait_p95` |
| 좌석 조회 p95 | ≤ 0.5초 | 1.403초 | MISS | `slos[]`; `runs[0].statistics.seat_read_p95` |
| 좌석 선점 p95 | ≤ 0.5초 | 2.917초 | MISS | `slos[]`; `runs[0].statistics.reserve_p95` |
| 결제 확인 p95 | ≤ 1초 | 3.146초 | MISS | `slos[]`; `runs[0].statistics.payment_p95` |
| 확정 Email p95 | ≤ 10초 | 95.294초 | MISS | `slos[]`; `runs[0].statistics.booking_email_p95` |
| 무결성 위반 | 0건 불변 조건 | 0건; 좌석 용량 1,500, 판매 1,500 | PASS (측정된 검사 범위) | `runs[0].counters.integrity_violations`, `seats_sold`; `reconciliations` |

오류 비율 0%는 제공된 계약 응답 집계만을 분모로 한 관측치이며, 별도 오류율 목표는 없다. 기타 상태 코드, timeout, retry 등은 입력에 없어 전체 실패 유형을 포괄하는 오류율인지는 확인할 수 없다. dropped iteration도 0건으로 관측됐지만 offered iteration 분모와 별도 기준이 없어 비율이나 SLO 통과로 표현하지 않는다.

지연 판정은 보고된 run-level p95 값과 명시된 목표를 비교한 것이다. 원시 표본이 없어 p95를 만족한 실제 요청 비율이나 production 기간 SLO 준수율을 주장하지 않는다.

### Findings

1. **높음 — 다수의 피크 지연 목표 미달.** Queue Join 0.565초 대 0.5초, Queue Status 2.511초 대 0.2초, 좌석 조회 1.403초 대 0.5초, 좌석 선점 2.917초 대 0.5초, 결제 확인 3.146초 대 1초, 확정 Email 95.294초 대 10초다. 여섯 지표가 제공된 p95 목표를 넘는다. 피크 조건에서 전체 지연 요구를 충족한다고 볼 수 없다. **검증 수준: Observed.** 원시 표본·반복 실행은 없다. [E06.json: `slos[]`, `runs[0].statistics`]
2. **양호 — 제공된 실행 집계에서 HTTP 503, dropped iteration, 미완료 journey가 관측되지 않음.** 계약상 정상 응답은 8,745/8,745이고 journey는 3,000/3,000 완료됐다. 다만 별도 timeout·retry·기타 실패 집계가 없어 이를 모든 오류 유형의 부재로 일반화하지 않는다. **검증 수준: Observed.** [E06.json: `runs[0].counters`]
3. **양호 — 제공된 무결성 검사 통과.** 무결성 위반 0건이고 1,500석 용량에 1,500석이 판매됐다. 이는 입력에 기록된 검사 범위에서만 확인된다. **검증 수준: Observed.** [E06.json: `runs[0].counters`, `reconciliations`]
4. **원인 미확정 — 느린 단계를 설명할 텔레메트리가 없음.** 단계 p95만으로 DB, 네트워크, 큐, worker, 외부 서비스 또는 부하 생성기를 원인으로 지목할 수 없다. CPU·메모리/GC·풀 대기·큐 깊이와 시간 정렬된 요청 추적이 제공되지 않았다. **검증 수준: Hypothesis 단계에 도달한 원인도 없음.** [E06.json: `runs[0].statistics`; 입력에 해당 자원 및 추적 지표 없음]

### Trade-off

- **확인된 강점:** 모든 시작 journey 완료, 계약상 정상 응답 전부 성공, 503 및 dropped iteration 0건, 측정된 무결성 위반 0건, 좌석 전량 판매. [E06.json: `runs[0].counters`, `reconciliations`]
- **확인된 약점:** 7개 지연 목표 중 6개 미달이며, 특히 Queue Status와 확정 Email p95가 각각 2.511초, 95.294초로 목표 0.2초, 10초를 크게 초과한다. [E06.json: `slos[]`, `runs[0].statistics`]
- **자원 비용 및 복구 동작:** 제공되지 않아 성능과 비용·운영 복잡도·장애 복구 간 상충관계는 평가할 수 없다.

### Decision

**REJECT** — `X=100`, `Y=300/s`, 3,000 VU 피크 실행은 정상 응답·드롭·기록된 무결성 검사에서는 문제가 관측되지 않았지만, 7개 지연 p95 목표 중 6개를 놓쳤다. 따라서 이 조건을 전체 피크 성능 기준 충족으로 승인하지 않는다. 단일 합성 실행에 대한 판정이며, 원인이나 다른 환경에서의 성능을 확정하지 않는다.

### Next Steps

1. **원인 판별을 위한 계측 실행.** 가설은 현재 증거만으로 특정할 수 없다. 성능 설정은 그대로 두고, 같은 3,000 VU·X=100·Y=300/s 조건에서 환경, 데이터, 워밍업, 부하 생성기 상태를 기록해 재실행한다. 주 변경은 시간 정렬된 관측 추가로 한정한다. 요청별 원시 지연 표본과 E2E 경계, 큐 진입·상태 확인·입장·좌석 조회·선점·결제·Email의 세부 구간, timeout/retry/status, 큐 대기, worker·DB 풀 대기, DB lock/transaction, CPU·GC·I/O·네트워크, 외부 Email 경계를 수집한다. **성공 조건:** 기존 p95 목표와 대조할 원시 표본을 확보하고, 느린 구간과 동시 자원/대기 신호의 시간 관계를 확인해 다음 단일 변수 개입을 정할 수 있다. **중단 조건:** 원인이 직접 추적 또는 반복 가능한 상관으로 좁혀지기 전에는 성능 설정을 임의 변경하지 않는다. 원인이 검증되면 해당 요인 하나만 바꾸는 후속 실험을 설계하고, 성공 판정은 기존 프로젝트 목표와 무결성 조건에 연결한다.
