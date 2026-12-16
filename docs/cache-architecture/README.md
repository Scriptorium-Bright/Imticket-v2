# 캐시 아키텍처 V0~V4 장애 내성 검증

## 현재 상태

V0~V4의 성능 비교를 1,000석·1,500명 조건에서 RR/RC 각각 3회 완료했다. 재측정 결과는 [성능 비교 문서](../seat-cache/P1_Rerun_1000_1500_Comparison.md)와 각 [버전 Exec](../seat-cache/README.md)에 있다. 이는 정상 부하 측정이며 장애 내성 검증이 아니다.

본 문서는 그 뒤의 데이터 정합성, 장애 내성, 복구 가능성 및 최종 선정 기록이다. 최종 전략은 아직 선택하지 않았다. V4 RR 정상 부하에서 worker batch 실패 counter가 반복 증가했고, 추가 3회 진단에서 MySQL deadlock(1213)이 재현됐다. 예약 transaction과 projection worker가 같은 seat row를 반대 순서로 잠그는 cycle이 확인됐다. F01/F01-Q/F02/F03/F04/F05/F06/F07/F08/F09/F10/F11/F12/F13의 제한 실험은 각 문서에 기록했다. F08 MySQL 100ms/64 GET cell은 V0–V4 RC 각 3회 완료했다. 이어진 1000ms/200 GET stress에서는 V0의 Hikari acquisition timeout과 V3/V4의 60초 client read timeout이 각 3회 재현됐고, V1/V2는 200/200 valid read를 반환했다. 모든 stress run은 DB seat/job 상태와 qdisc 복구 gate를 통과했고 delay 제거 후 200/200 회복했다. V2 single-request booking-write delay probe도 RC에서 100ms와 1000ms 각 3회 완료했으며, 6/6 DB/idempotency/seat/map reconciliation이 통과했다. 1000ms 셀은 13.05–14.14초가 걸려 동시성이나 workload capacity는 아직 확인하지 못했다. F10은 durable test provider 기반 app pre-response SIGKILL/reconciliation을 V0–V4 RC 각 3/3 통과했지만 real PG 동작과 승인 응답 수신 후 DB commit 전 crash는 미검증이다. F11은 callback Lua 권한 실패 뒤의 stale map, DB 예약 차단, 20초 TTL 수렴을 V1–V4 12/12 확인했다. F12는 만료→재선점→확정 후 중복 ID-only job 재생을 V3/V4 6/6 확인했다. 두 시험 모두 제한 fixture다. F05/F12 상태 payload 순서, multi-instance stale fill, 동시 worker 및 durable-storage recovery는 남아 있다. F13 eviction/write rejection은 30석 fixture에서만 확인했다.

## 읽는 순서

1. [방법론](methodology.md)에서 범위, phase gate, 보존 규칙을 확인한다.
2. [실험 환경](experiment-environment.md)에서 OCI 격리와 통제할 설정을 확인한다.
3. [버전별 아키텍처](versions/README.md)에서 실제 코드 경로·트랜잭션·source of truth를 확인한다.
4. [장애 모델](fault-model.md)에서 적용 가능성, N/A, 실험 경계를 확인한다.
5. [평가 기준](evaluation-criteria.md)에서 hard gate, 가중치, 민감도 분석 방식을 확인한다.
6. [실험 기록](experiments/)에서 실제 fault injection과 원자료를 대조한다.
7. [비교 문서](comparison/)와 [ADR](adr/)에서 최종 판단과 남은 위험을 확인한다.

## Phase 진행 현황

| Phase | 상태 | 산출물 / 남은 gate |
|---|---|---|
| 1. 버전 아키텍처 분석 | 완료 | `versions/v0`~`v4`; source path, commit boundary, performance link. 자세한 분석은 [P1 Exec](experiments/P1_Architecture_Analysis_Exec.md) |
| 2. 장애 시나리오 설계 | 완료 | [장애 모델](fault-model.md), [P2 Exec](experiments/P2_Fault_Model_Exec.md); 적용성·safe reaction 고정 |
| 3. 장애 주입 | 진행 중 | [P3 Plan](experiments/P3_Fault_Injection_Plan.md), [P3 Exec](experiments/P3_Fault_Injection_Exec.md); F08 stress, F10 bounded provider reconciliation, F11 callback failure, F12 ID-only delayed replay, V2 single-request booking-write delay 완료. F05/F12 payload order/concurrent worker, F10 response-received/DB-commit boundary와 real PG, durable-storage 및 sustained booking stress는 남음 |
| 4. 복구 비교 | 부분 수행 | F01/F09 seat Redis DB rebuild, F01-Q queue Redis process recovery, F02 response replay, F03/F04 DB-job replay, F05 rollback/retry, F07 MySQL process restart 확인; R1–R4 전체 절차와 durable storage loss는 미완료 |
| 5. 버전별 결과 문서 | 부분 완료 | 각 버전 fault-tolerance와 공통 비교에 100ms/64 및 1000ms/200 F08 결과 반영; 다른 fault cell과 hard gate는 남음 |
| 6. 종합 평가 | 판정 보류 | [평가 기준](evaluation-criteria.md), [quality evaluation](comparison/quality-attribute-evaluation.md), [sensitivity](comparison/sensitivity-analysis.md), [Pareto](comparison/pareto-analysis.md); hard gate와 자원 귀속 증거 부족으로 점수 산출 불가 |
| 7. 최종 선택 | 보류 | [최종 권고](comparison/final-recommendation.md); 필수 무결성 gate 검증 전 아키텍처 선정 불가 |
| 8. ADR | Hold | [ADR](adr/cache-architecture-selection.md)에 현재 결정과 재검토 조건 기록 |

## 산출물

- `versions/v0/architecture.md`~`versions/v4/architecture.md`: 버전별 아키텍처, sequence diagram, 기존 성능 결과, 적용 장애
- `experiments/`: Plan/Exec, 자동화 스크립트, 환경 설정, raw/processed 결과, 검증 SQL
- [`comparison/performance-comparison.md`](comparison/performance-comparison.md): V0~V4 재측정 성능 결과
- `comparison/`: 정합성, 내성, 복구, 자원, quality evaluation, 민감도, Pareto, 최종 권고
- `adr/cache-architecture-selection.md`: 최종 결정. 필수 gate가 검증되지 않으면 `Proposed` 또는 `Hold` 상태 유지

모든 실험은 OCI의 전용 `imticket-seat-cache` Compose 프로젝트에서만 수행한다. 운영 데이터, 다른 Compose 프로젝트, 기존 raw 결과를 fault injection 대상으로 삼지 않는다. 원인을 모르는 실패도 그대로 기록하고, 계측이 부족해 판정할 수 없으면 `Unverified`로 남긴다.
