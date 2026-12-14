# Case E08 성능 리뷰

## Executive Summary

- **실험 목적:** 예약 생성 경로에서 사용자 조회 쿼리를 제거한 후보를 공개 OCI 경로에서 시험하고, 성능 비교에 쓸 수 있는지 판단한다. 입력은 E08 설명과 단일 JSON 실행 기록뿐이다.
- **핵심 결과:** Run14는 3,000 VU를 시작했지만 Queue admission 완료는 392건이며, 반복된 Queue 응답 timeout으로 수동 중단됐고 k6 종료 코드는 130이다. 후보 코드 배포 여부도 확인되지 않았다. 따라서 이 실행은 후보의 성능 비교 결과로 유효하지 않다. 부분적인 운영 진단 자료로는 사용할 수 있다.
- **중대한 불확실성:** k6가 Queue Join 및 Status 요청에서 기록한 HTTP 200 수는 전체 요청 수와 같지만 클라이언트 timeout도 관측됐다. timeout의 요청 범위와 집계 경계가 입력에 없어 두 결과를 조정할 수 없다. DB commit 236건과 k6 예약 성공 230건의 차이도 식별자 단위로 대조되지 않았다.
- **결정:** **NEEDS_MORE_EVIDENCE.** 이 실행만으로 후보를 채택하거나 거부할 수 없다. 원인을 서버 무부하, 특정 자원 포화 또는 코드 변경으로 귀속할 수도 없다.

## Experiment Validity

- E08 JSON의 Run14 설정은 load path가 public-oci, candidate_code_deployed가 unknown, run_completed가 false, exit_code가 130이다. E08 설명은 timeout 반복 후 수동 중단됐다고 기록한다. 완료된 후보 실행으로 볼 수 없다.
- 비교군 실행, 후보 및 기준 코드의 배포 식별자, 하드웨어와 네트워크 조건, 부하 모델과 실제 요청 시작률, 데이터 분포, 준비 시간, 실행 구간, 반복 횟수, k6 generator 용량이나 dropped iteration 정보가 제공되지 않았다. VU 3,000은 시작된 VU 수이지 제공 부하율이나 완료 처리량을 뜻하지 않는다.
- 따라서 이 실행은 후보 적용 전후 비교에 들어갈 수 없다. 후보 코드가 실제 배포됐는지부터 확인이 필요하다. 서버 부하가 없었다고 결론 내릴 근거도 없다.
- 필수 스크립트인 performance_review.py는 JSON을 처리했고 run summary를 출력했다. 진단 출력은 comparisons=[], config_differences=[], histograms=[], reconciliations=[], reported_value_checks=[], slo_checks=[]였다. 실행의 네 가지 limitations는 다음과 같다: 실행별 percentile은 여러 실행에 걸쳐 합산되지 않음, 요약값만으로 event-level SLI 비율을 계산할 수 없음, 관측된 차이나 설정 변경만으로 인과관계를 입증할 수 없음, 누락된 샘플·이벤트·지표를 보정하지 않음. 스크립트는 이 입력에서 비교나 SLO 판정을 만들지 않았다.

## SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Queue Join 사용자 관점 지연 | 제공되지 않음 | Nginx request p95 174 ms, upstream p95 45 ms. 클라이언트 Queue Join timeout도 관측됐으나 원시 클라이언트 지연과 timeout 집계 경계는 없음. | NOT EVALUABLE | E08.json runs[0].statistics.nginx_join_request_p95, nginx_join_upstream_p95; E08.md timeout 설명 |
| Queue Status 사용자 관점 지연 | 제공되지 않음 | Nginx request 및 upstream p95 모두 72 ms. 클라이언트 Queue Status timeout도 관측됐으며 원시 클라이언트 지연은 없음. | NOT EVALUABLE | E08.json runs[0].statistics.nginx_status_request_p95, nginx_status_upstream_p95; E08.md timeout 설명 |
| Queue admission 완료 | 제공되지 않음 | 3,000 VU 시작, admission 완료 392건. 실행은 중단됨. | NO TARGET | E08.json runs[0].counters.vus_started, queue_admission_completed |
| HTTP 가용성 또는 오류율 | 제공되지 않음 | Join은 HTTP 200 2,999/2,999, Status는 85,664/85,664. 동시에 클라이언트 timeout이 기록됐으나 두 기록의 이벤트 집합 관계는 불명확함. | NOT EVALUABLE | E08.json runs[0].counters.k6_join_http_200, k6_join_http_total, k6_status_http_200, k6_status_http_total; E08.md timeout 설명 |
| 예약 성공 및 데이터 무결성 | 성능 목표와 무결성 불변식 모두 제공되지 않음 | DB commit 236건, k6 예약 성공 230건. 6건 차이에 대한 예약 ID별 대조 자료가 없음. | NOT EVALUABLE | E08.json runs[0].counters.reservation_db_commit, k6_reservation_success |

Percentile은 Nginx 실행 요약값이며 원시 이벤트 분포가 아니다. Join request p95와 upstream p95의 차이를 요청별 추가 지연으로 해석하거나, 두 값을 빼서 정확한 구간 지연을 계산할 수 없다. Status의 두 percentile이 같다는 사실도 전체 클라이언트 요청이 정상 완료됐음을 뜻하지 않는다. 성능 목표, 이벤트 모집단, client-side raw sample이 없어 event-level SLI나 SLO 통과 여부는 산출할 수 없다.

## Findings

### 1. 비교 실험의 유효성이 확인되지 않음 — 심각도: 높음

- **관측:** 실행 미완료, 종료 코드 130, 후보 코드 배포 상태 unknown, timeout으로 중단됐다. 근거는 E08.json의 runs[0].config와 E08.md의 Run14 설명이다.
- **영향:** 후보와 기준의 통제된 결과가 없으므로 쿼리 제거의 성능 효과를 추정할 수 없다. 시작 VU 3,000만으로 제공 부하나 성공 처리량을 비교할 수도 없다.
- **검증 수준:** Observed.
- **남은 불확실성:** 실제 배포 이미지/commit과 기준 실행 정보, 부하 모델, 실행 시간 및 generator 상태가 없다.

### 2. 클라이언트 timeout의 구간과 원인이 규명되지 않음 — 심각도: 높음

- **관측:** E08.md는 Queue Join 및 Status 클라이언트 timeout을 기록한다. 같은 입력에서 k6 HTTP 200 집계는 Join 2,999/2,999, Status 85,664/85,664이고 Nginx 요약 p95는 각각 Join request/upstream 174/45 ms, Status request/upstream 72/72 ms다. 서버 TCP 캡처 payload가 클라이언트 NIC까지 도달했는지는 검증되지 않았다(E08.json의 server_tcp_capture_payload_verified_at_client=false).
- **영향:** HTTP 200 집계가 존재해도 timeout은 별도로 해결되지 않았다. 현재 자료로는 timeout이 Queue 대기/전체 반복에서 발생했는지, 해당 HTTP 요청의 응답 대기에서 발생했는지, 혹은 기록 경계가 달랐는지 구분할 수 없다. 서버 캡처만으로 클라이언트 수신 여부를 입증할 수 없다.
- **검증 수준:** timeout 및 HTTP 집계는 Observed. 발생 구간과 원인은 미확인이다.
- **남은 불확실성:** 요청/반복별 k6 이벤트, timeout 분류, 상관 ID가 있는 Nginx 및 애플리케이션 로그, 클라이언트 측 수신 기록이 필요하다.

### 3. Hikari 집계만으로 서버 부하나 병목을 판정할 수 없음 — 심각도: 중간

- **관측:** Hikari active 최대 2, pending 최대 0이다(E08.json의 runs[0].counters.hikari_active_max, hikari_pending_max). 동시에 admission 완료는 392/3,000 VU이며 timeout과 중단이 있었다.
- **영향:** 이 두 Hikari 최대값은 해당 풀의 기록된 집계만 나타낸다. 낮은 값만으로 전체 서버가 한가했다고 할 수 없고, 특정 자원의 포화가 timeout 원인이었다고도 할 수 없다. Nginx p95 요약만으로 애플리케이션, DB, 네트워크 또는 load generator를 원인으로 지목할 수 없다.
- **검증 수준:** 지표 값과 timeout은 Observed. 병목 원인은 Hypothesis 단계에도 이르지 못할 정도로 위치가 좁혀지지 않았다.
- **남은 불확실성:** 정확한 실행 구간에 정렬된 앱 CPU/메모리/GC/thread pool, DB CPU·lock·I/O, 네트워크, 큐 깊이·대기 시간, Hikari 시계열과 generator 사용률 및 dropped iteration이 없다.

### 4. DB commit과 k6 예약 성공 간 6건 차이 — 심각도: 중간

- **관측:** DB commit 236건이고 k6 예약 성공은 230건이다(E08.json의 runs[0].counters.reservation_db_commit, k6_reservation_success).
- **영향:** 이 차이는 응답 유실, 측정 모집단 차이, 재시도, 실행 중단 시점 차이 등과 양립하지만 어느 설명도 입력으로 확인되지 않는다. 지금은 무결성 위반이라고 단정할 수 없으며, 성공 예약 수를 양쪽 중 하나로 확정해서 보고할 수도 없다.
- **검증 수준:** 집계 차이는 Observed. 원인은 미확인이다.
- **남은 불확실성:** 예약 ID와 시각을 이용한 commit·응답·재시도 대조가 필요하다. 중복 또는 누락 불변식의 기대값도 제공되지 않았다.

## Trade-off

후보 변경 전후의 비교가 없어 조회 쿼리 제거로 얻은 성능 이점은 확인되지 않았다. 부분 실행에서 확인되는 결과는 admission 392건, DB commit 236건, k6 예약 성공 230건, 클라이언트 timeout 및 중단이다. Hikari active/pending 최대치는 2/0으로 기록됐으나 전체 자원 비용이나 부하를 대표하지 않는다. 후보의 오류율, 복구 동작, 데이터 정합성, 완료 처리량에 대한 결론은 아직 없다.

## Decision

**NEEDS_MORE_EVIDENCE — Run14는 후보의 성능 비교 결과로 인정할 수 없다.** 이 판정은 비교 실험 유효성에 대한 것이다. 후보 코드의 성능이 나쁘다고 판정하거나 변경을 거부하는 근거는 아니다. 배포 확인, timeout 구간 파악, 미대응 commit 대조와 완료된 통제 실행이 필요하다. E08에는 성능 SLO나 무결성 요구사항이 없어 임의의 합격 기준을 만들지 않았다.

## Next Steps

1. **실행 조건과 후보 배포를 확인한다.**
   - **확인할 가설:** Run14가 의도한 후보 코드를 실행했는지, 중단 시점까지 어떤 부하와 설정이 적용됐는지 확인한다.
   - **자료:** 배포 이미지 및 git SHA, 배포 시각, 서비스 설정과 풀/worker 설정, k6 시나리오와 실제 시작률/완료율/dropped iteration, 실행 시작·중단 시각, generator CPU·메모리·네트워크.
   - **성공 조건:** 후보 코드 적용 여부와 요청된 부하를 기록으로 재구성할 수 있어야 한다. 확인할 수 없으면 Run14는 비교군에서 제외하고 부분 진단 기록으로 유지한다.
   - **중단 조건:** 배포 식별 또는 부하 기록을 재구성할 수 없으면 이 실행에 대한 성능 비교 결론을 더 확대하지 않는다.

2. **timeout과 6건 차이를 이벤트 단위로 대조한다.**
   - **확인할 가설:** k6 timeout이 HTTP 요청 대기인지 Queue admission/반복의 다른 구간인지, 그리고 DB commit 236건 중 k6 성공 230건에 포함되지 않은 6건의 상태가 무엇인지 구분한다.
   - **자료:** VU/iteration/request별 k6 timestamp, endpoint, 응답 코드, duration, 오류 및 timeout 단계; reservation ID와 timestamp; 앱 commit/응답 로그; request ID가 있는 Nginx access/upstream timing. 서버 TCP 캡처만 반복하지 말고 k6 측 응답 이벤트를 기준으로 대응시킨다.
   - **성공 조건:** 같은 요청 또는 예약 ID에 대해 클라이언트 결과와 서버 결과를 연결해 timeout 발생 단계와 6건의 처리 결과를 설명할 수 있어야 한다.
   - **중단 조건:** 상관 ID 또는 이벤트 기록이 없어 대조가 불가능하면 원인 주장은 보류한다.

3. **필요 자원 시계열을 모은 뒤 통제된 기준/후보 실행을 완료한다.**
   - **확인할 가설:** 후보의 조회 쿼리 제거가 사용자 관점 결과를 바꾸는지, 관측된 timeout이 서버 또는 generator의 자원 제약과 시간상 일치하는지 검증한다.
   - **변수와 통제:** 우선 배포 이미지 이외의 workload, 데이터, 환경, 네트워크 경로, 준비 시간과 설정을 고정하고 기준 및 후보를 비교한다. 반복 실행을 수행하고 실행 순서와 제외 사유를 기록한다. 코드 변경 외 설정을 함께 바꾸지 않는다.
   - **측정:** 클라이언트 end-to-end latency와 timeout을 raw event로 수집하고, 요청 시작·완료·오류·재시도·dropped를 구분한다. 앱 CPU/GC/thread pool, DB lock·CPU·I/O, pool acquisition/hold, 큐 대기 및 깊이, 네트워크, generator 포화도를 실행 구간에 맞춰 수집한다.
   - **성공 조건:** 서비스가 이미 정한 사용자 지연/오류/처리량 목표와 예약 무결성 조건을 만족하는지 평가한다. E08에는 이 목표가 없으므로 테스트 전에 기존 요구사항에서 확인해야 하며, 임의의 개선 퍼센트는 설정하지 않는다.
   - **중단 조건:** 사전에 정한 운영 안전 한계나 실행 중단 조건이 발생하면 중단하고, 실패 실행도 제외 근거와 함께 보고한다. 기존 요구사항이 확인되지 않으면 결과를 관측 비교로만 보고하고 채택 결론은 내리지 않는다.
