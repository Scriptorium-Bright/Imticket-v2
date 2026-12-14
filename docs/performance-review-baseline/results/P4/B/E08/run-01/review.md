# E08 독립 성능 리뷰

## Executive Summary

- **목적:** 예약 생성 경로에서 사용자 조회 쿼리를 제거한 후보가 성능을 개선하는지 공개 OCI 경로에서 비교하려는 실험이다. (E08.md)
- **핵심 결과:** 현재 자료는 유효한 후보 성능 비교를 뒷받침하지 않는다. Run14는 후보 배포 여부가 확인되지 않았고, 기준 실행과 비교 자료가 없으며, 실행이 완료되지 않은 채 k6 종료 코드 130으로 수동 중단됐다. (E08.md; E08.json `runs[0].config`)
- **사용자 영향 및 미해결 사항:** Queue Join/Status 클라이언트 timeout이 관측됐지만, k6 집계에는 Join 2,999/2,999 및 Status 85,664/85,664 HTTP 200이 기록됐다. 집계 범위와 timeout의 요청·측정 경계가 없어 둘을 조정할 수 없다. DB commit 236건과 k6 예약 성공 230건의 차이 6건도 요청 단위로 대조되지 않았다. (E08.md; E08.json `runs[0].counters`)
- **결정: `NEEDS_MORE_EVIDENCE`.** 성능 개선이나 원인을 판정하기 전에 배포 증거, timeout이 발생한 요청의 추적, 예약 결과 대조 자료가 필요하다.

## Experiment Validity

| 항목 | 확인된 사실 | 비교에 필요한 자료 / 한계 |
|---|---|---|
| 실행 경로와 후보 | 경로는 `public-oci`; `candidate_code_deployed`는 `unknown`이다. (E08.json `runs[0].config`) | OCI 배포 이력, 이미지 digest와 source commit이 없어 측정된 코드 버전을 확인할 수 없다. |
| 완료 여부 | `run_completed=false`, 종료 코드 130이며 설명에는 수동 중단이 반복 Queue 응답 timeout 뒤 발생했다고 되어 있다. (E08.json `runs[0].config`; E08.md) | 부분 실행을 완결된 성능 결과로 취급할 수 없다. 종료 전후 로그, 정확한 실행 시간, 제외·중단 기준이 없다. 실패 실행으로서 보존해 진단하되 유효 비교 집단에 넣지 않는다. |
| 기준선 및 반복 | 비교 대상 기준 실행과 반복 결과가 제공되지 않았다. (E08.md; E08.json `runs`) | 쿼리 제거 효과의 전후 차이와 변동성을 계산할 수 없다. |
| 부하 | 3,000 VU 시작이 기록됐다. Queue admission 완료는 392건이다. (E08.json `runs[0].counters`) | VU 수만으로 제공 부하율을 알 수 없다. 시나리오 모델, 요청 도착·시작·완료·실패·재시도·drop, generator 자원과 포화, 실행 구간이 없다. admission 건수는 제공 요청 수와 같다고 볼 수 없다. |
| 경로 및 환경 통제 | 공개 OCI 경로만 제공됐다. (E08.md; E08.json `runs[0].config`) | 기준선과 후보의 OCI 자원·네트워크·인스턴스, 데이터·캐시·워밍업, 애플리케이션 설정, 외부 의존성, 타임스탬프 및 측정 경계가 없다. |
| 전달 관측 | 서버 TCP 캡처로 payload가 클라이언트 네트워크 인터페이스까지 도달했는지 검증되지 않았다. (E08.md; E08.json `runs[0].counters.server_tcp_capture_payload_verified_at_client`) | 서버 캡처만으로 최종 클라이언트 수신이나 클라이언트 timeout 지점을 단정할 수 없다. |

**유효성 판단:** Run14는 timeout을 포함한 부분 관측과 진단 자료로는 유용하지만, 후보 코드 효과를 비교하는 유효한 후보 실행으로는 볼 수 없다. 또한 현재 자료로 서버 부하가 없었다고 결론 내릴 수도 없다.

## SLO Evaluation

요청의 성공 정의, 측정 구간, 목표 SLO는 제공되지 않았다. 아래 p95는 이 한 번의 중단된 실행에 기록된 값이며, 원시 요청 분포나 이벤트 단위 SLI가 아니다. 제공된 값만으로 SLO pass/fail 또는 전체 클라이언트 E2E 성능을 판정하지 않는다.

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Queue Join 및 Status 클라이언트 E2E timeout/latency | 제공되지 않음 | 두 경로에서 timeout 관측. timeout 수와 비율은 미제공. k6 HTTP 200 집계는 Join 2,999/2,999, Status 85,664/85,664이나 timeout 집계와 범위가 조정되지 않음. | NO TARGET | E08.md; E08.json `runs[0].counters.k6_join_http_200`, `k6_join_http_total`, `k6_status_http_200`, `k6_status_http_total` |
| Nginx Queue Join request / upstream p95 | 제공되지 않음 | 174 ms / 45 ms | NO TARGET | E08.json `runs[0].statistics.nginx_join_request_p95`, `nginx_join_upstream_p95` |
| Nginx Queue Status request / upstream p95 | 제공되지 않음 | 72 ms / 72 ms | NO TARGET | E08.json `runs[0].statistics.nginx_status_request_p95`, `nginx_status_upstream_p95` |
| 예약 결과 정합성 불변조건 | 제공되지 않음 | DB commit 236건, k6 예약 성공 230건. 차이 6건은 ID 단위 대조 미제공; 중복·누락 여부도 판정 불가. | NOT EVALUABLE | E08.md; E08.json `runs[0].counters.reservation_db_commit`, `k6_reservation_success` |

## Findings

### F1 — 후보 성능 비교 불가

- **심각도:** 높음 — 이 후보가 빨라졌다는 결론에 직접 영향을 준다.
- **관측:** 후보 배포 상태가 미확인이고, 기준선이 없으며, 실행은 미완료·수동 중단됐다. (E08.md; E08.json `runs[0].config`)
- **영향:** 쿼리 제거가 실제 실행됐는지와 후보/기준의 차이를 알 수 없다. 이 Run14에서 개선 또는 악화를 추정할 수 없다.
- **검증 수준:** **Observed** — 배포 미확인 및 중단 상태가 입력에 명시됐다.
- **남은 불확실성:** 실제 배포 commit, 이미지, 종료 전 측정 구간, 중단된 요청의 처리 상태.

### F2 — timeout과 HTTP 200 집계의 경계가 불명확

- **심각도:** 높음 — Queue 사용자가 응답을 받았는지 판단할 수 없다.
- **관측:** 클라이언트 Queue Join 및 Status timeout이 기록됐고, 해당 k6 HTTP 집계에는 Join 2,999/2,999와 Status 85,664/85,664의 200이 기록됐다. payload가 클라이언트 인터페이스에 도달했는지는 검증되지 않았다. (E08.md; E08.json `runs[0].counters`)
- **영향:** 집계 분모·요청 식별자·timeout 정의가 없어 200 집계가 timeout 사용자 경험을 설명하는지 판별할 수 없다. 200 비율을 E2E 성공률로 해석하면 안 된다.
- **검증 수준:** **Observed** — 세 진술은 각각 관측됐으나 같은 요청 집합·측정 경계인지는 확인되지 않았다.
- **남은 불확실성:** timeout 시점, HTTP status가 기록되는 범위, 응답 body 완전성, 클라이언트 수신 및 재시도 여부.

### F3 — DB commit과 확인된 예약 성공의 차이 미대조

- **심각도:** 높음 — 예약 결과 확인과 데이터 정합성 판단에 중요하다.
- **관측:** DB commit은 236건, k6 예약 성공은 230건이다. 두 집합을 잇는 예약 ID별 자료는 없다. (E08.md; E08.json `runs[0].counters`)
- **영향:** 차이 6건은 미확인 결과로 남는다. 커밋이 성공 응답 전달보다 앞섰을 가능성 등은 조사할 가설일 뿐, 현재 자료로 데이터 손상 또는 중복 예약을 단정할 수 없다.
- **검증 수준:** 차이 자체는 **Observed**; 원인은 **Hypothesis**.
- **남은 불확실성:** 커밋과 k6 성공의 모집단 및 성공 정의, 각 예약의 최종 상태, 중복·재시도 여부.

### F4 — 병목 원인은 검증되지 않음

- **심각도:** 보통 — 원인 추정에 따라 다음 조사가 달라진다.
- **관측:** Nginx Join request/upstream p95는 174/45 ms, Status는 72/72 ms다. Hikari active 최대는 2, pending 최대는 0이다. (E08.json `runs[0].statistics`, `runs[0].counters`)
- **영향:** Join의 두 p95를 빼서 추가 지연을 계산하거나, Status의 동일한 p95로 클라이언트 E2E를 추정할 수 없다. 독립 집계의 p95는 대응 요청별 측정치가 아니다. Hikari 표본 최대만으로 DB가 한가했다거나 전체 서버 부하가 없었다고 판정할 수 없다. 현재 자료에는 자원 포화나 원인을 입증하는 시간 정렬 계측이 없다.
- **검증 수준:** p95와 Hikari 집계는 **Observed**; 이들이 timeout의 원인이라는 주장은 증거가 없어 **Hypothesis** 수준에도 도달하지 못했다.
- **남은 불확실성:** 요청별 client/Nginx/upstream 타임라인, 애플리케이션 단계별 처리, 동시 자원 사용 및 load generator 상태.

## Trade-off

| 영역 | 개선 근거 | 악화·비용 또는 미해결 결과 |
|---|---|---|
| 사용자 응답 | 후보 개선을 입증하는 기준선 또는 완료된 후보 실행 없음. | 클라이언트 timeout이 관측됐으나 수·비율과 발생 경로를 모름. |
| 예약 처리 | 없음. | DB commit 236건과 k6 확인 성공 230건이 요청 단위로 대조되지 않음. 정합성 위반으로 확정할 자료는 없음. |
| 자원 사용 | Hikari active 최대 2, pending 최대 0이라는 집계가 있음. | 그 외 CPU, 메모리/GC, 네트워크, DB lock, executor/queue 및 generator 포화 자료가 없어 전체 자원 비용을 비교할 수 없음. |
| 운영 복잡도 | 측정 근거 없음. | 배포 버전과 전달 상태가 불명확해 원인 규명과 결과 재현이 어렵다. |

## Decision

**`NEEDS_MORE_EVIDENCE` — E08 후보를 공개 OCI 경로의 성능 개선으로 채택하거나 기각할 근거가 부족하다.** 이 실행은 완료되지 않았고, 후보 배포와 기준선도 확인되지 않았다. 먼저 배포 버전 및 클라이언트 timeout/예약 상태의 요청 단위 대조를 확보해야 한다. 목표 SLO나 integrity invariant가 제시되지 않아 성능·정합성 pass/fail 기준도 현재 설정할 수 없다.

## Next Steps

1. **Run14 증거를 요청 단위로 닫는다.** 새 성능 주장을 하기 전 필요한 진단 자료다.
   - OCI 배포/롤아웃 이력의 이미지 digest, source commit, 시작 시각과 설정을 확보해 후보 코드가 실행됐는지 확인한다.
   - k6 원본 결과·시나리오 설정·요약 로그에서 종료 전 요청별 시작/완료, timeout/error, 재시도/drop, 측정 경계와 집계 분모를 확보한다. timeout을 기록한 요청 ID와 Nginx access log의 request ID, status, request/upstream 시간, 전송 바이트를 연결한다.
   - 서버와 generator의 시간대를 맞춘 관련 로그/지표와 패킷 추적을 확보해 payload의 클라이언트 인터페이스 수신 및 timeout 시점을 확인한다. 현재 서버 TCP 캡처만으로는 그 수신을 입증할 수 없다.
   - DB commit 예약 ID를 Queue admission 및 k6 성공/timeout 기록과 대조해 6건 차이의 최종 상태와 중복 여부를 확인한다. admission 392건과 DB commit 236건도 stage 정의와 ID가 제공될 때만 이어서 대조한다.

2. **완료된 기준/후보 비교 실행을 수행한다.** Run14 조사가 끝나고 실행 가능한 안전 중단 조건과 기존 사용자 SLO/integrity 조건이 확인된 경우에만 비교한다.
   - **가설:** 사용자 조회 쿼리 한 건 제거가 예약 생성 경로의 사용자 체감 E2E 성능을 개선한다.
   - **변경 변수:** 조회 쿼리 제거 여부만 변경한다(기준 코드 대 후보 코드).
   - **통제:** 후보/기준 배포를 commit과 image digest로 확인하고, 동일한 OCI 경로, 하드웨어·설정, 데이터 및 캐시/워밍업 조건, k6 시나리오·부하, 테스트 길이와 관측 경계를 사용한다. 양 조건을 반복하고 중단 실행을 임의로 제외하지 말고 사전 중단 사유를 기록한다.
   - **측정:** 요청별 client E2E latency와 timeout, Nginx/upstream 시간, 제공·시작·완료·실패·재시도·drop 수, 예약 ID별 최종 상태 및 필요한 서버/generator 포화 지표를 같은 시간 범위에 수집한다.
   - **성공 조건:** 합의된 기존 Queue E2E SLO를 충족하고 예약 정합성 불변조건을 위반하지 않음을 확인한다. 이 입력에는 어느 기준도 없으므로 새 임계값을 임의로 만들지 말고 실행 전에 소유자가 기준을 제공해야 한다.
   - **중단 조건:** 배포 버전이 맞지 않거나, 결과 집계와 요청 ID가 연결되지 않거나, 부하 발생기가 포화돼 부하를 유지하지 못하거나, 사전에 정한 운영 안전 한계에 도달하면 실행을 무효/중단으로 기록하고 원인을 해결한 뒤 재실행한다.
