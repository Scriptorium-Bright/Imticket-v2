### Executive Summary

- **목적:** 분리된 이메일 Queue에서 대량 Consumer 2개와 3개의 관측 결과를 프로젝트 p95 목표와 비교해 기본 Consumer 수를 정할 근거를 평가한다. 실행 조건은 합성 이메일 1,000건/s × 40초와 예매 Journey 8건/s × 40초다 (`E04.md`; `E04.json`의 `runs` 및 `slos`).
- **결과:** Consumer 2개는 좌석 선점 p95와 확정 Email p95 목표를 충족하지만 대량 Email p95 목표를 놓쳤다. Consumer 3개는 대량 Email p95와 확정 Email p95 목표를 충족하지만 좌석 선점 p95 목표를 놓쳤다. 두 설정 모두 정합성 위반은 0건으로 보고됐다.
- **결정:** **NEEDS_MORE_EVIDENCE.** 현재 결과에서 두 설정 중 어느 것도 세 p95 목표를 모두 충족하지 않았다. 설정별 단일 실행의 요약치이므로 이 결과만으로 기본값을 정하거나 Consumer 수가 지표 변화의 원인이라고 결론 내릴 수 없다.

### Experiment Validity

- 입력상 변경한 설정은 `bulk_email_consumers`(2 → 3) 하나다. 예매 Email Consumer는 1개로 같고 Queue topology도 `separated`로 같다 (`E04.json`, 각 실행의 `config`).
- 두 실행에 같은 부하가 제시됐다. 각 실행의 합성 이메일 offered와 accepted는 모두 40,000건이다 (`E04.json`, 각 실행의 `counters`). 이는 수락 수가 offered 수와 같다는 뜻이며, 실제 발송 완료나 수신을 입증하지 않는다.
- 설정별 반복은 1회다 (`E04.md`). 버전, 호스트 자원, 부하 생성기 위치와 용량, 실행 순서와 시각, 데이터 분포, 워밍업, 측정 시작·종료 경계, 완료·재시도·누락·드롭 수, Queue drain 여부는 제공되지 않았다. 따라서 차이는 관측된 실행 요약 간의 차이이며, 안정적인 설정 효과로 귀속할 근거는 부족하다.
- 리뷰 스크립트는 p95 차이를 기술적으로 계산하고 인과를 추론하지 않는다고 명시했다. 또한 실행별 p95를 pooled p95로 취급하지 않고, 요약치만으로 event-level SLI 비율을 산출하지 않는다고 진단했다.

### SLO Evaluation

아래 판정은 프로젝트가 제시한 목표에 대해 각 실행의 보고된 p95 요약치를 직접 대조한 결과다. 원시 요청 샘플이 없어 event-level SLI 비율이나 운영 기간 SLO 준수율로 해석할 수 없다.

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| 대량 Email p95, Consumer 2개 | ≤300초 | 308.792초 | MISS | `E04.json`, `bulk-consumers-2.statistics.bulk_email_p95`; 스크립트 `slo_checks` |
| 좌석 선점 p95, Consumer 2개 | ≤100ms | 90.641ms | PASS | `E04.json`, `bulk-consumers-2.statistics.booking_reserve_p95`; 스크립트 `slo_checks` |
| 확정 Email p95, Consumer 2개 | ≤10초 | 0.372초 | PASS | `E04.json`, `bulk-consumers-2.statistics.booking_email_p95`; 스크립트 단위 정규화 후 372ms |
| 대량 Email p95, Consumer 3개 | ≤300초 | 246.201초 | PASS | `E04.json`, `bulk-consumers-3.statistics.bulk_email_p95`; 스크립트 `slo_checks` |
| 좌석 선점 p95, Consumer 3개 | ≤100ms | 116.222ms | MISS | `E04.json`, `bulk-consumers-3.statistics.booking_reserve_p95`; 스크립트 `slo_checks` |
| 확정 Email p95, Consumer 3개 | ≤10초 | 0.438초 | PASS | `E04.json`, `bulk-consumers-3.statistics.booking_email_p95`; 스크립트 단위 정규화 후 438ms |

**정합성 관측:** 두 실행 모두 `integrity_violations: 0` (`E04.json`, 각 실행의 `counters`). 별도 정합성 목표와 검사 범위는 명시되지 않았으므로 이를 보고된 실행에서 위반이 관측되지 않은 것으로 기록한다. 모든 데이터 경로의 정합성이 검증됐다고 확대 해석할 수는 없다.

### Findings

1. **보통 — Consumer 3개에서 대량 Email p95 목표 통과.** `bulk_email_p95`는 308.792초에서 246.201초로 62.591초 낮아졌다(스크립트 비교: −20.27%). 목표는 300초 이하이므로 2개 설정은 MISS, 3개 설정은 PASS다. **검증 수준: Observed.** 한 번씩의 run-summary 비교라 재현성, 이벤트 분포, 실제 완료 경계는 확인되지 않았다.
2. **높음 — Consumer 3개에서 좌석 선점 p95 목표 이탈.** `booking_reserve_p95`는 90.641ms에서 116.222ms로 25.581ms 높아졌다(스크립트 비교: +28.22%). 따라서 3개 설정은 100ms 목표를 놓친다. 두 값의 차이가 공유 자원 경합 등에서 비롯됐을 수는 있지만 관련 자원·대기·trace 자료가 없어 원인은 **Hypothesis**에 그친다. 상관관계나 인과는 검증되지 않았다.
3. **낮음 — 확정 Email p95는 두 설정 모두 목표 안이다.** 0.372초와 0.438초는 각각 10초 이하이며, 스크립트 비교상 66ms 증가(+17.74%)했다. **검증 수준: Observed.** 실행별 p95 요약이며 원시 표본과 측정 경계는 제공되지 않았다.
4. **낮음 — 합성 이메일 수락 및 정합성 카운터.** 각 설정에서 offered 40,000건, accepted 40,000건, integrity violations 0건이 보고됐다. **검증 수준: Observed.** 발송 완료·수신, 재시도·드롭, 데이터 검사의 범위는 확인할 수 없다.

### Trade-off

| 지표 | Consumer 2개 | Consumer 3개 | 관측된 변화 |
|---|---:|---:|---|
| 대량 Email p95 | 308.792초 (MISS) | 246.201초 (PASS) | 62.591초 감소, −20.27% |
| 좌석 선점 p95 | 90.641ms (PASS) | 116.222ms (MISS) | 25.581ms 증가, +28.22% |
| 확정 Email p95 | 0.372초 (PASS) | 0.438초 (PASS) | 66ms 증가, +17.74%; 목표 여유 내 |
| 합성 Email accepted/offered | 40,000/40,000 | 40,000/40,000 | 둘 다 수락 수가 offered와 일치 |
| 정합성 위반 카운터 | 0 | 0 | 둘 다 위반 0건 보고 |

소비자 자원 사용량, DB·Queue 포화, 비용, 복구 시간은 제공되지 않아 자원 비용과 운영상 trade-off는 평가할 수 없다. 변화율과 방향은 스크립트가 계산한 실행 간 기술 통계이며 원인 증거가 아니다.

### Decision

**NEEDS_MORE_EVIDENCE** — 제공된 목표를 모두 만족한 설정은 없다. 2개는 대량 Email p95를, 3개는 좌석 선점 p95를 놓쳤다. 단일 실행 요약만으로 기본 Consumer 수를 고르면 어느 목표를 우선할지에 대한 근거도, 관측 차이가 반복될지에 대한 근거도 부족하다. 이 판정은 제시된 합성 부하와 실행 자료에 한정된다.

### Next Steps

1. **2개 대 3개 설정의 반복 비교:** 가설은 관측된 대량 Email 개선과 좌석 선점 악화가 재현되는지 확인하는 것이다. 주 변경 변수는 `bulk_email_consumers` 하나로 둔다. 같은 환경·데이터·부하·워밍업·측정 경계에서 실행 순서를 교차하거나 무작위화해 양 설정을 반복하고, 반복 횟수는 실행 간 변동을 판단할 수 있도록 사전에 정한다. 원시 latency 표본 또는 동일 기준의 반복별 p95, offered/started/completed/failed/retried/dropped 수, Queue 유입·완료와 backlog age/drain, 좌석 선점의 대기 구간 및 CPU·스레드·DB/connection 포화를 기록한다. **성공 조건:** 설정별 반복 결과가 대량 Email p95 ≤300초, 좌석 선점 p95 ≤100ms, 확정 Email p95 ≤10초를 일관되게 만족하고 정합성 위반이 관측되지 않는지 판정할 수 있어야 한다. **중단 조건:** 두 후보 중 어느 것도 반복해서 모든 목표를 만족하지 못하면 둘 중 하나를 기본값으로 채택하지 말고, 우선순위가 확인된 추가 설정 실험 또는 더 좁은 계측으로 넘어간다.
