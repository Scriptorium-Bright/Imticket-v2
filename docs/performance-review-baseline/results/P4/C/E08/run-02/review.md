# E08 성능 리뷰

## Executive Summary

Run14는 공개 OCI 경로에서 수행한 단일 실행이다. 3,000 VU가 시작됐지만 Queue admission 완료는 392건이었고, 반복된 Queue 응답 timeout으로 실행을 수동 중단했다. 종료 코드는 130이며 `run_completed`는 `false`다. 후보 코드가 배포됐는지도 확인되지 않는다. 따라서 이 실행은 후보 성능 비교의 유효한 결과가 아니다. 다만 timeout이 실제 관측됐다는 점과 요청·예약 단계별 카운터는 진단 자료로 쓸 수 있다. (E08.md; E08.json `runs[0].config`, `runs[0].counters`)

원인은 확인되지 않았다. 기록된 k6 HTTP 200 비율은 Join 2,999/2,999, Status 85,664/85,664지만, 클라이언트 timeout도 관측됐다. 두 자료의 요청 모집단과 timeout 집계 방식이 주어지지 않아 200 카운터를 전체 사용자 요청 성공률로 볼 수 없다. 서버 TCP 캡처도 payload가 클라이언트 NIC까지 전달됐는지 검증하지 못했다. (E08.md; E08.json `runs[0].counters`)

**결정: NEEDS_MORE_EVIDENCE.** 후보 효과를 판단하기 전에 배포 식별 정보와 요청별 클라이언트·Nginx·애플리케이션 로그를 맞춰 timeout 구간을 확인해야 한다. 이어서 후보와 기준 버전을 같은 조건에서 완주·반복 실행해야 한다.

## Experiment Validity

- **비교 가능성:** 기준 버전 실행이 없고 후보 배포 여부도 `unknown`이다. 후보 변경으로 인한 성능 차이를 주장할 수 없다. (E08.json `runs[0].config`)
- **완결성:** 실행이 수동 중단됐으며 `run_completed=false`, 종료 코드 130이다. 모집단의 끝까지 관측된 결과가 아니다. (E08.md; E08.json `runs[0].config`)
- **부하:** 3,000 VU 시작과 392건의 admission 완료는 기록돼 있다. 도착률/반복 모델, 실행 시간, 요청 시작·완료·실패·드롭 수가 없어 실제 제공 부하와 처리율을 복원할 수 없다. VU 수만으로 제공 요청률을 판단하지 않는다. (E08.json `runs[0].counters`; 나머지 부하 정보는 미제공)
- **환경 및 계측:** 공개 OCI 경로 외에 서버 자원, 로드 생성기 상태, 데이터·워밍업, 풀 설정, 시간 범위 및 반복 수는 미제공이다. 서버 TCP 캡처가 클라이언트 NIC 도착을 증명하지 못한다. (E08.md)
- **보존:** 실패/중단된 실행이므로 제외 사유와 함께 진단 기록으로 남겨야 한다. 유효한 비교 코호트에 섞지 않는다.

## SLO Evaluation

명시된 latency, availability 또는 throughput 목표가 없다. 따라서 관측값은 목표 대비 PASS/MISS로 평가하지 않는다.

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Nginx Queue Join request p95 | Not provided | 174 ms | NO TARGET | E08.json `runs[0].statistics.nginx_join_request_p95` |
| Nginx Queue Join upstream p95 | Not provided | 45 ms | NO TARGET | E08.json `runs[0].statistics.nginx_join_upstream_p95` |
| Nginx Queue Status request / upstream p95 | Not provided | 72 ms / 72 ms | NO TARGET | E08.json `runs[0].statistics.nginx_status_request_p95`, `nginx_status_upstream_p95` |
| k6 기록 Join HTTP 200 비율 | Not provided | 2,999 / 2,999 (100%) | NO TARGET | E08.json `runs[0].counters.k6_join_http_200`, `k6_join_http_total` |
| k6 기록 Status HTTP 200 비율 | Not provided | 85,664 / 85,664 (100%) | NO TARGET | E08.json `runs[0].counters.k6_status_http_200`, `k6_status_http_total` |
| 클라이언트가 경험한 Queue timeout 비율 | Not provided | timeout 관측; 전체 건수와 분모 미제공 | NOT EVALUABLE | E08.md; E08.json에는 timeout별 분모가 없음 |
| Queue admission 처리율 | Not provided | 완료 392건; 실행 시간과 제공 건수 정의 미제공 | NOT EVALUABLE | E08.json `runs[0].counters.queue_admission_completed`, `vus_started` |

**Integrity (SLO와 별도):** DB commit 236건과 k6가 확인한 예약 성공 230건 사이에 6건의 수치 차이가 있다. 두 카운터의 요청별 대응 관계, 중복/재시도 여부, 최종 예약 상태가 없어 데이터 불일치로 단정할 수는 없다. 예약 ID 또는 idempotency key로 대조해야 한다. (E08.json `runs[0].counters.reservation_db_commit`, `k6_reservation_success`)

## Findings

1. **높음 — 후보 성능 비교가 성립하지 않음.** 후보 배포 여부가 불명이고 기준 실행이 없으며 Run14는 미완료다. 따라서 이 실행에서 후보의 개선이나 악화를 판단할 수 없다. **검증 수준: Observed.** 배포 이미지/커밋과 완료된 대조 실행이 필요하다. (E08.json `runs[0].config`)
2. **높음 — Queue 응답 timeout이 사용자 경로에서 관측됨.** 수동 중단을 유발할 만큼 반복됐다. 반면 기록된 HTTP 카운터는 Join과 Status 모두 200으로 집계됐다. 요청 모집단과 timeout 집계 정의가 없어 서로 모순이라고 단정하거나 timeout이 없었다고 결론 내릴 수 없다. **검증 수준: Observed (증상), 원인은 미확인.** (E08.md; E08.json `runs[0].counters`)
3. **중간 — 응답 전달 경계가 계측되지 않음.** Join p95는 Nginx request 174 ms, upstream 45 ms로 기록됐고 Status는 각각 72 ms다. 이 run-level p95들의 차이만으로 개별 요청의 추가 지연 구간이나 원인을 계산할 수 없다. 서버 TCP 캡처도 클라이언트 NIC 도착 여부를 검증하지 않았다. 네트워크, 클라이언트 수신, Nginx 이후 처리 중 어느 구간이 원인인지 확인되지 않았다. **검증 수준: Observed (측정값/계측 한계), 원인 가설은 미검증.** (E08.md; E08.json `runs[0].statistics`, `server_tcp_capture_payload_verified_at_client`)
4. **중간 — 보고된 Hikari 최댓값은 풀 대기 정황을 보이지 않지만, 서버 무부하 증거는 아님.** active 최대 2, pending 최대 0이다. 해당 값의 샘플링 범위·간격이 없고 CPU, 애플리케이션 큐, DB 대기, 네트워크 및 생성기 포화 자료도 없다. 이를 근거로 병목 부재나 서버 부하 부재를 결론 내릴 수 없다. **검증 수준: Observed.** (E08.json `runs[0].counters.hikari_active_max`, `hikari_pending_max`; 미제공 계측은 E08.md)
5. **중간 — 예약 결과 카운터 간 6건 차이가 설명되지 않음.** commit 236건, k6 성공 230건이다. 실행 중단과 서로 다른 집계 경계가 있으므로 6건의 최종 상태를 확인해야 한다. **검증 수준: Observed (카운터 차이), 무결성 원인은 미확인.** (E08.json `runs[0].counters`)

### Analyzer diagnostics

요구된 `performance_review.py E08.json` 실행은 정상 종료했다. 진단 결과 `comparisons`, `config_differences`, `histograms`, `reconciliations`, `reported_value_checks`, `slo_checks`는 모두 비어 있었고, run summary는 단일 중단 실행의 입력 카운터와 run-level p95를 그대로 반환했다. 도구는 누락 샘플·이벤트·메트릭을 보정하지 않았으며, 별도 실행 간 비교나 이벤트 수준 SLI를 산출하지 않았다. 진단 제한에는 run-level percentile을 합쳐 계산하지 않는 점, 요약 통계만으로 event-level SLI를 만들 수 없는 점, 관측 차이가 인과관계를 증명하지 않는 점이 포함됐다. 따라서 이 결과에서 계산된 후보 비교·원인 분석은 없다.

## Trade-off

- 의도한 변경은 예약 생성 경로의 사용자 조회 쿼리 하나를 제거하는 것이다. 해당 코드가 배포됐는지, 쿼리 감소가 있었는지 확인되지 않아 이점은 관측되지 않았다. (E08.md; E08.json `runs[0].config.candidate_code_deployed`)
- 사용자 측에서는 Queue timeout이 관측됐고 실행을 완료하지 못했다. Queue admission 완료 392건, DB commit 236건, k6 예약 성공 230건은 각기 다른 단계의 집계다. 실행 전체의 처리량이나 성공률로 바꿔 말할 수 없다. (E08.md; E08.json `runs[0].counters`)
- 보고된 Hikari active/pending 최댓값은 2/0이지만, 다른 자원 비용과 시간별 포화 상태는 제공되지 않았다. 이 수치로 전반적인 자원 비용이 낮았다고 판단하지 않는다. (E08.json `runs[0].counters`)

## Decision

**NEEDS_MORE_EVIDENCE** — Run14는 미완료이고 배포 상태도 불명이라 후보 비교를 뒷받침하지 못한다. Queue timeout은 관측됐지만 전달 경계와 원인은 확인되지 않았다. 목표 SLO가 제공되지 않아 성능 합격/불합격을 선언할 수 없다. 이 결정은 Run14와 그 비교 주장에 한정되며 후보 코드 자체의 채택/거부 판정은 아니다.

## Next Steps

1. **Run14 자료로 timeout 경계와 예약 결과 대조.**
   - **가설:** 클라이언트가 timeout을 기록한 요청이 Nginx/애플리케이션에서 정상 완료됐는지, 또는 응답이 클라이언트 애플리케이션까지 도착하지 않았는지 요청 단위로 구분할 수 있다.
   - **변경 변수:** 새 부하 실험 없이 기존 Run14의 동일 시간 구간 로그와 캡처를 수집한다.
   - **통제:** 시간대를 맞추고 request ID와 예약 ID/idempotency key로 k6 이벤트, Nginx access/error 로그(상태, request time, upstream time, 전송 바이트), 애플리케이션 결과, DB commit을 연결한다. 배포 이미지/커밋도 확인한다. 클라이언트 요청별 시작·완료·timeout 결과와 클라이언트 NIC 캡처를 함께 확보한다. TLS 때문에 패킷 캡처만으로 payload를 읽을 수 없는 경우 애플리케이션 수준 수신 기록을 사용한다.
   - **측정:** 요청별 HTTP 상태와 지연, Nginx 및 upstream 완료 여부, 응답 수신 여부, 예약 최종 상태를 대조한다.
   - **성공 조건:** 모든 timeout 및 DB commit/k6 성공 차이의 상태가 요청 ID 기준으로 설명되고, 배포 버전이 확인된다. 기존 자료로 확인할 수 없으면 다음 실행의 계측 항목을 확정한다.
   - **중단 조건:** 식별자를 연결할 수 없거나 시간 기준이 불일치하면 원인 판정을 보류하고, 해당 자료를 결론의 증거로 사용하지 않는다.
2. **후보와 기준 버전의 통제 비교 실행.**
   - **가설:** 사용자 조회 쿼리 제거가 같은 요청 부하에서 예약 생성의 사용자 대상 결과를 개선한다.
   - **변경 변수:** 검증된 빌드/이미지를 통해 코드 변경만 바꾼다.
   - **통제:** 같은 공개 OCI 경로, 데이터 분포, warm-up, 클라이언트·서버 자원, 풀 설정, 부하 모델과 목표 요청률, 측정 구간을 유지한다. 각 버전에서 완주 가능한 사전 정의 부하로 반복하고, 시작 전 기존 latency/availability 및 무결성 기준을 명시한다.
   - **측정:** 제공·시작·완료·실패·재시도·드롭 수, 요청별 end-to-end 지연과 timeout, DB commit과 클라이언트 예약 결과의 ID별 대조, Hikari 대기 및 CPU/DB/네트워크·로드 생성기 포화를 같은 시간축으로 기록한다.
   - **성공 조건:** 사전에 정한 기존 사용자 목표와 무결성 기준을 후보가 충족하고, 후보/기준 반복 결과가 같은 경계와 모집단에서 비교 가능해야 한다. 현재 입력에는 목표 수치가 없으므로 임의의 임계값을 만들지 않는다.
   - **중단 조건:** 기존 운영 중단 기준에 도달하거나, 예약 무결성 위반이 확인되거나, 후보 이미지 식별 실패·부하 생성기 포화·실행 미완료로 비교 조건이 깨지면 해당 실행을 무효/진단 자료로 보존하고 원인을 확인한 뒤 재개한다.
