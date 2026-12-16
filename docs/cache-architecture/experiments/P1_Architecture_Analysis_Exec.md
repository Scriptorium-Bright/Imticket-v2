# Phase 1 Exec · 버전별 아키텍처 분석

## 결과

V0~V4 공통 25-section 분석 문서를 작성했다: [`versions/README.md`](../versions/README.md). 각 문서에서 실제 Java 경로와 Phase 0 시스템 분석을 연결했다.

## 확인한 데이터 경로

- Read: `SeatController` → `SeatMapCache.findSeatMap` → V0 MySQL / V1–V4 seat Redis+fallback → V3/V4 DB ledger overlay → 응답
- Reserve: `ReservationBookingService` idempotency claim → `ReservationCreationService.create`에서 claim 및 seat row를 잠금 → 기존 mode는 MySQL physical status update, write-back mode는 Redis display intent + DB projection job → 예약 및 link 저장 → DB commit → response
- Payment: `PaymentVerificationService`가 gateway 결과를 검증한 뒤 `PaymentCompletionService.complete`가 reservation/seat/order/attempt/Outbox를 DB transaction에서 처리
- Expiry: scheduler/service가 만료 후보를 재검사하고 `ReservationExpiryTransition`에서 reservation/seat release/Outbox를 반영
- Projection: V3는 worker batch 1, V4는 최대 batch 32; worker가 job/seat 잠금, 현재 ledger 조회, status UPDATE와 job delete를 transaction 안에서 실행
- Queue: Queue Redis는 seat Redis와 별도 service/volume; queue gate가 route 접근을 제한한다.

## 핵심 정합성 분석

- V0~V2는 seat status와 reservation/payment 변화를 DB transaction에 동기 반영한다.
- V3/V4 선점 권한은 seat physical status 대신 active reservation ledger를 조회하는 코드 경로에서 검증된다. 따라서 stale physical projection이 최종 예약 권한을 주면 안 된다.
- V3/V4 `SeatWriteBack.enqueue`는 Redis 2초 표시 intent를 `seat_projection_job`보다 먼저 기록한다. Redis와 MySQL은 atomic이 아니므로 rollback 또는 crash 시 잠시 stale display가 가능한 경계다.
- worker는 DB commit 뒤 job row가 사라지고 physical projection이 함께 반영되는 설계다. RR에서 측정한 V4 batch failure는 stack trace를 저장하지 않아 예외 종류를 특정할 수 없다.
- PG 승인 결과의 불확실성에 대한 자동 reconciliation/실제 refund는 운영 경로에서 충분히 증명하지 못했다. Fake PG는 외부 시스템 원장 역할을 fault harness에서 별도로 보존해야 한다.

## OCI 환경 관측

2026-12-15 preflight에서 실행 중인 10개 container는 모두 `imticket-seat-cache` label이었다. Host 4 vCPU, 24,555,976 kB memory, aarch64. MySQL 8.4.13, global RR / app sessions RC, session lock wait 3s, global 50s. Seat Redis는 128 MiB allkeys-lru, AOF와 RDB schedule 없음; Queue Redis는 AOF everysec와 RDB schedule을 사용한다. 세부값은 [실험 환경 snapshot](../experiment-environment.md)에 기록했다.

## 한계와 남은 항목

- 현재 P1 실행 metadata의 OCI image digest는 확보했으나 모든 mode의 source tree/image provenance를 single reproducible commit으로 고정하지 못했다.
- V4 RR worker batch failure 원인은 미확인이다. app container를 recreate하기 전에 error stack capture가 필요하다.
- actual PG callback/HTTP response loss, multi-app worker concurrency, network partition은 수행하지 않았다.
- disk I/O는 OCI shared host 기준이고 MySQL/Redis로 귀속하지 못한다.

## Gate

Phase 1 분석 문서 작성 완료. Fault test 시작 전 V4 RR worker 예외를 재현·로깅하고, 각 run의 source/image hash를 보강한다. 최종 선정은 보류한다.
