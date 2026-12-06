# E04 성능 리뷰

## Executive Summary

- **목적:** 분리된 이메일 Queue에서 대량 Email Consumer를 2개에서 3개로 늘렸을 때, 대량 Email과 예매 지표의 프로젝트 목표 충족 여부 및 기본 Consumer 수 결정 근거를 평가한다. 부하는 합성 Email 1,000건/s와 예매 8 Journey/s를 각각 40초 실행한 조건이다. (E04.md 요약; E04.json `runs[].config`, `runs[].statistics`)
- **결과:** Consumer 2는 예매 선점과 확정 Email 목표를 충족하지만 대량 Email p95 목표를 놓친다. Consumer 3은 대량 Email과 확정 Email 목표를 충족하지만 예매 선점 p95 목표를 놓친다. 두 실행 모두 보고된 정합성 위반은 0건이다.
- **결정: `NEEDS_MORE_EVIDENCE`.** 설정당 단일 실행이고 목표 간 결과가 엇갈려 기본값을 고를 근거가 부족하다. Consumer 3에서 관찰된 대량 Email p95 감소가 재현되는지, 예매 선점 악화와 함께 나타나는지 반복 비교가 필요하다.

## Experiment Validity

- E04.md는 대량 Consumer 수만 바꾼 단일 실행 두 개라고 명시한다. JSON에서도 `bulk_email_consumers`만 2와 3으로 다르고, `booking_email_consumers: 1`, `queue_topology: separated`는 동일하다. 주어진 조건 안에서는 한 변수를 비교했다.
- 각 실행은 40초 부하 조건이며 합성 Email offered 수는 40,000건이다 (`E04.json`, 각 run의 `counters.synthetic_offered`). `synthetic_accepted`도 각각 40,000건이다. 예매는 8 Journey/s × 40초, 즉 실행당 320 Journey를 제시하지만, 실제 시작·완료 수는 제공되지 않았다.
- 설정별 반복은 1회다. 버전, 하드웨어/리소스 제한, 부하 생성기 상태, 실행 순서, 데이터·캐시 상태, 워밍업, 지표의 정확한 시작/종료 경계, 실패·재시도·드롭 수는 제공되지 않아 재현성과 비교의 외적 타당성을 판단할 수 없다.
- 수치는 run-level p95 요약이다. 원시 이벤트 표본이나 분포가 없어 목표 이하인 이벤트의 정확한 비율은 계산할 수 없다. 따라서 아래 PASS/MISS는 **각 실행에 보고된 p95 값의 목표 비교**이며, 운영 기간 SLO 준수나 정확한 이벤트 good/total 비율 판정은 아니다.

## SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---:|---:|---|---|
| 대량 Email p95 — Consumer 2 | ≤300 s | 308.792 s | MISS | E04.md 표; E04.json `runs[0].statistics.bulk_email_p95` |
| 대량 Email p95 — Consumer 3 | ≤300 s | 246.201 s | PASS | E04.md 표; E04.json `runs[1].statistics.bulk_email_p95` |
| 예매 선점 p95 — Consumer 2 | ≤100 ms | 90.641 ms | PASS | E04.md 표; E04.json `runs[0].statistics.booking_reserve_p95` |
| 예매 선점 p95 — Consumer 3 | ≤100 ms | 116.222 ms | MISS | E04.md 표; E04.json `runs[1].statistics.booking_reserve_p95` |
| 확정 Email p95 — Consumer 2 | ≤10 s | 0.372 s | PASS | E04.md 표; E04.json `runs[0].statistics.booking_email_p95` |
| 확정 Email p95 — Consumer 3 | ≤10 s | 0.438 s | PASS | E04.md 표; E04.json `runs[1].statistics.booking_email_p95` |

**정합성 불변 조건** (성능 SLO와 별도): `integrity_violations = 0`이 두 실행에서 관측됐다 (`E04.json`, 각 run의 `counters.integrity_violations`; E04.md 표). 위반 정의와 검사 범위는 제공되지 않았으므로, 보고된 카운터가 0이라는 사실 이상으로 데이터 무결성을 보증한다고 해석할 수 없다.

두 실행 모두 `synthetic_accepted / synthetic_offered = 40,000 / 40,000`이다 (`E04.json`, 각 run의 `counters`). 이는 입력 파일의 “수락” 카운터에 한정된다. 카운터의 시스템 경계가 명시되지 않았으며, 처리 완료나 수신자 전달을 입증하지 않는다.

## Findings

1. **목표 조합을 충족하는 설정이 이번 결과에는 없다.** Consumer 2는 대량 Email 목표를 8.792초 초과하고, Consumer 3은 예매 선점 목표를 16.222ms 초과한다. 두 설정 모두 확정 Email 목표는 충족한다. (E04.json `runs[].statistics`; 목표는 `slos[]`) **심각도:** 목표 미충족. **수준:** Observed. **불확실성:** 설정당 1회 요약이라 실행 간 변동을 알 수 없다.
2. **Consumer 3에서는 서로 다른 방향의 변화가 관측됐다.** Consumer 2에서 3으로 바꾼 실행 간 대량 Email p95는 308.792초에서 246.201초로 62.591초 낮고, 예매 선점 p95는 90.641ms에서 116.222ms로 25.581ms 높다. 확정 Email p95는 0.372초에서 0.438초로 변했으며 두 값 모두 10초 목표 이내다. (E04.json `runs[].statistics.*_p95`) **수준:** 관측 차이는 Observed; Consumer 수가 이 차이를 일으킨 원인이라는 주장은 Hypothesis. 반복·직접 메커니즘 계측이 없어 인과성은 검증되지 않았다.
3. **완료·오류·용량 근거가 제한적이다.** 수락·제공 카운터는 동일하지만 시작/완료/실패/재시도/드롭 수, 큐 적체·회복, CPU·메모리·DB/외부 호출 지표가 없다. 수락 수만으로 최종 처리량이나 병목 원인을 판정할 수 없다. (E04.json `runs[].counters`; 나머지는 제공되지 않음) **수준:** 제공된 카운터는 Observed; 병목 원인은 판단 불가.

## Trade-off

| 관측 항목 | Consumer 2 | Consumer 3 | 해석 범위 |
|---|---:|---:|---|
| 대량 Email p95 | 308.792 s — 목표 초과 | 246.201 s — 목표 충족 | 한 번의 실행에서 62.591 s 낮음 |
| 예매 선점 p95 | 90.641 ms — 목표 충족 | 116.222 ms — 목표 초과 | 한 번의 실행에서 25.581 ms 높음 |
| 확정 Email p95 | 0.372 s — 목표 충족 | 0.438 s — 목표 충족 | 모두 ≤10 s; 반복성은 알 수 없음 |
| 합성 Email 수락/제공 | 40,000/40,000 | 40,000/40,000 | 완료·전달 카운터는 아님 |
| 정합성 위반 카운터 | 0 | 0 | 정의·검사 범위 미제공 |
| 리소스 비용·회복 | 미측정 | 미측정 | Consumer 1개 증가의 비용과 부하 종료 후 backlog 회복 불명 |

## Decision

**`NEEDS_MORE_EVIDENCE` — 이 조건에서 기본 Consumer 수는 정하지 않는다.** Consumer 2와 3은 각각 다른 p95 목표를 놓쳤고 설정별 반복이 없다. 현재 증거는 Consumer 3의 대량 Email p95가 더 낮았다는 실행별 관측은 뒷받침하지만, 안정적인 성능 이득이나 기본값 선택은 뒷받침하지 않는다. 또한 어느 설정도 세 p95 목표를 모두 충족하지 않았다. 이 결론은 제시된 합성 40초 부하 조건에 한정된다.

## Next Steps

- **반복 비교:** 가설은 “Consumer 수 변경의 대량 Email 및 예매 선점 p95 영향이 동일한 조건에서 재현된다”이다. 주 변경 변수는 대량 Consumer 2 대 3으로 유지한다. 같은 버전, 하드웨어·리소스 제한, 데이터, 부하 경로·속도, 워밍업 및 측정 경계를 고정하고 실행 순서를 섞어 설정별 반복을 수행한다. 반복 횟수와 결과 집계 규칙은 실행 전에 정한다. 별도 실행의 p95를 평균해 통합 p95로 부르지 않는다.
- **계측:** 각 실행에서 p95 원시 표본 또는 같은 모집단을 설명하는 분포를 기록하고, 예매 Journey의 시작·완료·실패·드롭, 합성 Email의 제공·시작·완료·실패·재시도, 큐 적체/나이와 부하 종료 후 회복 시간, 리소스 사용량을 수집한다. 합성 Email 수락의 정확한 경계를 명시한다.
- **성공 조건:** 기존 프로젝트 목표인 대량 Email p95 ≤300초, 예매 선점 p95 ≤100ms, 확정 Email p95 ≤10초와 정합성 위반 0건을 기준으로 후보를 평가한다. 반복 결과의 변동과 집계 규칙을 함께 보고해 어느 후보가 이 조건을 재현성 있게 충족하는지 판단한다. 임의의 개선율 목표는 추가하지 않는다.
- **중단 조건:** 사전 정의한 반복 세트가 완료되고 기존 목표 및 정합성 조건에 대한 판정이 가능하면 이 비교를 종료한다. 두 설정 모두 목표 조합을 안정적으로 만족하지 않으면 기본값 결정을 보류하고, 위 계측에서 드러난 미충족 지표의 원인을 좁히는 별도 실험을 설계한다.
