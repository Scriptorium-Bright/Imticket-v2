# E03 독립 성능 리뷰

## Executive Summary

- 목적은 대량 합성 Email 유입 중 예매 확정 Email과 예매 선점 API의 지연을 비교하는 것이다. 두 실행 모두 예매 부하 8 Journey/s × 40초, 합성 Email 1,000건/s × 40초로 기록됐다. ( [E03.md 표](../../inputs/E03.md); [E03.json `/runs/0..1`](../../inputs/E03.json) )
- 실행 A의 확정 Email p95는 261.815초, 실행 B는 0.372초다. 실행 간 관측 차이는 -261.443초(-99.8579%)다. 다만 실행 시점이 다르고 설정도 여러 항목에서 달라, 이 변화만으로 Queue 분리가 원인이라고 판단할 수 없다. (E03.json `/runs/0/statistics/booking_email_p95`, `/runs/1/statistics/booking_email_p95`, `/comparisons`; helper `comparisons[0]`)
- 실행 B의 대량 Email p95는 308.792초로 프로젝트 목표 300초를 8.792초 초과했다. 따라서 B 설정은 기록된 세 지연 목표를 모두 충족하지 못했다. (E03.json `/runs/1/statistics/bulk_email_p95`, `/slos`)
- **결정: NEEDS_MORE_EVIDENCE.** Queue 분리의 인과 효과를 주장하거나 전체 개선안으로 채택하기에는 비교가 통제되지 않았고, B의 대량 Email p95도 목표를 놓쳤다. 확인된 결과는 이 부하 조건에서 B의 확정 Email 요약 p95가 낮고 대량 Email p95는 목표를 넘었다는 데 한정된다.

## Experiment Validity

| 항목 | 관측 및 한계 |
|---|---|
| 부하 | A와 B 모두 8 Journey/s × 40초, 1,000 합성 Email/s × 40초로 기록됐다. 실제 시작·완료 건수, 도착률의 시간별 편차, 드롭·재시도 수는 제공되지 않았다. (E03.md 표; E03.json `/runs/0..1/counters`) |
| 구성 | A는 공유 Queue이며 앱/MySQL 제한이 `not-recorded`다. B는 분리 Queue, 앱 2 vCPU, MySQL 1.25 vCPU, 확정 Consumer 1개, 대량 Consumer 2개다. Queue 구조와 기록된 자원/Consumer 설정이 함께 달라졌다. (E03.json `/runs/0/config`, `/runs/1/config`) |
| 실행 조건 | 두 실행은 서로 다른 시점에 수행됐다. 버전, 호스트·네트워크·부하 생성기, 데이터 분포, 워밍업/캐시, 실행 지속시간 외 부하 구간, 외부 Email 연동, 반복 횟수는 제공되지 않았다. A의 자원 한도도 확인할 수 없다. (E03.md; E03.json `/runs`) |
| 측정 자료 | 원시 요청/이벤트 표본이 아니라 실행별 p95 요약값이다. 헬퍼는 이를 실행 요약 검사로 처리했으며 이벤트 단위 SLI 비율을 계산하지 않았다. E2E 수신 지연이나 개별 Email 경로의 시작·종료 경계도 정의되어 있지 않다. (E03.json `/runs/*/statistics`; helper `slo_checks[*].note`, `limitations`) |
| Queue 표본 | 확정 Queue Ready의 최대 표본은 A 37,913건, B 0건이다. 표본 주기와 전체 구간 포괄성이 없어 이를 실제 시간 최대치로 단정할 수 없다. (E03.md 표; E03.json `/runs/*/statistics/booking_queue_ready_sample_max`) |

헬퍼 진단에서 두 구성은 같지 않았다(`config_equal: false`). 차이로 보고된 키는 `queue_topology`, 앱/MySQL 한도 기록, 두 Consumer 수다. 계산 결과의 방향과 인과는 추론되지 않는다는 진단도 함께 출력됐다. (helper `config_differences[0]`, `comparisons[0].note`)

## SLO Evaluation

헬퍼가 초와 밀리초를 밀리초로 정규화해 판정했다. 아래 관측값은 모두 실행별 p95 요약이며 이벤트 단위 good/total 비율이 아니다. 목표는 프로젝트가 제시한 값이다. (E03.json `/slos`, `/runs/*/statistics`; helper `slo_checks`)

| 지표 | 목표 | 실행 A | 실행 B | 판정 및 근거 |
|---|---:|---:|---:|---|
| 예매 확정 Email p95 | ≤10초 | 261.815초 — **MISS** | 0.372초 — **PASS** | 실행별 요약 p95만 있음. B의 관측값은 목표 이내지만 이벤트 단위 SLI는 산출 불가. |
| 대량 Email p95 | ≤300초 | 미제공 — **NOT EVALUABLE** | 308.792초 — **MISS** | B는 목표보다 8.792초 느림. A의 비교값은 없음. |
| 정상 예매 선점 p95 | ≤100ms | 57.27ms — **PASS** | 90.641ms — **PASS** | 두 실행 모두 요약 p95로는 목표 이내. B에서 A보다 33.371ms(58.2696%) 증가했다. |

**데이터 무결성 불변식:** 누락·중복 Email, 중복 예매, 최종 예약 상태와 같은 검증 결과 또는 목표는 제공되지 않아 평가할 수 없다. 합성 Email 수락 건수만으로는 처리 완료나 실제 수신을 확인할 수 없다.

## Findings

1. **높음 — 확정 Email 지연의 큰 관측 차이는 있으나 원인은 미검증 (Observed).** A 261.815초에서 B 0.372초로 요약 p95가 낮아졌다. 헬퍼의 상대 변화는 -99.8579%다. 하지만 Queue 구조뿐 아니라 B에서 자원 한도와 Consumer 수 기록도 달라졌고, 반복 실행·원시 표본·직접 경로 계측이 없다. 따라서 Queue 분리가 개선을 일으켰다는 주장은 **검증되지 않았다**. (E03.json `/runs/*/statistics/booking_email_p95`, `/runs/*/config`, `/comparisons`; helper `comparisons[0]`, `config_differences[0]`)
2. **높음 — 실행 B에서 대량 Email p95 목표를 놓침 (Observed).** 308.792초는 300초 목표를 8.792초 초과한다. 대량 Email A 값, 처리율, Queue age/대기열 추이, 재시도, Consumer 처리 시간은 없어 초과 원인이 소비자 용량인지 다른 요인인지 확인할 수 없다. (E03.json `/runs/1/statistics/bulk_email_p95`, `/slos`; helper 해당 `slo_checks` 항목)
3. **중간 — 선점 API p95는 B에서 증가했지만 목표 안에 있음 (Observed).** 57.27ms에서 90.641ms로 33.371ms 증가했고, B의 90.641ms는 100ms 목표보다 9.359ms 낮다. 자원 경쟁이 원인이라는 가설은 가능하지만 CPU, DB 대기, 연결 풀, 시계열 또는 트레이스가 없어 검증되지 않았다. (E03.json `/runs/*/statistics/booking_reserve_p95`, `/slos`; helper `comparisons[0]`)
4. **중간 — 확정 Queue Ready 표본은 크게 달랐으나 시간 최대치로 해석할 수 없음 (Observed).** 최대 표본 값은 A 37,913건, B 0건이다. 표본 간격 및 관측 범위가 불명확하므로 큐가 전체 구간 동안 비어 있었다거나 대기 원인이 제거됐다고 결론 내릴 수 없다. (E03.json `/runs/*/statistics/booking_queue_ready_sample_max`; E03.md 표)
5. **중간 — 수락 수는 제공됐지만 최종 처리·전달 결과는 없음 (Observed).** 두 실행에서 합성 Email 40,000건 제안, 40,000건 수락으로 기록됐다. 이는 입력/수락 경계의 수치다. 완료·실패·재시도·드롭 및 실제 수신 여부가 없어 최종 전달 성공률이나 무손실 처리를 뜻하지 않는다. (E03.json `/runs/*/counters`)

## Trade-off

- **개선된 관측값:** B의 예매 확정 Email 요약 p95는 A보다 크게 낮고, 확정 Queue Ready 최대 표본은 37,913에서 0으로 바뀌었다. 서로 다른 실행의 관측 차이이며 인과나 지속성을 입증하지 않는다. (E03.json `/runs/*/statistics`; helper `comparisons[0]`)
- **나빠진 관측값:** 예매 선점 API p95가 57.27ms에서 90.641ms로 증가했다. 아직 제시된 100ms 목표는 통과했다. 대량 Email p95는 B에서 300초 목표를 넘었다. (E03.json `/runs/*/statistics`, `/slos`)
- **자원 및 운영 비용:** B의 앱/MySQL CPU 한도와 Consumer 수는 설정값으로 제공됐지만 실제 사용률, 포화, 비용, 복구 시간은 없다. A의 자원 한도는 기록되지 않아 실행 간 자원 비용 비교는 불가능하다. 별도 Queue와 Consumer 구성의 운영 영향도 측정되지 않았다. (E03.json `/runs/*/config`; E03.md 표)
- **신뢰성 및 데이터 정확성:** 수락 건수 이외에 실패·드롭·재시도·누락·중복 또는 예약 데이터 검증이 없다. 해당 측면의 개선이나 악화를 판단할 수 없다. (E03.json `/runs/*/counters`; `reconciliations` 자료 없음)

## Decision

**NEEDS_MORE_EVIDENCE — 분리 Queue를 전체 해결책으로 채택하는 결정에 한정.** B는 확정 Email p95와 선점 API p95 목표를 통과했으나 대량 Email p95 목표를 놓쳤다. A와 B의 실행 조건이 충분히 통제되지 않았고 원시 표본 및 무결성 결과도 없어 Queue 구조의 효과와 전체 서비스 결과를 확정할 수 없다. 이는 현재 Queue 구조를 지지하거나 반대하는 결정이 아니다. 평가 가능한 것은 제공된 한 쌍의 실행 요약뿐이다.

## Next Steps

1. **Queue 토폴로지 효과를 확인하는 반복 비교.** 가설은 동일한 자원과 총 Consumer 동시성에서 Queue 분리 여부가 예매 확정 Email p95를 바꾼다는 것이다. 주 변경 변수는 토폴로지 하나로 두고, 앱/MySQL 한도, Consumer 총량, 버전, 데이터, 워밍업, 부하 생성 경로와 측정 구간을 맞춰 각 조건을 반복한다. 두 조건에서 8 Journey/s × 40초와 1,000 합성 Email/s × 40초 부하를 재현하되, 제안·시작·완료·실패·재시도·드롭을 따로 기록한다. Email 이벤트의 측정 시작/종료 경계를 먼저 고정하고 원시 지연 표본, Queue ready/age 시계열, Consumer 처리율 및 자원/DB 대기 지표를 함께 수집한다. 성공 조건은 각 유효 반복에서 확정 Email p95 ≤10초, 대량 Email p95 ≤300초, 예매 선점 p95 ≤100ms이며, 채택 판단에는 프로젝트의 무결성 불변식도 명시해 검증해야 한다. 해당 목표가 재현 가능하게 통과하고 추가 요구가 없으면 토폴로지 최적화를 멈춘다. 어느 한 목표가 실패하거나 무결성 기준을 확인할 수 없으면 채택 결정을 보류한다.
2. **대량 Email p95가 반복해서 초과할 경우 Consumer 용량을 분리 검증.** 가설은 B 조건에서 대량 Consumer 처리 용량이 대량 Email 지연의 제한 요인이라는 것이다. 동일한 B 자원 한도·토폴로지·부하를 유지하고 대량 Consumer 수만 한 단계씩 바꾼다. 처리율, Queue age/ready 추이, 실패·재시도·드롭, CPU/DB/연결 풀 대기를 측정하며 확정 Email과 선점 API p95도 함께 확인한다. 성공 조건은 기존 세 지연 목표를 모두 만족하고 사전 정의한 무결성 기준을 지키는 것이다. 그 조건을 만족하는 설정을 찾으면 추가 증설을 멈추고, 실패하면 Consumer 수만으로 결론 내리지 말고 계측된 대기 지점을 다음 실험의 단일 변수로 삼는다.

## 재현 도구 진단

`python3 .../performance_review.py /private/tmp/performance-review-evaluation/inputs/E03.json` 실행은 종료 코드 0으로 완료됐다. 도구는 p95 요약을 원시 표본처럼 취급하지 않았고, 초 값을 밀리초로 정규화했다. 주요 비교값은 확정 Email 261,815ms → 372ms(절대 변화 -261,443ms, -99.8579%), 선점 API 57.27ms → 90.641ms(절대 변화 +33.371ms, +58.2696%)다. 구성 차이 감지 결과 `config_equal: false`; 판정 제약은 실행별 요약값만 제공, 이벤트 단위 SLI 비율 미산출, 설정 차이로 인과를 증명할 수 없음, 누락 자료를 보정하지 않음이다. (입력 E03.json `/comparisons`, `/runs`, `/slos`; 스킬 도구 `performance_review.py` 출력)
