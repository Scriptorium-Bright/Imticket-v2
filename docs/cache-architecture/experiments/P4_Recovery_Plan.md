# Phase 4 Plan · Recovery 비교

## 목표와 통제

같은 failure window와 복구 시작 snapshot을 R1 log/replay, R2 DB-based rebuild, R3 selective recovery, R4 fail-closed 순서로 비교한다. 예약·결제 원장은 모든 후보에서 MySQL 동기 기록으로 보호한다. Redis persistence profile과 worker state는 scenario에 맞게 고정한다.

## 복구 후보와 완료 조건

| 후보 | 적용 전제 | 주요 측정 |
|---|---|---|
| R1 Log-based replay | 실제 durable job/change record가 있어야 함. V3/V4 Redis intent만으로 업무 원장을 복구하지 않음 | replay count, idempotent repeats, order correctness, backlog drain, duplicates |
| R2 DB ledger rebuild | DB 원장·예약 좌석 링크·결제 상태가 읽을 수 있고 일관됨 | rebuild duration, recovered seats/map, DB load, recovery throughput |
| R3 Selective | affected performance/seat을 식별하고 격리할 수 있음 | 제한 범위, 정상 범위 성공률, false block, cross-seat consistency |
| R4 Fail-closed | 결과·epoch·PG 승인 상태가 불명확하거나 reconciliation이 실패함 | safe admission stop, held seats, unresolved payments, validated reopen time |

## 필수 절차

영향 범위의 신규 예약 차단 → 진행 작업/PG 상태 조회 → ledger 대사 → stale worker fencing → 데이터 복원/선별 정리 → cache rebuild → I01–I08 verification → 재개. Conflicted PG outcome이나 confirmed booking 연관 좌석을 자동 초기화하지 않는다.

## 완료 기준

각 시나리오에서 실제 RPO, detection, RTO, reconciliation time, lost/duplicated work, payment state, mismatch count와 partial availability를 시간과 함께 남긴다. 세 번 반복 전까지 중앙값으로 pass를 선언하지 않는다. 기존 SLO가 없으면 절대 RTO 합격은 주장하지 않고 관측값과 상대 비교만 보고한다.
