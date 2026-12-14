### Executive Summary

- **목적:** 분리된 이메일 큐에서 대량 이메일 Consumer를 2개에서 3개로 늘렸을 때 대량 이메일 처리 지연과 예매 관련 지표가 어떻게 달라지는지 보고 기본 Consumer 수의 근거를 평가한다. 입력은 합성 Email 1,000건/s × 40초와 예매 Journey 8회/s × 40초의 조건을 제시한다 (`inputs/E04.md`; 설정별 세부 필드는 `inputs/E04.json`).
- **핵심 결과:** Consumer 2개 실행은 좌석 선점과 확정 Email 목표를 충족하지만 대량 Email p95 목표를 놓쳤다. Consumer 3개 실행은 대량 Email과 확정 Email 목표를 충족하지만 좌석 선점 p95 목표를 놓쳤다. 정합성 위반은 두 실행 모두 0건이다.
- **결정: `NEEDS_MORE_EVIDENCE`.** 설정별 1회 실행의 요약값만 있고 두 설정 모두 세 가지 성능 목표를 함께 충족하지 않았다. 3개 설정의 대량 Email 개선은 관측됐지만, 그 설정을 기본값으로 채택할 근거는 부족하다.

### Experiment Validity

- 두 실행 모두 큐 토폴로지는 `separated`, booking Email Consumer는 1개다. 대량 Email Consumer 수만 2개에서 3개로 달라졌다고 입력에 기록되어 있으며, 분석 스크립트의 `config_differences`도 이 한 항목만 다르다고 확인한다 (`inputs/E04.json`, `performance_review.py` 출력의 `config_differences`).
- 문서상 각 설정은 1회 실행이다 (`inputs/E04.md`). 같은 부하 조건이 제시되지만 호스트 자원, 배포 버전, 테스트 경로, 캐시 및 워밍업, 측정 구간, 실행 순서, 부하 생성기 용량 등은 제공되지 않았다. 반복 간 변동성을 평가하거나 다른 환경 조건이 같았는지 확인할 수 없다.
- 각 실행의 `synthetic_offered`와 `synthetic_accepted`는 모두 40,000이다 (`inputs/E04.json`, 각 run의 `counters`). 이 값은 입력에 기록된 합성 Email 수락 카운터이며 최종 이메일 전달 수로 해석할 수 없다. 예매 Journey의 명목상 제공량은 조건상 320회지만, 실제 시작·완료·실패 수는 제공되지 않았다.
- 비교할 수 있는 지연값은 실행별 p95 요약뿐이다. 원시 요청 표본이나 히스토그램이 없어 이벤트 단위 SLI 비율을 계산할 수 없다. 두 실행의 p95를 합치거나 평균내지 않았다. 분석 스크립트도 히스토그램이 없고, run-level p95를 합산하지 않았으며, 요약값 SLO 검사는 이벤트 단위 SLI가 아니라고 표시한다 (`performance_review.py` 출력의 `histograms`, `limitations`).

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| 대량 Email p95, Consumer 2 | ≤300초 | 308.792초 | MISS | `bulk-consumers-2.statistics.bulk_email_p95` (`inputs/E04.json`); 스크립트 `slo_checks` |
| 대량 Email p95, Consumer 3 | ≤300초 | 246.201초 | PASS | `bulk-consumers-3.statistics.bulk_email_p95` (`inputs/E04.json`); 스크립트 `slo_checks` |
| 좌석 선점 p95, Consumer 2 | ≤100ms | 90.641ms | PASS | `bulk-consumers-2.statistics.booking_reserve_p95` (`inputs/E04.json`); 스크립트 `slo_checks` |
| 좌석 선점 p95, Consumer 3 | ≤100ms | 116.222ms | MISS | `bulk-consumers-3.statistics.booking_reserve_p95` (`inputs/E04.json`); 스크립트 `slo_checks` |
| 확정 Email p95, Consumer 2 | ≤10초 | 0.372초 | PASS | `bulk-consumers-2.statistics.booking_email_p95` (`inputs/E04.json`); 스크립트 `slo_checks` |
| 확정 Email p95, Consumer 3 | ≤10초 | 0.438초 | PASS | `bulk-consumers-3.statistics.booking_email_p95` (`inputs/E04.json`); 스크립트 `slo_checks` |

위 판정은 각 실행의 보고된 p95 요약값을 입력의 목표와 비교한 **실행 요약 검사**다. 목표 이하의 개별 요청 비율이나 운영 기간 SLO 준수율을 뜻하지 않는다.

**정합성 불변 조건:** `integrity_violations`는 Consumer 2와 3 실행 모두 0이다 (`inputs/E04.json`, 각 run의 `counters`). 입력은 위 세 지연 목표 외에 별도 정합성 목표 형식을 제시하지 않았으므로 이를 지연 SLO PASS로 합산하지 않는다.

### Findings

1. **중요 — 두 설정이 서로 다른 목표를 놓친다.** Consumer 2는 대량 Email p95가 목표보다 8.792초 높고 좌석 선점은 목표 이내다. Consumer 3은 대량 Email p95가 목표보다 53.799초 낮지만 좌석 선점은 목표보다 16.222ms 높다. 확정 Email p95는 각각 0.372초와 0.438초로 모두 10초 목표 이내다 (`inputs/E04.json`, `slos`; 스크립트 `slo_checks`). 따라서 현재 자료상 세 지연 목표를 모두 충족한 설정은 없다. **수준: Observed.** 표본 원시값과 반복 실행이 없어 각 요약의 변동성은 알 수 없다.

2. **중요 — 3개 Consumer에서 대량 Email p95가 낮아졌지만 기본값 결정에는 인과·재현 근거가 부족하다.** 스크립트 비교 결과, Consumer 2 대비 Consumer 3에서 대량 Email p95는 308.792초에서 246.201초로 62.591초(20.27%) 낮아졌다. 같은 비교에서 좌석 선점 p95는 25.581ms(28.22%) 높아졌고, 확정 Email p95는 66ms(17.74%) 높아졌다. 스크립트는 이 차이를 기술적 비교로만 제시하고 인과를 추론하지 않는다고 명시한다 (`performance_review.py` 출력의 `comparisons`). 설정별 단일 실행이라 반복 재현성이 확인되지 않았고, 자원·큐 대기·작업시간 텔레메트리도 없다. **수준: Observed**(요약값 차이); Consumer 증가가 각 변화를 일으켰다는 설명은 **Hypothesis**에 머문다.

3. **관측된 정합성 및 수락 카운터는 양호하나 범위가 제한된다.** 각 실행에서 합성 Email 제공·수락 카운터가 40,000/40,000이고 정합성 위반 카운터는 0이다 (`inputs/E04.json`, 각 run의 `counters`). 이는 입력에 기록된 경계에서의 수락과 정합성 관측이다. 최종 전달, 큐 배출 완료, 예매 완료량을 입증하지 않는다. **수준: Observed.**

4. **원인 병목은 확인되지 않았다.** 실행별 p95 외에 큐 길이·대기 시간, Consumer 처리량, CPU, DB 또는 연결 풀 대기, 부하 생성기 포화 정보가 없다 (`inputs/E04.json`에 해당 텔레메트리 없음). 따라서 좌석 선점 지연 증가를 특정 자원이나 경합 탓으로 돌릴 수 없다. **수준: Not verified.**

### Trade-off

| 관측 항목 | Consumer 2 → 3 | 해석 |
|---|---:|---|
| 대량 Email p95 | 308.792초 → 246.201초 (−62.591초, −20.27%) | 대량 Email 목표는 MISS에서 PASS로 바뀜 |
| 좌석 선점 p95 | 90.641ms → 116.222ms (+25.581ms, +28.22%) | 좌석 선점 목표는 PASS에서 MISS로 바뀜 |
| 확정 Email p95 | 0.372초 → 0.438초 (+66ms, +17.74%) | 두 실행 모두 10초 목표 PASS |
| 합성 Email 제공/수락 | 40,000/40,000 → 40,000/40,000 | 입력 카운터상 양쪽 동일; 최종 전달은 미측정 |
| 정합성 위반 | 0 → 0 | 두 실행에서 관측된 위반 없음 |
| 자원 비용·회복 | 제공되지 않음 | Consumer 1개 증설의 CPU·메모리 비용이나 부하 후 큐 회복 시간을 비교할 수 없음 |

증감률과 절대 차이는 스크립트 `comparisons`의 실행 요약 비교를 그대로 사용했다. 개선된 대량 Email 지표와 함께 좌석 선점 p95가 목표를 넘었다. 자원 사용량·오류·재시도·작업 완료량이 없어 전체 시스템의 비용과 신뢰성 영향을 판단할 수 없다.

### Decision

**`NEEDS_MORE_EVIDENCE` — 이 workload 조건에서 기본 Consumer 수를 확정하지 않는다.** Consumer 3은 대량 Email 목표를 충족하지만 좌석 선점 목표를 놓치고, Consumer 2는 반대다. 단일 실행씩의 요약은 재현성이나 차이의 원인을 보여주지 않는다. `synthetic_accepted` 카운터와 정합성 0은 유용하지만 최종 전달 또는 예매 완료를 입증하지 않는다. 현재 증거로 어느 한 설정이 명시된 모든 성능 목표와 정합성 조건을 함께 만족한다고 말할 수 없다.

### Next Steps

1. **2개 대 3개 Consumer 반복 비교:** 가설은 Consumer 수 증가가 대량 Email p95를 낮추는 동시에 좌석 선점 지연에 영향을 줄 수 있다는 것이다. 주 변경 변수는 대량 Email Consumer 수 하나로 유지하고, 두 설정을 동일한 환경·데이터·경로·워밍업·부하 조건에서 여러 번 실행하며 실행 순서를 교차한다. 반복마다 offered/started/completed/failed/dropped 수, 원시 요청 표본 또는 적절한 히스토그램, 큐 대기·나이와 배출량, 좌석 선점 p95, 확정 Email p95, 정합성 위반을 기록한다. **성공 조건:** 선택 후보가 반복된 유효 실행에서 세 기존 p95 목표(대량 Email ≤300초, 좌석 선점 ≤100ms, 확정 Email ≤10초)를 모두 충족하고 정합성 위반 0건을 유지한다. **중단 조건:** 후보 설정이 반복 실행에서 어느 하나의 목표를 놓치거나 정합성 위반이 관측되면 해당 설정을 기본값으로 채택하지 않고, 원인 판단에 필요한 대기·자원 텔레메트리를 추가한다.

#### 분석 스크립트 진단 기록

`performance_review.py`는 두 실행의 p95를 단위 변환 후 비교하고, `bulk_email_consumers`만 다르다고 확인했다. 세 목표에 대한 실행 요약 PASS/MISS를 출력했다. 진단상 히스토그램, 조정(reconciliation), 보고값 검증 자료는 없으며(`histograms`, `reconciliations`, `reported_value_checks`가 비어 있음), 요약 p95만으로 이벤트 단위 SLI를 계산하지 않았고 누락 표본·이벤트·지표를 보정하지 않았다 (`limitations`). 비교 결과는 인과를 증명하지 않는다는 스크립트 주의를 본 리뷰에 반영했다.
