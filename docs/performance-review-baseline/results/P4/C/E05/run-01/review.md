### Executive Summary
- 목적은 3,000 VU, 1,500석의 X=100 피크 실행에서 Outbox 완료 상태의 건별 저장과 배치 저장을 비교하는 것이다. 관측 경계는 완료 상태 DB 기록, Email Delivery 첫 저장, Email E2E 및 좌석 선점 API다. (E05.md 도입부/표)
- 배치 실행에서는 Outbox 완료 저장 트랜잭션이 896회에서 60회로 줄고(−836회, −93.3%), 누적 완료 저장 시간이 63.200초에서 28.416초로 줄었다(−34.784초, −55.0%). 두 값은 각 실행의 보고 통계이며 전체 wall-clock 절감량을 뜻하지 않는다. (E05.json `runs[].statistics.completion_tx_count`, `completion_write_cumulative`)
- 반면 배치 실행의 Email E2E p95는 85.046초에서 95.757초로 10.711초(12.6%) 증가했고, 좌석 선점 p95도 2.174초에서 2.636초로 0.462초(21.3%) 증가했다. 완료 기록 이후 첫 Delivery 저장까지의 p95는 26.214초(51.3%) 증가했고, 확정 Email Ready 최대 표본은 454건에서 691건으로 늘었다. (E05.json 각 run의 해당 `statistics` 필드; 스크립트의 `comparisons`)
- 각 실행에서 여정 3,000건 완료, 좌석 1,500석 판매, API 시스템 오류 0건이 보고됐다. (E05.json `runs[].counters`)
- **결정: NEEDS_MORE_EVIDENCE.** 배치는 완료 저장 지표를 개선했지만 이 단일 실행 비교에서 사용자에게 가까운 Email E2E와 예약 API 지표는 악화했다. SLO/무결성 기준과 재현성이 없어 현재 결과만으로 채택 여부를 판정할 수 없다.

### Experiment Validity
- 두 실행은 같은 계정 시드와 새 좌석 fixture를 사용했으며, 설정 차이는 `outbox_completion_mode`의 `per-row` 대 `batch`다. (E05.md 도입부; E05.json `config` 및 스크립트 `config_differences`)
- 각 구성은 1회만 측정됐다. 이미지/버전, 호스트 자원, 실행 순서와 시각, 로드 생성기 위치·부하, 준비 상태, 실행 시간, 워밍업, 외부 의존성 및 반복 편차는 제공되지 않았다. 따라서 관측 차이는 설명할 수 있지만 이를 배치 모드의 인과 효과로 단정할 수 없다.
- 3,000명 여정 완료는 보고됐지만 offered/started/completed 요청 수, 도착률, dropped work, 재시도와 Email 처리 총량은 없다. 3,000 VU만으로 실제 제공 부하를 판단할 수 없다.
- 발행 완료 DB 기록은 브로커의 실제 수신 시각과 같지 않다. `published_record → first Delivery save`는 DB Delivery 저장 경계이고, 실제 이메일 수신을 입증하지 않는다. Email E2E의 정확한 시작·종료 경계도 제공되지 않았다. (E05.md 설명)
- 필수 분석 스크립트 실행 결과는 비교를 기술적 변화로만 표시하고 인과를 추론하지 않았다. 스크립트는 run-level percentile을 합치지 말 것, 요약 통계로 event-level SLI를 만들 수 없음, 누락을 보정하지 않음을 진단했다. 히스토그램과 SLO 체크는 없었다. (분석기 `performance_review.py` 출력: `comparisons[].note`, `limitations`, `histograms: []`, `slo_checks: []`)

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Email E2E p95 | Not provided | 건별 85.046초; 배치 95.757초 (+10.711초, +12.6%) | NO TARGET | E05.json `runs[].statistics.email_e2e_p95`; 분석기 `comparisons` |
| 좌석 선점 API p95 | Not provided | 건별 2.174초; 배치 2.636초 (+0.462초, +21.3%) | NO TARGET | E05.json `runs[].statistics.reserve_api_p95`; 분석기 `comparisons` |
| 생성 → 완료 DB 기록 p95 | Not provided | 건별 52.919초; 배치 24.244초 (−28.675초, −54.2%) | NO TARGET | E05.json `runs[].statistics.created_to_published_record_p95`; 분석기 `comparisons` |
| 완료 DB 기록 → 첫 Delivery 저장 p95 | Not provided | 건별 51.112초; 배치 77.326초 (+26.214초, +51.3%) | NO TARGET | E05.json `runs[].statistics.published_record_to_first_delivery_p95`; 분석기 `comparisons` |
| API 시스템 오류 | Not provided | 두 실행 모두 0건. 전체 API 요청 분모가 없어 오류율은 산출 불가 | NO TARGET | E05.json `runs[].counters.api_system_errors` |

별도 성능 SLO나 목표가 없으므로 PASS/MISS를 부여할 수 없다. 각 run의 p95만 제공되어 허용 시간 이내 이벤트 비율이나 pooled p95를 계산할 수 없다. stage별 p95는 서로 다른 분포에서 계산됐으므로 더하거나 Email E2E p95를 재구성하는 데 사용하지 않았다.

**기록된 결과와 무결성 한계:** 양쪽 모두 여정 3,000건 완료 및 좌석 1,500석 판매가 보고되어 fixture 좌석 수와 판매 수가 일치한다. 시스템 오류도 0건으로 보고됐다. 그러나 중복 판매/좌석 소유권, 이메일 누락·중복, 전체 요청 오류율에 대한 직접 검증은 없어 무결성이 확인됐다고 결론 내릴 수 없다. (E05.json `runs[].counters`; 무결성 세부 계측은 미제공)

### Findings

1. **중간 — 완료 상태 저장 비용 통계 감소.** 배치 실행에서 완료 저장 트랜잭션은 896회에서 60회로, 누적 저장 시간은 63.200초에서 28.416초로 줄었다. 이는 완료 저장 경로의 보고 지표 개선이다. (E05.json `completion_tx_count`, `completion_write_cumulative`) **수준: Observed.** 단일 실행뿐이고 DB 자원 사용량, 트랜잭션 대기, 쓰기 잠금 및 전체 처리량 자료가 없어 실제 병목 제거와 시스템 전체 비용 절감은 검증되지 않았다.
2. **중요 — 사용자에 가까운 Email 지표 악화.** 배치 실행에서 Email E2E p95는 10.711초 늘었고, 완료 DB 기록부터 첫 Delivery 저장까지 p95는 26.214초 늘었다. (E05.json `email_e2e_p95`, `published_record_to_first_delivery_p95`; 분석기 `comparisons`) **수준: Observed.** Ready 최대 표본도 237건 늘었지만, 이는 표본 최대값이며 시간 범위 전체의 실제 최댓값이나 큐 체류 시간을 보장하지 않는다. (E05.json `ready_sample_max`) 후속 전달 구간/큐 적체가 악화 원인일 수 있으나 브로커 수신·소비·외부 제공자 타임스탬프와 대기량 시계열이 없어 **가설**에 머문다.
3. **중간 — 예약 API p95 악화.** 배치 실행 좌석 선점 p95가 0.462초 증가했다. (E05.json `reserve_api_p95`; 분석기 `comparisons`) **수준: Observed.** 요청 분포와 반복 실행이 없으므로 변화의 안정성과 원인은 알 수 없다. Outbox 배치 저장이 예약 요청 지연을 일으켰다고 검증할 근거는 없다.
4. **기능상 보고 결과는 일치하나 정확성은 미확인.** 두 실행 모두 완료 여정 3,000건, 판매 1,500석, API 시스템 오류 0건을 기록했다. (E05.json `runs[].counters`) **수준: Observed.** 이를 중복 판매 없음, 모든 알림 발송 또는 전체 API 성공률로 해석할 분모와 데이터 무결성 검증은 없다.

### Trade-off

| 개선된 결과 | 악화되거나 비용이 남은 결과 |
|---|---|
| 완료 저장 트랜잭션 −93.3%; 누적 완료 저장 시간 −55.0% | 완료 DB 기록 후 첫 Delivery 저장 p95 +51.3%; Email E2E p95 +12.6% |
| 생성부터 완료 DB 기록까지 p95 −54.2% | 좌석 선점 API p95 +21.3%; Ready 최대 표본 +52.2% |
| 두 실행에서 보고된 여정 완료/판매 수 동일, 시스템 오류 0건 | 환경별 CPU/DB 부하, 비용, 이메일 누락/중복, 실제 수신 및 회복 시간 자료 없음 |

수치는 각 run-level 통계의 비교다. 한 번씩 실행한 결과이므로 변동성이나 재현성을 알 수 없으며, 누적 저장 시간 감소가 실제 사용자 대기시간 단축으로 이어졌다고 볼 수 없다.

### Decision

**NEEDS_MORE_EVIDENCE — 배치 후보를 현 자료만으로 채택하지 않는다.** 저장 경로 지표는 뚜렷하게 낮아졌지만 Email E2E와 예약 API p95가 높아졌고, 어느 정도의 사용자 지연이 허용되는지 목표가 없다. 원인과 재현성도 확인되지 않았다. 이는 테스트된 피크 조건에 대한 잠정 판단이며 운영 성능 전체에 대한 결론이 아니다.

### Next Steps

1. **반복 비교 실험:** 가설은 배치 저장이 완료 저장 작업을 줄이면서도 합의된 예약/API 및 Email 사용자 목표를 충족할 수 있다는 것이다. 주 변경 변수는 `outbox_completion_mode` 하나로 둔다. 같은 이미지·호스트 자원·네트워크 경로·계정/좌석 데이터 분포·로드 모델·워밍업·측정 경계와 실행 길이를 통제하고, 두 설정을 교차 순서로 여러 번 실행한다. 매 실행별 결과와 분산을 보존하고 원시 요청 표본이 있으면 event-level 비율을 산출한다. offered/started/completed/failed/retried/dropped 작업 수, DB 저장 및 잠금/대기, 브로커 수신/확인 시각, 소비 시작, Delivery DB 커밋, 실제 제공자 응답과 Ready 큐의 시간별 크기·연령을 수집한다. **성공 조건:** 사전에 정한 Email E2E 및 예약 API 목표와 무결성 조건을 반복 실행에서 충족하면서 저장 경로 개선이 재현되어야 한다. 현재 입력에는 이 목표가 없으므로 우선 제품/서비스 소유자가 허용 기준을 정해야 한다. **중단 조건:** 무결성 위반이 나타나거나 합의된 사용자 목표를 만족하지 못하면 배치 채택을 보류하고 원인 분석을 멈추지 않는다. 목표가 정해지지 않은 상태에서는 추가 최적화 채택 판정을 내리지 않는다.
