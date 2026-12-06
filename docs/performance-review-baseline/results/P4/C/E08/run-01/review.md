# 성능 리뷰 — E08 / Run14

## Executive Summary

- **목적:** 예약 생성 경로에서 사용자 조회 쿼리 하나를 제거한 후보를 공개 OCI 경로에서 시험하고, 이 실행이 성능 비교 자료로 유효한지 평가한다. (E08.md)
- **핵심 결과:** Run14는 3,000 VU가 시작된 뒤 Queue timeout이 반복되어 수동 중단됐고, `run_completed=false`, 종료 코드 130이다. 후보 코드가 배포됐는지는 `unknown`이다. (E08.md; E08.json `runs[0].config`, `runs[0].counters.vus_started`)
- **결정: `NEEDS_MORE_EVIDENCE`.** Run14는 timeout과 처리 결과 간 차이를 조사할 진단 자료로는 유효하지만, 후보 성능 비교로는 유효하지 않다. 배포 상태가 확인되지 않고, 완료된 실행이나 기준선이 없으며, 사용자 관측 성공과 DB commit 간 차이가 해소되지 않았다.

## Experiment Validity

| 항목 | 관측 및 한계 |
|---|---|
| 실행 상태 | Queue timeout이 반복되어 수동 중단됐고 k6 종료 코드는 130이다. 실행은 완료되지 않았다. (E08.md; E08.json `runs[0].config.run_completed`, `runs[0].config.exit_code`) |
| 후보 버전 | `candidate_code_deployed=unknown`; 후보 변경이 실제 실행에 포함됐다고 확인할 수 없다. (E08.json `runs[0].config.candidate_code_deployed`) |
| 비교군 | 기준선 실행, 동일 조건 대조 결과, 반복 실행이 입력에 없다. 스크립트의 `comparisons` 및 `config_differences`도 비어 있다. |
| 부하 모델 | 3,000 VU 시작은 기록됐지만 실행 시간, arrival rate, 실제 시작·완료 요청률, dropped iteration, 생성기 자원 사용량은 없다. VU 수만으로 제공 부하나 처리량을 알 수 없다. (E08.json `runs[0].counters.vus_started`; experiment-validity 기준) |
| 측정 경계 | Nginx 통계와 k6 카운터는 있으나 요청 ID별 상관관계, timeout 수·분포·기한, 각 측정 구간은 없다. 서버 TCP 캡처는 payload가 클라이언트 네트워크 인터페이스까지 도착했는지 검증하지 못했다. (E08.json `runs[0].counters.server_tcp_capture_payload_verified_at_client`; E08.md) |
| 서버·데이터 조건 | 이미지/커밋, 서버 사양과 사용률, 데이터 분포, 워밍업, DB·외부 의존성 상태 및 테스트 구간별 설정은 제공되지 않았다. |

## SLO Evaluation

입력에 SLO나 무결성 목표가 없다. 스크립트의 `slo_checks`는 비어 있으므로 성능 합격/불합격을 판정할 수 없다.

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Queue Join/Status 사용자 응답 | Not provided | 두 경로에서 timeout이 반복 관측됐지만 횟수, 시간 분포, timeout 기준은 없다. | NOT EVALUABLE | E08.md; E08.json에는 timeout별 원시 이벤트가 없음 |
| Queue Join HTTP 200 | Not provided | 기록된 응답 2,999/2,999. 이는 카운터에 포함된 HTTP 응답만의 비율이며 전체 제공 요청의 성공률로 확정할 수 없다. | NO TARGET | E08.json `runs[0].counters.k6_join_http_200`, `k6_join_http_total` |
| Queue Status HTTP 200 | Not provided | 기록된 응답 85,664/85,664. 같은 모집단 한계가 있으며 timeout 관측과 함께 해석해야 한다. | NO TARGET | E08.json `runs[0].counters.k6_status_http_200`, `k6_status_http_total`; E08.md |
| Nginx 요청 지연 | Not provided | Join request p95 174 ms, Status request p95 72 ms. 완료된 실행의 원시 표본이나 timeout 포함 여부는 제공되지 않았다. | NO TARGET | E08.json `runs[0].statistics.nginx_join_request_p95`, `nginx_status_request_p95` |
| Nginx upstream 지연 | Not provided | Join upstream p95 45 ms, Status upstream p95 72 ms. | NO TARGET | E08.json `runs[0].statistics.nginx_join_upstream_p95`, `nginx_status_upstream_p95` |
| 예약 결과 무결성 | 무결성 불변조건 미제공 | DB commit 236건, k6가 확인한 예약 성공 230건. 카운터 모집단/시간창이 일치한다면 6건 차이가 있으나, 입력만으로 대응 관계를 확정할 수 없다. | NOT EVALUABLE | E08.json `runs[0].counters.reservation_db_commit`, `k6_reservation_success` |

스크립트 진단 결과는 단일 실행 요약만 제공한다. `comparisons`, `config_differences`, `histograms`, `reconciliations`, `reported_value_checks`, `slo_checks`는 모두 비어 있다. 진단 제한은 실행별 p95를 합친 pooled percentile이 아니며, 요약 통계만으로 이벤트 단위 SLI를 만들 수 없고, 관측 차이나 설정 변화가 인과관계를 입증하지 않으며, 누락된 표본·이벤트·지표를 보충하지 않는다고 명시한다. 따라서 이 보고서도 해당 추론을 하지 않는다.

## Findings

### 1. 비교 타당성 부족 — 심각도: 높음

- **관측:** 미완료 실행, 후보 배포 상태 불명, 기준선 부재. (E08.json `runs[0].config`; E08.md)
- **영향:** 후보의 속도나 안정성이 기준 동작보다 나아졌는지 또는 악화됐는지 판단할 수 없다.
- **검증 수준:** **Observed** — 실행 및 설정 메타데이터에 직접 기록됨.
- **남은 불확실성:** 실제 실행 이미지, 조건이 맞는 기준선, 반복 결과가 없다. 따라서 Run14의 증상을 후보 코드에 귀속할 수 없다.

### 2. 사용자 timeout과 예약 확인 차이 — 심각도: 높음

- **관측:** Queue Join/Status timeout이 반복됐다. Queue admission 완료 392건, DB commit 236건, k6 예약 성공 230건이다. (E08.md; E08.json `runs[0].counters.queue_admission_completed`, `reservation_db_commit`, `k6_reservation_success`)
- **영향:** 서버가 commit한 예약과 k6가 성공으로 확인한 예약의 관계가 불명확하다. 동일한 요청 모집단이라면 6건 차이를 요청 단위로 설명해야 한다. 사용자 관점의 완료 여부나 재시도 시 중복 위험을 이 자료만으로 판정할 수 없다.
- **검증 수준:** timeout 및 카운터 값은 **Observed**. 응답 전달 경로가 차이의 원인이라는 주장은 **Hypothesis**에 그친다.
- **남은 불확실성:** 개별 요청 ID, commit/응답 시각, 재시도, 최종 DB 상태가 없다. 서버 TCP 캡처만으로 payload가 클라이언트에 도달했는지는 확인되지 않았다. (E08.json `runs[0].counters.server_tcp_capture_payload_verified_at_client`)

### 3. Nginx 경계별 p95 차이는 원인을 특정하지 않음 — 심각도: 중간

- **관측:** Join request p95 174 ms와 upstream p95 45 ms, Status request 및 upstream p95는 각각 72 ms다. (E08.json `runs[0].statistics`의 네 p95 필드)
- **영향:** Join 구간에는 서로 다른 Nginx 측정값이 보고됐지만, 각각의 p95를 빼서 proxy, 네트워크 또는 대기 비용으로 배분할 수 없다. 동일 요청 표본의 경계별 타이밍과 분포가 제공되지 않았다. Status p95가 같다는 사실도 요청별 추가 시간이 0임을 보이지 않는다.
- **검증 수준:** 통계값은 **Observed**; 특정 계층을 병목 원인으로 지목하는 것은 **Hypothesis**.
- **남은 불확실성:** 요청별 `request_time`/`upstream_response_time`, 시간 초과 요청 로그, 요청 ID와 클라이언트 시각이 필요하다.

### 4. Hikari 지표에서 pool 대기 증거 없음 — 심각도: 낮음

- **관측:** Hikari active 최대 2, pending 최대 0. (E08.json `runs[0].counters.hikari_active_max`, `hikari_pending_max`)
- **영향:** 기록된 최대값에는 connection pool 대기가 보이지 않는다. 이 값만으로 DB, CPU, 다른 스레드 풀, 네트워크 또는 전체 실행 동안의 포화를 배제할 수 없다.
- **검증 수준:** **Observed** — 제공된 최대 카운터에 한정.
- **남은 불확실성:** 계측 간격과 전체 실행의 시계열, connection acquisition/hold 시간, DB lock 및 트랜잭션 지연이 없다.

## Trade-off

| 측면 | 현재 증거 |
|---|---|
| 의도한 개선 | 사용자 조회 쿼리 한 개 제거가 목적이지만 후보 배포 여부부터 확인되지 않아 성능 효과를 측정하지 못했다. (E08.md; E08.json `runs[0].config.candidate_code_deployed`) |
| 사용자 결과·신뢰성 | 반복 timeout과 미완료 실행이 관측됐다. DB commit과 k6 성공 카운터 사이의 차이도 조정되지 않았다. |
| 처리량 | 392건 admission, 236건 commit, 230건 k6 확인이 기록됐지만 실행 길이와 제공 부하율이 없어 TPS나 완료율 비교가 불가능하다. |
| 자원 비용 | Hikari 최대 active 2/pending 0 이외의 CPU, 메모리, GC, 네트워크, DB 부하 자료가 없다. |
| 인과성 | 후보 변경 효과와 timeout의 원인을 둘 다 이 실행으로 확정할 수 없다. |

## Decision

**`NEEDS_MORE_EVIDENCE` — Run14에 한정.** 이 실행은 timeout, 응답 전달, commit 확인 차이를 추적할 근거로 보존해야 한다. 단, 완료된 비교군이나 배포 확인이 없으므로 후보를 채택하거나 기각하는 성능 근거로 사용해서는 안 된다. 요구 SLO와 무결성 목표가 제공되지 않아 임의의 임계값은 설정하지 않는다.

## Next Steps

1. **실행 대상 확인:** 배포 이미지 digest/커밋, 설정, 배포 시각을 k6 실행 시각 및 서버 로그와 맞춰 후보 코드가 실제 적용됐는지 확인한다. 재실행 전 합의된 성능 목표와 무결성 불변조건을 명시한다. 입력에는 성공 임계값이 없으므로 수치 목표는 기존 요구사항에서 정해야 한다.
2. **비교 가능한 재실행:** 공개 OCI 경로, 부하 모델, 데이터, 서버·DB 설정, 워밍업, 실행 길이와 계측 경계를 고정하고 기준선과 확인된 후보를 비교한다. 시작/완료 요청률, dropped iteration, timeout 및 재시도, 생성기 자원을 수집하고 각 실행의 종료 상태를 보존한다. 반복 실행으로 일회성 변동을 구분한다.
3. **요청 단위 응답 추적:** k6의 각 요청 시작·종료·timeout과 요청 ID를 Nginx 로그의 request/upstream 시간과 정렬한다. 서버 캡처만으로 확인되지 않은 클라이언트 수신 여부는 부하 생성기 측 응답 로그 또는 클라이언트 측 네트워크 계측으로 확인한다.
4. **예약 결과 조정:** 같은 요청 ID로 queue admission, DB commit, 서버 응답 전송, k6 수신/성공, 재시도 및 최종 DB 상태를 연결해 236 commit과 230 k6 성공의 차이를 설명한다. 무결성 합격 기준은 사전에 정한 불변조건에 따라 판정한다.
5. **병목 가설 분리:** 동일 시간축으로 queue depth/age와 처리율, connection acquisition/hold 및 pending, DB transaction/lock 대기, 서버 CPU·메모리·GC·네트워크, 생성기 사용률을 수집한다. 다음 실험에서는 주 변경 변수를 하나로 유지하고, 기존 요구사항 충족 여부와 실패 시 중단 조건을 기준으로 판단한다.
