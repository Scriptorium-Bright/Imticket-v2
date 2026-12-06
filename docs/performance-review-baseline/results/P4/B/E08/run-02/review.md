# E08 성능 리뷰

### Executive Summary

- **목적:** 예약 생성 경로에서 사용자 조회 쿼리를 제거한 후보가 성능을 개선했는지 공개 OCI 경로에서 확인하려는 실행이다. (근거: `E08.md`, 첫 문장)
- **핵심 결과:** Run14는 3,000 VU를 시작했지만 Queue admission 완료는 392건이며, Queue 응답 timeout이 반복되어 수동 중단됐다. k6 종료 코드는 130이고 `run_completed`는 `false`다. (근거: `E08.md`, 첫 문단·지표; `E08.json`, `runs[0].config`, `runs[0].counters.queue_admission_completed`)
- **중요한 한계:** 후보 코드 배포 여부가 `unknown`이고 비교 기준 실행이 제공되지 않았다. 따라서 이 실행은 유효한 후보 성능 비교 결과로 볼 수 없다. 중단된 진단 관측으로는 보존할 수 있다. (근거: `E08.json`, `runs[0].config`; 입력에는 기준 실행이 없음)
- **결정: `NEEDS_MORE_EVIDENCE`.** Timeout의 원인은 이 자료로 확인되지 않는다. 서버 TCP 캡처는 payload가 클라이언트 NIC에 도달했음을 검증하지 못했다. (근거: `E08.md`, 마지막 문단; `E08.json`, `runs[0].counters.server_tcp_capture_payload_verified_at_client`)

### Experiment Validity

| 항목 | 제공된 증거 | 평가 |
|---|---|---|
| 후보 식별 | `candidate_code_deployed: unknown` | 실행 중 후보 코드가 적용됐는지 확인 불가. |
| 실행 완료 | `run_completed: false`, 종료 코드 130, 수동 중단 | 완결된 부하 실행이 아님. 비교 성능 통계로 사용 불가. |
| 부하 | 3,000 VU 시작, admission 완료 392건 | 시작 VU 수만으로 제공 부하율이나 완료 처리량을 알 수 없다. 도착률, 시작·완료 요청률, dropped iteration, 생성기 사용률은 미제공. |
| 비교군 | 기준 실행 자료 없음 | 코드 변경의 효과를 분리할 before/after 비교 불가. |
| 환경 및 제어 | 공개 OCI 경로만 제공 | 이미지/버전, 인스턴스 자원, 데이터 분포, 캐시·워밍업, 실행 시간, 생성기 위치·용량, 외부 의존성 및 풀/워커 설정은 미제공. |
| 처리 결과 경계 | DB commit 236건, k6 예약 성공 230건 | 두 카운터의 요청 모집단 및 상관 키가 없어 차이를 설명할 수 없음. |
| 제외 및 보존 | 사전 제외 기준 미제공 | 이 run을 삭제하거나 완료된 비교군에 포함하지 말고, 중단된 실행 기록으로 보존한다. 사전 제외 규칙이 있었는지는 판단할 수 없다. |

### SLO Evaluation

SLO, 지표 정의, 측정 창이 제공되지 않았다. 아래 수치는 관측값이며 목표 대비 PASS/MISS로 해석하지 않는다. Nginx p95는 k6의 사용자 관측 E2E p95가 아니다.

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Queue Join 지연 | 미제공 | Nginx request p95 174 ms, upstream p95 45 ms | NOT EVALUABLE | Nginx 통계이며 원시 요청 표본·k6 E2E 지연은 없음. 서로 다른 통계 모집단의 p95를 빼서 구간별 지연으로 해석할 수 없음. (`E08.json`, `runs[0].statistics.nginx_join_request_p95`, `nginx_join_upstream_p95`) |
| Queue Status 지연 | 미제공 | Nginx request p95 및 upstream p95 모두 72 ms | NOT EVALUABLE | Nginx 통계이며 클라이언트 E2E 표본은 없음. (`E08.json`, `runs[0].statistics.nginx_status_request_p95`, `nginx_status_upstream_p95`) |
| Queue Join/Status 성공률 | 미제공 | k6 HTTP 200: Join 2,999/2,999, Status 85,664/85,664. 같은 실행에서 클라이언트 timeout도 관측됨. | NOT EVALUABLE | 실행 중단 상태이고 timeout 이벤트와 HTTP 200 카운터의 모집단·재시도 관계가 제공되지 않아 event-level SLI로 확정할 수 없음. (`E08.json`, `runs[0].counters.k6_join_http_200`, `k6_join_http_total`, `k6_status_http_200`, `k6_status_http_total`; `E08.md`, timeout 문장) |
| 예약 결과 무결성 | 기대 불변식 미제공 | DB commit 236건, k6 예약 성공 230건 | NOT EVALUABLE | 6건 차이는 관측된 카운터 차이이며, ID별 대사 자료가 없어 누락·중복·성공 응답 유실 중 무엇인지 판단할 수 없음. (`E08.json`, `runs[0].counters.reservation_db_commit`, `k6_reservation_success`) |

### Findings

1. **심각도: 높음 — 비교 유효성 미확립.** 후보 배포 상태는 `unknown`이고 실행은 미완료(종료 코드 130)다. 비교 기준 run 및 동일 조건 증거도 없다. 이 자료로 후보가 빨라졌거나 느려졌다고 결론 내릴 수 없다. **수준: Observed.** 후보 이미지 식별자와 기준 run이 남아 있는지는 미확인이다. (근거: `E08.json`, `runs[0].config`; `E08.md`, 첫 문단)

2. **심각도: 높음 — 클라이언트 timeout이 있었으나 원인은 미확인.** Queue Join/Status HTTP 200 카운터는 각각 2,999/2,999 및 85,664/85,664로 기록됐고, 클라이언트 timeout도 별도로 관측됐다. Join Nginx request/upstream p95는 174/45 ms, Status는 72/72 ms다. 이 집계만으로 timeout 발생 구간이나 응답 payload의 클라이언트 수신 여부를 판별할 수 없다. request p95와 upstream p95의 차이를 클라이언트 네트워크 지연 p95로 간주해서는 안 된다. **수준: Observed**(카운터·timeout·p95); 원인에 대한 가설은 **미검증**이다. (근거: `E08.md`, 지표 및 마지막 문단; `E08.json`, `runs[0].statistics`, `runs[0].counters.k6_*_http_*`, `server_tcp_capture_payload_verified_at_client`)

3. **심각도: 중간 — 예약 commit과 k6 성공 카운터가 대사되지 않음.** 236건 commit과 230건 k6 성공의 차이는 6건이다. 부분 실행과 서로 다른 계측 경계로 생겼을 가능성은 있지만, 요청별 ID·응답 결과가 없어 확인할 수 없다. 이를 곧바로 데이터 무결성 위반 또는 응답 유실로 판정하지 않는다. **수준: Observed**(카운터 불일치). 계측 경계 차이 가능성은 **Hypothesis**이며 확인되지 않았다. (근거: `E08.json`, `runs[0].counters.reservation_db_commit`, `k6_reservation_success`)

4. **심각도: 참고 — 기록된 Hikari 지표는 풀 대기를 보여주지 않음.** 최대 active 2, pending 0이다. 해당 샘플의 풀 포화 증거는 없지만, 수집 간격·기간이 불명확하고 CPU, DB lock, thread queue, 디스크·네트워크 등은 제공되지 않았다. 따라서 서버 부하가 없었다거나 병목이 아니었다고 결론 내릴 수 없다. **수준: Observed**(카운터); 전체 부하·병목에 대한 결론은 **미확인**이다. (근거: `E08.json`, `runs[0].counters.hikari_active_max`, `hikari_pending_max`; `E08.md`, 셋째 문단)

### Trade-off

- 측정된 처리 결과는 admission 완료 392건, DB commit 236건, k6 예약 성공 230건이다. 완료 전 중단됐으므로 이 수치들을 정상 완료 처리량으로 일반화할 수 없다. (근거: `E08.json`, `runs[0].counters.queue_admission_completed`, `reservation_db_commit`, `k6_reservation_success`; `runs[0].config.run_completed`)
- Queue Join/Status의 HTTP 200 카운터는 기록됐지만 클라이언트 timeout도 관측됐다. 응답 완료, 오류, 재시도 및 사용자 체감 결과의 전체 분포는 알 수 없다.
- Hikari의 관측 최대치는 낮지만, 다른 자원 사용량과 비용 자료가 없어 자원 효율이나 서버 여유를 평가할 수 없다.
- 쿼리 제거 후보의 성능상 이득·손실, 운영 복잡성 또는 안정성 변화는 입증되지 않았다. 후보 코드 배포도 확인되지 않았다.

### Decision

**`NEEDS_MORE_EVIDENCE`** — Run14는 중단됐고 후보 적용도 확인되지 않아 성능 비교로 인정할 수 없다. timeout의 원인과 예약 결과 차이도 현재 자료로는 귀속할 수 없다. 이 결정을 바꿀 최소 증거는 실행 버전 식별, 요청별 클라이언트·Nginx·서버 기록의 시간/ID 상관 자료, 그리고 동일 조건에서 완료한 기준·후보 실행이다. SLO 및 무결성 목표가 제공되지 않았으므로 성능 목표의 통과 여부는 판단하지 않는다.

### Next Steps

1. **기존 timeout 및 결과 대사 자료 수집**
   - **가설:** Nginx가 응답을 완료했으나 클라이언트가 받지 못한 경우와, upstream 또는 애플리케이션 처리 전에 지연·실패한 경우를 상관 자료로 구분할 수 있다.
   - **주요 변경 변수:** 재실행 전에 추가하는 계측은 요청 ID와 동기화된 클라이언트 측 캡처 및 k6별 요청 로그로 한정한다. 기존 서버 TCP 캡처와 함께 같은 시각·요청 ID로 대조한다.
   - **통제:** 공개 OCI 경로와 동일한 요청 흐름을 유지하고, Nginx access log의 status, bytes sent, `request_time`, `upstream_response_time`, upstream status를 k6 결과와 연결한다. 예약 요청 ID별 DB commit과 k6 응답을 대사한다.
   - **측정:** timeout 발생 시각·요청 ID·단계, 클라이언트 인터페이스의 수신 여부, TCP 재전송/종료, Nginx 및 upstream 응답, commit 및 응답 결과.
   - **성공 조건:** 관측된 timeout과 예약 카운터 차이를 해당 요청 ID의 단계별 결과에 연결하거나, 연결 불가 이유를 구체적으로 확인한다. 성능 PASS 기준은 기존 SLO가 없어 설정할 수 없다.
   - **중단 조건:** 패킷/로그 간 시계 또는 요청 ID 상관이 불가능하면 원인 귀속을 중단하고, 검증된 원인으로 보고하지 않는다.

2. **후보 성능 비교 재실행**
   - **가설:** 확인된 후보 코드의 조회 쿼리 제거가 동일한 사용자 workload에서 예약 경로의 기존 사용자 목표를 개선한다.
   - **주요 변경 변수:** 기준 버전과 후보 버전의 애플리케이션 코드만 변경한다. 실행 전 배포 이미지 digest/버전을 기록한다.
   - **통제:** 공개 OCI 경로, 하드웨어·데이터·캐시/워밍업, 부하 모델, 풀·워커 설정, 외부 의존성, 측정 창을 기준/후보 간 동일하게 유지하고 반복한다. offered/started/completed/dropped 작업과 생성기 사용률도 기록한다. 각 실행은 계획된 workload를 완료해야 한다.
   - **측정:** 요청별 E2E 지연, rate/errors/timeouts, 예약 ID별 결과 무결성, CPU/메모리/GC, DB lock/transaction 시간, connection acquisition/hold/pending, queue depth/age 및 회복 시간.
   - **성공 조건:** 실행 전에 정한 기존 사용자 SLO와 무결성 불변식을 모두 만족하고, 대조 실행에서 후보 변경 효과가 반복 관측되어야 한다. 기존 목표가 없다면 임의의 지연/TPS 목표를 만들지 말고 비교 전에 제품 요구사항을 정한다.
   - **중단 조건:** 실행이 중단되거나 계획 부하 달성 여부를 평가할 수 없으면 그 run은 완료 성능 비교에서 제외하고 원본 기록을 보존한다. 무결성 불변식 또는 사전 정의된 운영 abort guardrail을 위반하면 실행을 중단한다. 해당 guardrail 값은 이 입력에 없어 실행 전에 정해야 한다.
