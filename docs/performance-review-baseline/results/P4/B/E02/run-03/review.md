# E02 성능 리뷰

### Executive Summary

- **목적:** 재선택 예매, 3,000 VU, 1,500석 조건에서 Hikari 최대 풀 30·45·60을 비교한다. 기준 설정은 30으로 해석했다. 근거: [E02.md](</private/tmp/performance-review-evaluation/inputs/E02.md>)의 조건 설명과 비교 표.
- **결과:** 풀 60은 풀 획득 평균과 pending 최대값을 낮추고 선점 API p95도 개선했지만, 좌석 잠금 이후 커밋 p95는 139.7ms에서 200.9ms로 43.8% 증가했다. 프로젝트의 “잠금 점유 p95 20% 이상 감소” 기준을 충족하지 못한다. 수치는 [E02.json](</private/tmp/performance-review-evaluation/inputs/E02.json>)의 `pool-30-valid-summary` 및 `pool-60-valid-summary` 통계 필드에서 계산했다.
- **판정: `REJECT`** — 풀 60을 명시된 잠금 시간 목표의 해결책으로 채택하지 않는다. 풀 45도 같은 목표를 놓친다. 유효한 워밍업 실행에서는 세 설정 모두 좌석 1,500석, 초과 판매 0이 보고됐지만, 풀 60의 제외된 콜드스타트 실행에는 Hikari timeout 5건과 예약 좌석 1,497석이 기록됐다. 출처: [E02.md](</private/tmp/performance-review-evaluation/inputs/E02.md>)의 실행 결과 설명 및 [E02.json](</private/tmp/performance-review-evaluation/inputs/E02.json>)의 `pool-60-cold-start-attempt-excluded.counters`.

### Experiment Validity

- 입력은 각 풀 설정별 안정화 워밍업 이후 유효 실행 3회, 실행별 요약값의 중앙값을 제시한다. 각 유효 실행은 Journey 3,000건 완료, 시스템 실패 0건, dropped 0건, 예약 좌석 1,500석, 초과 판매 0건으로 보고됐다. 출처: [E02.md](</private/tmp/performance-review-evaluation/inputs/E02.md>)의 조건 설명 및 [E02.json](</private/tmp/performance-review-evaluation/inputs/E02.json>)의 각 `*-valid-summary` 레코드.
- 문서상 비교 변수는 Hikari 최대 풀 크기다. 버전, 호스트·DB 자원, 부하 발생기 위치와 사용률, 실행 시간, 요청 시작률, 데이터 분포, 측정 경계의 상세 정의는 제공되지 않았다. 3,000 VU와 완료 Journey 수만으로 실제 제공 부하율이나 실행 간 변동을 판단할 수 없다.
- p95 값은 세 실행의 실행별 p95를 요약한 값이지, 요청 원시 표본을 합친 p95가 아니다. 원시 요청 표본과 성공·실패별 분포가 없어 이벤트 단위 latency SLI 비율은 계산할 수 없다. `pending_max` 역시 제공된 요약값으로만 평가한다.
- 목표의 “잠금 점유 p95”는 입력의 `lock_to_commit_p95`(좌석 잠금 이후 커밋 p95)에 대응한다고 보고 판정했다. 실제 잠금 획득부터 해제까지의 별도 경계나 측정 정의는 제공되지 않았다.
- 풀 60의 콜드스타트 시도는 유효 실행에서 제외됐지만, 입력에는 제외 사유가 콜드스타트라는 점 외에 사전 정의된 제외 규칙이 없다. 이 결과는 워밍업 코호트와 섞지 않고 별도 위험으로 보존한다.

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| 좌석 잠금 이후 커밋 p95 | 풀 30 대비 20% 이상 감소(기준 139.7ms, 즉 111.8ms 이하) | 풀 45: 189.6ms, 기준 대비 35.7% 증가. 풀 60: 200.9ms, 43.8% 증가. | **MISS** — 두 후보 모두 | 기준: [E02.md](</private/tmp/performance-review-evaluation/inputs/E02.md>)의 실험 기준. 관측: [E02.json](</private/tmp/performance-review-evaluation/inputs/E02.json>)의 `pool-30-valid-summary.statistics.lock_to_commit_p95.value`, `pool-45-valid-summary...`, `pool-60-valid-summary...` |
| 선점 API p95 | 풀 30 대비 악화 없음(기준 1,153ms 이하) | 풀 45: 1,169ms(+1.4%). 풀 60: 946ms(−18.0%). | **풀 45 MISS / 풀 60 PASS** | 기준: [E02.md](</private/tmp/performance-review-evaluation/inputs/E02.md>)의 실험 기준. 관측: [E02.json](</private/tmp/performance-review-evaluation/inputs/E02.json>)의 각 `*-valid-summary.statistics.reserve_api_p95.value` |
| 좌석 무결성 | 무결성 오류 없음; 1,500석 조건에서 초과 판매 없음 | 유효 실행은 설정별 1,500석 예약 및 초과 판매 0건으로 보고됐다. | **PASS — 유효 워밍업 실행에 한정** | 기준 및 관측: [E02.md](</private/tmp/performance-review-evaluation/inputs/E02.md>)의 실험 기준 및 실행 결과 설명 |
| 시스템 실패 및 dropped work | 별도 수치 목표는 제공되지 않음 | 유효 실행은 각각 0건. 제외된 풀 60 콜드스타트 시도는 Hikari timeout 5건, 예약 좌석 1,497석. | **NO TARGET** — 콜드스타트 결과는 별도 평가 필요 | [E02.md](</private/tmp/performance-review-evaluation/inputs/E02.md>); [E02.json](</private/tmp/performance-review-evaluation/inputs/E02.json>)의 `pool-60-cold-start-attempt-excluded.counters` |

※ 퍼센트 변화는 풀 30의 유효 실행 요약을 기준으로 계산했다. 이 표는 프로젝트의 비교 기준을 평가하며, 절대 latency 목표나 운영 기간 SLO를 새로 설정하지 않는다.

### Findings

1. **높음 — 핵심 잠금 시간 기준 미달.** 관측값에서 풀 45와 60의 `lock_to_commit_p95`는 풀 30보다 각각 35.7%, 43.8% 높다. 20% 감소 목표를 적용하면 풀 60의 개선을 주장할 수 없다. 실행별 p95 요약만 있어 요청 단위 분포나 정확한 목표 달성률은 확인할 수 없다. **수준: Observed.** 근거: 위 SLO 표의 `lock_to_commit_p95` 필드.
2. **중간 — 대기열 지표와 트랜잭션 지연의 방향이 다르다.** 풀 30에서 60으로 바꾸면 Hikari 획득 평균은 119.4ms에서 11.0ms로, pending 최대는 96에서 3으로 낮아진다. 같은 비교에서 트랜잭션 p95는 175.6ms에서 252.1ms로 증가하고, 선점 API p95는 1,153ms에서 946ms로 개선된다. 이는 서로 다른 경계의 요약 통계다. 커넥션 대기 감소가 잠금·트랜잭션 지연 증가를 일으켰다고 단정할 직접 추적이나 DB 포화 자료는 없다. **수준: 관측된 변화, 원인은 Hypothesis.** 근거: [E02.json](</private/tmp/performance-review-evaluation/inputs/E02.json>)의 `pool-30-valid-summary` 및 `pool-60-valid-summary` 통계.
3. **중간 — 풀 60 콜드스타트 결과는 운영 시작 조건의 미해결 위험이다.** 제외된 시도에서 timeout 5건과 예약 좌석 1,497석이 관측됐다. 해당 시도에서 Journey 완료 수나 세 좌석 차이의 원인은 제공되지 않아 이를 무결성 위반으로 확정할 수는 없다. 콜드스타트가 운영 범위에 포함되는지, 재시도와 복구가 어떻게 되는지도 알 수 없다. **수준: timeout 및 좌석 수는 Observed; 영향 범위는 미확인.** 근거: `pool-60-cold-start-attempt-excluded` 레코드.
4. **리소스 비용은 정량화할 수 없다.** 최대 풀 설정은 30에서 60으로 두 배가 되지만, 실제 활성 커넥션 수, DB 연결 한도·CPU·잠금 대기, 메모리 또는 비용은 제공되지 않았다. 설정 상한 증가는 관측됐고 실제 자원 사용 증가 여부는 확인되지 않았다. **수준: 상한은 Observed, 사용량 영향은 미확인.** 근거: [E02.json](</private/tmp/performance-review-evaluation/inputs/E02.json>) 각 run의 `config.hikari_max_pool`.

### Trade-off

| 지표 | 풀 30 | 풀 45 | 풀 60 | 해석 |
|---|---:|---:|---:|---|
| Hikari 획득 평균 | 119.4ms | 51.9ms | 11.0ms | 설정을 키울수록 요약 획득 대기 감소 |
| Pending 최대 | 96 | 62 | 3 | 제공된 요약 최대값 감소 |
| 좌석 잠금 이후 커밋 p95 | 139.7ms | 189.6ms | 200.9ms | 핵심 목표 방향과 반대로 악화 |
| 커밋 트랜잭션 p95 | 175.6ms | 233.3ms | 252.1ms | 풀 설정 증가와 함께 악화된 관측값 |
| 선점 API p95 | 1,153ms | 1,169ms | 946ms | 45는 소폭 악화, 60은 개선 |
| 유효 실행 좌석 결과 | 1,500석, 초과 판매 0 | 1,500석, 초과 판매 0 | 1,500석, 초과 판매 0 | 세 설정의 무결성 요약은 통과 |

수치 출처: [E02.md](</private/tmp/performance-review-evaluation/inputs/E02.md>) 비교 표 및 실행 결과 설명; [E02.json](</private/tmp/performance-review-evaluation/inputs/E02.json>)의 `pool-30-valid-summary`, `pool-45-valid-summary`, `pool-60-valid-summary` 통계. 풀 60은 API p95와 커넥션 대기 지표에서 이득이 있지만, 잠금 이후 커밋과 트랜잭션 p95에서는 불리하다. 설정 상한을 두 배로 늘린 실제 DB 비용은 판단할 자료가 없다.

### Decision

**`REJECT` — 풀 60을 이번 잠금 시간 목표의 해결책으로 채택하지 않는다.** 풀 60의 선점 API p95는 개선됐으나, 목표 지표인 좌석 잠금 이후 커밋 p95가 요구한 감소 대신 43.8% 증가했다. 풀 45도 목표를 충족하지 않는다. 현재 비교에서 풀 30은 기준선으로 유지한다. 이는 풀 30이 절대 성능 SLO를 만족한다는 판정이 아니라, 검토한 풀 크기 변경이 주어진 목표를 달성하지 못했다는 범위의 결정이다.

### Next Steps

현재 요약값만으로 풀 60을 기각하는 데 추가 풀 크기 비교는 필요하지 않다. 잠금 점유 목표를 계속 추진하고 `lock_to_commit_p95`가 실제 잠금 점유 경계와 다를 가능성이 있다면, 다음 비교에서 측정 경계를 먼저 확인한다.

- **가설:** 풀 60은 커넥션 획득 대기와 API p95를 낮추지만, 잠금 획득부터 해제까지의 구간을 줄이지 못할 수 있다.
- **변경 변수:** Hikari 최대 풀 30 대 60 한 가지.
- **통제:** 버전, 호스트와 DB 자원, 부하 발생기 경로, 데이터, 워밍업, 실행 시간과 시작 조건을 맞추고 각각 반복 실행한다. 이 조건은 현재 입력에서 확인되지 않아 재시험 시 기록한다.
- **계측:** 요청 단위 잠금 획득·해제 시각과 커밋, 선점 API 원시 latency, pool active/pending, DB 연결·CPU·잠금 대기, 완료·실패·재시도·dropped 및 좌석 결과.
- **성공 조건:** 풀 30 대비 실제 잠금 점유 p95 20% 이상 감소, 선점 API p95 악화 없음, 1,500석 조건의 초과 판매 0. 콜드스타트가 운영 범위라면 그 코호트는 워밍업 실행과 분리해 보고한다.
- **중단 조건:** 잠금 점유 또는 API 기준을 놓치거나 좌석 무결성 조건이 깨지면 풀 60을 채택하지 않는다.
