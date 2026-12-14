# P0 실행 기록: 저장소·공식 자료·ImTicket 실험 조사

실행일: 2026-12-06  
범위: 읽기 전용 조사와 Phase 계획 작성  
상태: P0 완료

## Executive Summary

SkillKit은 필수 Skill 구조, 수동 비교 실험과 경량 구조 검증 도구를 이미 갖고 있다. 성능 리뷰를 별도 Skill 하나로 추가하고, 반복 계산만 dependency-free Python으로 분리하는 방향이 맞다.

공식 자료는 분석 관점과 SLI 정의 원칙을 제공한다. 보편적인 API 지연 목표나 처리량을 정하지 않는다. ImTicket-v2에는 좌석 응답 전달, 유입 제어, HikariCP, 행 잠금, 중요도별 Queue, Consumer 동시성, Outbox와 종합 SLO의 실제 비교가 있으며, 관측 결과와 실험 한계를 함께 보존해야 한다.

P0 조사 결과와 구체적인 P1–P6 구현·검증 순서를 PLAN.md에 기록했다. 실제 Skill 구현, 평가 실행과 스크립트 테스트는 시작하지 않았다.

## SkillKit 조사

| 항목 | 확인 결과 | 작업 영향 |
|---|---|---|
| 프로젝트 지침 | AGENTS.md에서 각 Skill의 9개 필수 섹션, examples/input.md, examples/output.md, evals/checklist.md, README 3곳 갱신을 요구 | SKILL.md 외에 예시와 인덱스도 같은 변경에 포함 |
| 생성 스크립트 | scripts/new_skill.py는 폴더, 필수 섹션을 포함한 SKILL.md, 예시 2개, 체크리스트를 생성. 기존 폴더 덮어쓰기를 거부 | 기존 SkillKit 방식으로 scaffold하고 사용자 내용으로 완성 |
| 구조 검증 | scripts/validate_skill.py는 필수 파일·디렉터리와 필수 섹션의 존재·비어 있지 않음을 검사. 행동 품질이나 계산 정확성은 검증하지 않음 | 구조 검증과 별도의 행동 평가가 필요 |
| 기존 Skill 구성 | 다수의 Skill은 SKILL.md, examples, evals/checklist를 기본으로 하고 기술별 참고 절차는 references에 분리 | Skill 본문은 실행 진입점으로 유지하고 조건별 상세는 Reference로 분리 |
| 기존 비교 실험 | text-summarization-baseline은 일반 요청과 Skill 요청을 수동 실행해 출력·점수·결론을 저장. 일부 반복은 같은 모델을 새 대화에서 사용하고, 평가 기준은 사람이 채점 | 현재 저장소에는 자동 실행·토큰 계측·실험 블라인딩을 보장하는 프레임워크가 없음. 수동 평가 구조를 유지하되 방법과 통제를 보강 |
| Skill Creator | 간결한 진입점, 필요한 세부만 Reference에 분리, 실제 사용에서 관찰된 오류에 한정해 수정, 작성한 script 실행 검증을 권고 | 일반 설명을 반복하지 않고 이 작업에 필요한 규칙만 Skill에 둠 |

SkillKit root AGENTS.md는 Skill 추가 후 구조 검증, commit, configured remote push를 저장소 기본 흐름으로 정한다. 이 P0 기록은 문서 조사 단계라 commit과 push를 하지 않았다.

## 공식 자료 조사

아래는 2026-12-06에 공식 문서에서 확인한 원칙이다. 프로젝트에서 고른 SLO 값과 구분한다.

| 자료 | 확인한 원칙 | Skill에 반영할 점 |
|---|---|---|
| Google SRE, Four Golden Signals | Latency, Traffic, Errors, Saturation. 성공·실패 요청 지연을 구분하고, 오류에는 잘못된 응답 콘텐츠와 정책상 지연 초과도 들어갈 수 있음 | 응답시간만 보지 않고 요청 부하, 오류, 포화를 함께 보고 실패 종류를 나눔 |
| Google SRE, SLI/SLO | SLI는 서비스 수준의 정량 측정, SLO는 그 SLI의 목표. SLI 측정 위치, 요청 범위, 시간창과 경계를 명확히 해야 함. 값은 사용자 요구에서 출발해야 함 | SLO가 없으면 관측을 보고하되 통과·실패를 새로 정의하지 않음 |
| Google SRE Workbook, Implementing SLOs | 가능한 경우 good events / total events로 SLI를 정의하고 error budget은 SLO에 허용된 실패량으로 계산 | 분자·분모·기간이 불명확하면 충족률과 error budget을 계산하지 않음 |
| Brendan Gregg, USE | 자원별 utilization, saturation, errors를 점검. 대기열은 포화 신호가 될 수 있고 장시간 평균은 짧은 포화 구간을 감출 수 있음 | Hikari pending·queue depth처럼 기다린 양과 시간을 CPU 평균과 함께 확인 |
| Grafana Labs, RED | 서비스 관점의 요청 rate, errors, duration을 본다. USE는 자원 관점과 상호 보완적 | RED와 USE를 경쟁 방법이 아니라 서로 다른 관측 관점으로 조합 |
| Grafana k6, Metrics·Thresholds | 메트릭 타입과 집계 방식이 다르며 threshold는 지정한 메트릭 식의 테스트 판정이다 | 특정 태그·실행의 요청 모집단을 확인하고, 테스트 threshold와 운영 SLO 기간을 구분 |
| Grafana k6, Arrival-rate VU allocation·Running large tests | Arrival-rate 모델의 목표 시작률은 VU가 충분해야 하며 부족하면 dropped_iterations가 생긴다. 대규모 부하에서는 발생기 자원과 OS 한계도 확인해야 함 | 설정한 목표 부하와 실제 시작량·완료량·dropped를 나누고, 부하 발생기가 병목인지도 기록 |
| Prometheus, Histograms and summaries·Query functions | Summary quantile은 여러 인스턴스나 실행 사이에서 집계할 수 없다. Histogram quantile은 bucket 데이터에서 계산되고 bucket 내부 보간 오차가 존재한다 | 서로 다른 p95를 평균·합산하지 않으며, histogram-derived quantile과 실제 원시 표본 percentile을 구분 |

### 공식 기준과 프로젝트 자체 기준

Four Golden Signals, USE, RED, SLI/SLO 및 계측의 한계는 분석 프레임워크다. 이들은 모든 서비스에 적용할 특정 p95, p99, RPS, SLO 기간을 주지 않는다.

ImTicket의 100ms 선점 목표, 300초 대량 메일 목표, 3,000 VU 피크 및 X/Y 대기열 설정은 프로젝트가 해당 테스트에서 선택한 기준이다. 다른 서비스의 기본값으로 사용하지 않는다. 프로젝트가 만든 p95 중앙값은 회차별 p95를 먼저 계산한 뒤 실행 간 요약한 값이지 전체 요청을 합친 p95가 아니다.

## ImTicket-v2 자료 조사

읽은 자료는 ImTicket-v2/docs/results/02·04·06·07·08·09·10, k6/config/slo.json, k6/scripts/check-slo.py, P6 Exec와 P6 결과·보조 스크립트다. 아래는 Skill 설계에 직접 영향을 주는 관측이다.

| 반복 작업 | 확인한 관측 | 평가 시 주의점 |
|---|---|---|
| 대규모 좌석 조회와 네트워크 | 158,337바이트 좌석 응답은 큰 본문 전달 조건에서 수신 실패가 두드러졌다. Gzip 뒤 8,852바이트로 감소했다. 공개 경로와 OCI 내부 대조, 즉시 유입과 정해진 도착률은 결과가 달랐다 | 응답 p95만으로 수신 성공을 대체하지 않는다. 단일 환경 차이로 특정 네트워크 장비를 원인으로 확정하지 않는다 |
| 대기열 유입 제어 | 3,000명 테스트에서 X=활성 Permit, Y=초당 admission을 조정했다. X와 Y, Status polling, 부하 전달 경로가 다른 실행은 직접적인 단일 변수 비교가 아니다 | 목표 VU와 실제 유입량, queue admission, 완료, dropped를 각각 확인 |
| Hikari 풀 크기 | pool 30·45·60을 3회 반복했다. 30→60에서 Hikari 획득 평균은 119.4→11.0ms, pending 최대 중앙값은 96→3으로 내려갔다. 좌석 잠금 후 커밋 p95는 139.7→200.9ms, 트랜잭션 p95는 175.6→252.1ms로 늘었고 선점 API p95는 1,153→946ms였다 | 풀 대기 감소만으로 DB 전체나 사용자 성능 개선을 선언하지 않는다. 세 실행은 같은 방향의 인과를 확정하지 않으며 콜드 스타트 실패도 보존 |
| 잠금·트랜잭션 분석 | Run13에서 좌석 FOR UPDATE SQL 평균 4.435ms, lock wait 3.922ms, 잠금 획득 후 트랜잭션 종료까지 106.59ms였다. 이 실행은 queue status timeout 3건 때문에 전체 workload 검증을 통과하지 못했다 | 진단용 계측과 유효한 성능 비교 실행을 구분. SQL, lock wait, 잠금 점유, API 응답 시간을 따로 표시 |
| 좌석 쓰기 변경 | 예약 저장 p95는 한 후보에서 20.4% 줄었지만 잠금 획득 후 커밋 구간의 개선은 10.0%였다. 성능 수용 기준은 20%였고 통과하지 못했다 | 하위 구간 개선은 종단 지표 및 사전 기준과 함께 판정 |
| 확정·대량 Email Queue 분리 | 초기 공유 Queue에서 확정 Email p95는 300/s에서 63.304초, 1,000/s에서 261.815초였다. 분리 실행에서 확정 Email은 0.372초였으나 1,000/s 대량 Email p95는 308.792초로 300초 기준에 미달했다 | Queue 분리 성과를 중요 알림 지연 격리로 한정하고 대량 작업과 예매 API의 남은 SLO를 함께 기록 |
| Consumer 동시성 | 대량 Email consumer 2→3에서 대량 p95 308.792→246.201초, 좌석 선점 p95 90.641→116.222ms로 변했다 | 단일 실행 관측 비교. 대량 처리와 예매 사용자 지표의 trade-off는 보고하되 반복 일반화나 인과 단정 금지 |
| Outbox 완료 저장 배치 | 완료 저장 트랜잭션 896→60회, 완료 저장 누적시간 63.200→28.416초, 이벤트→발행 완료 기록 p95 52.919→24.244초. 반면 확정 Email E2E p95 85.046→95.757초, 발행 완료 기록→첫 Delivery p95 51.112→77.326초 | 하위 저장 성능과 E2E 결과, Ready 증가, 예매 p95를 동시에 봐야 함. PUBLISHED DB 기록은 브로커 수신 시각과 같지 않음 |
| 통합 SLO | 정상 예매 8 Journey/s×40초는 3회 통과했고 10,000건 인앱 팬아웃 병렬 검증도 기록됐다. 3,000 VU 피크는 여정·재고·정합성이 통과한 구성에서도 Join·Status·좌석·결제·확정 알림 지연 목표가 미달했다 | 특정 정상·피크 부하의 결과를 운영 기간 전체 SLO로 표현하지 않음 |

### 데이터 정합성 평가 사례 확인

P6 X=200 원본 peak-x200.json은 integrityPassed=false, 876건 bookingConfirmedApplied, 875건 gatewayBookingEvents, Email/SMS 일부 UNKNOWN, reservedSeats 1,417, k6ConfirmedSeats 1,394, seatViolations 0을 함께 기록한다. 이는 감사·대사 불일치가 있다는 실제 결과다. 자료는 이를 좌석 이중판매라고 하지 않으므로 E07은 수량·이벤트 상태 불일치를 찾아내고 좌석 중복 판매가 0건인 점도 같이 보존해야 한다.

## 기존 정량 스크립트 재사용 조사

| 스크립트 | 현재 역할 | 재사용 결정 |
|---|---|---|
| k6/scripts/check-slo.py | k6 Point JSONL에서 요청별 지연·계약 검사와 dropped_iterations를 집계하고, 설정된 SLO로 good/total 및 통과 상태를 계산 | 분자·분모 검증 패턴을 참고. ImTicket 경로·API명 결합은 SkillKit 도구에 복사하지 않음 |
| P6 scripts/summarize-stages.py | Prometheus classic histogram 누적값을 구간 간 차감하고 p50/p95/p99를 upper bucket으로 출력 | reset·단조성·버킷 상한 표기 로직을 참고. 이 도구의 p95UpperBucket을 정확한 원시 percentile로 부르지 않음 |
| P6 scripts/summarize-runs.py | 미리 정한 P6 decision JSON 파일을 CSV와 그림으로 집계하고 normal run p95의 중앙값을 계산 | 실행별 요약과 전체 통합 percentile을 구분하는 표기만 참고 |
| P6 scripts/verify-load.py | OCI 격리 서비스, DB, broker, k6를 실제 호출하는 테스트 실행·집계기 | 라이브 환경 의존성과 부작용이 있어 새 SkillKit 분석 스크립트의 기반으로 복사하지 않음 |

SkillKit에는 현재 임의의 JSON·CSV를 파싱하거나 성능 지표를 계산하는 공통 스크립트가 없다. P3 범위는 P1에서 평가 자료의 실제 스키마를 확정한 뒤 정한다. 로그, 실행계획, Git diff와 비정형 Grafana export는 텍스트 근거로 해석할 수 있지만, 입력 스키마를 확인하기 전 자동 파싱을 약속하지 않는다.

## P0 미확인·미실행 항목

- 결과 디렉터리의 모든 개별 원시 시계열과 압축 증거를 전수 재계산하지 않았다. 보고서 요약과 연결된 원본 JSON·CSV 일부를 확인했다.
- 평가 케이스의 최종 raw fixture, SHA-256 출처 장부와 블라인드 입력은 아직 만들지 않았다.
- P0에서는 Skill, Python 스크립트, evaluation prompt를 작성하거나 실행하지 않았다.
- k6·Prometheus 문서의 공식 지침이 실제 서비스에서 선택할 목표값을 결정하지는 않는다.
- 외부 Provider의 실제 메일함 도달, 운영 SLO 기간과 부하 환경에서 관측하지 않은 원인은 해당 자료 범위 밖이다.

## 공식 참고 자료

- [Google SRE: Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/)
- [Google SRE: Service Level Objectives](https://sre.google/sre-book/service-level-objectives/)
- [Google SRE Workbook: Implementing SLOs](https://sre.google/workbook/implementing-slos/)
- [Brendan Gregg: The USE Method](https://www.brendangregg.com/usemethod.html)
- [Grafana Labs: The RED Method](https://grafana.com/blog/the-red-method-how-to-instrument-your-services/)
- [Grafana k6: Metrics](https://grafana.com/docs/k6/latest/using-k6/metrics/)
- [Grafana k6: Thresholds](https://grafana.com/docs/k6/latest/using-k6/thresholds/)
- [Grafana k6: Running large tests](https://grafana.com/docs/k6/latest/testing-guides/running-large-tests/)
- [Grafana k6: Arrival-rate VU allocation](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/arrival-rate-vu-allocation/)
- [Prometheus: Histograms and summaries](https://prometheus.io/docs/practices/histograms/)
- [Prometheus: Query functions and histogram_quantile](https://prometheus.io/docs/prometheus/latest/querying/functions/)

## 조사한 프로젝트 자료

- ImTicket-v2/docs/results/02_응답_전달과_Gzip.md
- ImTicket-v2/docs/results/04_세_병목_최종_확인.md
- ImTicket-v2/docs/results/06_Nginx_및_Redis_대기열_비교.md
- ImTicket-v2/docs/results/07_예매_쿼리와_좌석_잠금_점유.md
- ImTicket-v2/docs/results/08_OCI_내부_경로_진단.md
- ImTicket-v2/docs/results/09_좌석_선점_쓰기_최적화.md
- ImTicket-v2/docs/results/10_Hikari_커넥션_풀_크기_비교.md
- ImTicket-v2/k6/config/slo.json
- ImTicket-v2/k6/scripts/check-slo.py
- ImTicket-v2/docs/imticket_notification_Phases_P0-P6_v2/docs/notification/P6_Exec.md
- ImTicket-v2/docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p6/follow-up/decision.md
- ImTicket-v2/docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p6/follow-up/peak-x200.json
- ImTicket-v2/docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p6/relay/decision.md
- ImTicket-v2/docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p6/closure/decision.md
- ImTicket-v2/docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/verify-load.py
- ImTicket-v2/docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/summarize-stages.py
- ImTicket-v2/docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/summarize-runs.py
