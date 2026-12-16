# Phase 2 Plan · Fault Model 및 안전한 주입 경계

## 목표

요청한 F01–F13 전부에 대해 버전 적용성, expected safe response, 관측 증거, restore와 reconciliation 기준을 미리 정한다. Seat Redis, Queue Redis, MySQL, Fake PG를 역할별로 구분한다.

## 위험·통제

- 대상은 OCI 전용 `imticket-seat-cache` project만. container ID와 project label을 확인하지 못하면 주입 중단.
- MySQL volume을 삭제하거나 test 외 row를 조작하지 않는다. Redis flush/loss는 seat Redis만 대상으로 하고 Queue Redis는 별도 시나리오.
- 모든 fault 전/후 reservation, payment order/attempt, seat status/link, projection job, PG simulator record를 저장한다.
- DB commit, cache update, HTTP response, worker projection/commit 경계를 구분한다. 시간 추정만으로 작업 경계 주입을 성공 처리하지 않는다.

## 설계 선택

적용성과 예상 검증은 [fault-model.md](../fault-model.md)에 고정했다. 초기 실행은 한 종류의 장애만 주입하고, 정상 요청/장애 중/복구 구간을 같은 workload에서 분리한다. 오류를 고쳐 실험 결과를 대체하지 않는다.

## 완료 조건

- 모든 F ID에 V0~V4 applies/N/A와 이유가 있다.
- 테스트가 불가능하면 blocker와 재현 명령을 남긴다.
- 각 가능한 high-risk case는 3회 반복 계획을 둔다.
- 기존 V4 RR worker 오류 stack 누락을 별도 조사 항목에 포함한다.
