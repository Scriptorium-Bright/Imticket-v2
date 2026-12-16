# Phase 2 Exec · Fault Model 및 주입 경계

## 결과

F01–F13과 Queue Redis 별도 F01-Q를 [`fault-model.md`](../fault-model.md)에 표로 정리했다. V0~V4 적용 여부를 캐시·worker 구성에 따라 나눴다. 표는 예상/적용성이지 실행 결과가 아니다.

## 확인된 fault boundary

- seat Redis와 Queue Redis는 전용 service/volume이 각각 다르다.
- reservation main TX와 idempotency claim `REQUIRES_NEW`는 서로 다른 commit 경계다.
- V1/V2 cache invalidation/write-through는 DB after-commit callback이다.
- V3/V4 Redis intent는 DB job/reservation transaction 전에 실행된다.
- V3/V4 worker는 seat status update와 projection job deletion을 같은 DB transaction에 둔다. 별도 broker ACK는 없다.
- PostgreSQL이 아닌 MySQL의 DB outage/restart만 본 프로젝트에서 관리한다. Outbox/RabbitMQ는 seat projection worker와 별도 업무 부수 경로다.

## 환경 gate

2026-12-15 preflight에서 container 10개 전부 전용 Compose project인 것을 확인했다. App은 V4/RC, pending projection jobs 0, app DB session 6개 모두 RC와 lock wait 3초였다. Redis persistence는 Queue Redis와 seat Redis가 서로 다르다. 이 값과 volume 정보를 [환경 snapshot](../experiment-environment.md)에 저장했다.

## 한계

- F02 response 전 crash, F05/F06 worker commit ACK window와 F10 PG approval boundary는 현 서비스에 직접 제어 가능한 fault hook이 아직 없다.
- MySQL/Redis/host settings가 재기동·재생성 시 바뀔 수 있으므로 각 cell에서 preflight를 반복해야 한다.
- V4 RR의 batch failure 예외 원인이 미확인이라 RR worker failure는 별도 diagnostic gate다.

## Gate

Fault matrix와 OCI isolation preflight가 완료됐다. 실제 주입은 Phase 3 plan대로 전용 service만 대상으로 시작한다. 현재까지 이 Exec 시점 fault injection은 수행하지 않았다.
