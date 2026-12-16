# 방법론과 검증 절차

## 범위

V0~V4의 실제 구현, 성능 재측정, fault injection, 데이터 대사와 recovery를 하나의 추적 가능한 실험으로 묶는다. 정상 성능 결과는 [기존 재측정](../seat-cache/P1_Rerun_1000_1500_Comparison.md)으로 고정하고 장애 실행과 섞지 않는다. 기능 구현을 수정해 결과를 사후 개선하지 않는다. 필요한 계측·fault hook은 기본 비활성인 별도 실험 변경으로 분리하고 변경 전후 source hash를 남긴다.

## 선행 코드 분석

Phase 0의 실제 코드·설정 분석은 기존 [시스템 흐름](../seat-cache/system.md), [전략과 불변식](../seat-cache/strategy.md), [복구 계획](../seat-cache/recovery.md)에 있다. 이번 Phase 1에서는 이를 V0~V4별로 분리해 [버전 아키텍처 문서](versions/)로 만들고 현재 소스의 줄 경로와 transaction/ACK 경계를 다시 확인한다.

현재 확인한 핵심 구조:

- 좌석 예약·결제·만료 원장은 MySQL transaction이다. `SeatWriteBack`은 V3/V4에서 결제 승인·예약 상태를 Redis만으로 확정하지 않는다.
- V0~V2는 물리 `seat.seat_status`를 업무 transaction에서 동기 변경한다. V3/V4는 예약 및 `seat_projection_job`을 동기 커밋한 뒤 worker가 물리 좌석 상태를 projection 한다.
- V1/V2 Redis 데이터는 조회 projection이다. V3/V4의 Redis intent는 2초짜리 표시 힌트다. 실제 선점 권한은 DB의 active reservation ledger를 검사한다.
- V3/V4 worker는 job row와 관련 seat row를 잠근 뒤 현재 DB ledger를 읽고 좌석 상태를 반영하며 같은 DB transaction에서 job을 삭제한다. V4는 batch 상한 32에서 seat ID를 중복 제거한다.
- V3/V4 `enqueue`는 DB job을 저장하기 전에 Redis 표시 intent를 기록한다. intent는 DB transaction과 atomic하지 않고 TTL 후 만료되므로 rollback/성공 전 crash 경계에서 지도 상태가 잠시 어긋날 수 있다.

세부 검토와 시퀀스는 각 버전 문서에서 추적한다.

## 불변식 ID

| ID | 허용 조건 |
|---|---|
| I01 | 하나의 seat ID는 동시에 둘 이상의 active reservation에 연결되지 않는다. 좌석 중복 초과판매는 0건이다. |
| I02 | CONFIRMED 예약은 APPLIED 결제 또는 외부 PG와 연결된 추적 가능한 복구 상태에 대응한다. 늦은 승인은 자동 확정하지 않고 만료·환불 경로를 따른다. |
| I03 | 사용자에게 확정 성공을 보낸 예약은 복구 후에도 원장에 남는다. 예약·결제·Outbox 트랜잭션 경계별로 대사한다. |
| I04 | 동일 idempotency key와 동일 요청의 재실행은 중복 예약·결제를 만들지 않는다. 요청 내용이 다르면 기존 계약에 따라 거절한다. |
| I05 | 만료된 hold는 확정되지 않는다. 미결제 좌석의 반환은 해당 예약과 좌석 잠금 및 만료 transition 안에서 이뤄진다. |
| I06 | V3/V4 물리 좌석 projection은 active reservation ledger와 일치한다. pending job commit은 변경 의도를 보존하고 projection 반영과 job 삭제는 원자적으로 진행한다. |
| I07 | stale cache 또는 오래된 worker 작업은 예약 권한을 부여하거나 최신 상태를 거꾸로 덮지 못한다. 조회 불일치와 업무 원장 손상을 구분한다. |
| I08 | 장애 복구 완료 후 Redis 표시값, DB 물리 projection, reservation/payment ledger 사이의 불일치가 정의한 범위 안에 수렴한다. 복구 불능 상태는 fail-closed 한다. |

## Phase gate

### Phase 1 — 아키텍처 분석

버전별 read/write path, DB transaction 경계, 성공 응답 시점, 캐시 수정 시점, source of truth, 잠재 SPOF, 기존 성능 결과 및 관련 코드를 기록한다. 사용자 prompt의 공통 25개 문서 항목을 각 문서에서 같은 순서로 사용한다.

### Phase 2 — 적용성 및 장애 설계

[fault-model.md](fault-model.md)의 모든 ID에 적용 여부와 예상 결과를 고정한다. 구조에 없는 구성요소는 `N/A`와 근거를 쓴다. Redis cache 장애와 별도 Queue Redis 장애를 섞지 않는다. 코드 경계 hook이 없는 시나리오는 시간 추정으로 성공을 주장하지 않는다.

### Phase 3 — 장애 주입

각 유효 run은 fixture와 starting state 검증 → warm-up → 정상 baseline sample → 장애 주입 → 제한된 장애 지속 → 장애 해제 → recovery 관찰 → DB/Redis/PG reconciliation → fixture cleanup 순서다. 독립 반복 최소 3회가 목표다. 위험한 데이터 삭제는 fixture ID와 전용 volume 확인 없이 실행하지 않는다.

작업 경계 실험은 DB commit 전/후, 캐시 수정 전/후, 응답 반환 전/후, worker DB commit과 재전달 ACK 사이를 가능한 한 별도 케이스로 분리한다. 명시적인 test hook이 없으면 관측 가능한 다른 경계만 실행하고 미실행 경계를 적는다.

### Phase 4 — 복구

같은 논리적 장애 상태를 기준으로 R1 log replay, R2 DB ledger rebuild, R3 selective recovery, R4 fail-closed 절차를 비교한다. 복구 순서는 기존 worker epoch/fence 차단 → PG·DB 대사 → 복구 대상 범위 확정 → 캐시 재구축 → 불변식 검증 → 제한적·전체 서비스 재개다.

### Phase 5~8 — 기록과 결정

실패한 run, stack trace, 미수집 지표, 원자료, 실행 설정을 보존한다. 점수와 Pareto는 [고정 기준](evaluation-criteria.md)에 따라 산출한다. hard gate가 미검증인 아키텍처에는 합격 점수를 부여하지 않는다. 최종 선택과 배제 이유는 ADR에 기록한다.

## 실행 반복과 무효 기준

각 시나리오의 반복은 새로운 fixture ID와 신규 run directory를 쓴다. 미리 정한 3회 중 다음이면 해당 반복을 유효 성능 표본으로 세지 않고 fault 결과는 실패/환경 오류로 분류한다.

- 초기 상태 대사 실패, 부하 입력 미완료 또는 watchdog 중단
- 장애 주입 명령의 대상이 전용 container인지 확인할 수 없음
- 프로세스/네트워크 장애가 실제로 주입됐다는 로그나 timestamp가 없음
- 장애 해제 후 DB·캐시·PG 원장 데이터가 대사되지 않음
- fixture 외 데이터가 영향을 받았거나 원자료 저장이 누락됨

무효는 삭제가 아니다. command output, 원인과 새 시도를 같은 scenario 기록에 남긴다.
