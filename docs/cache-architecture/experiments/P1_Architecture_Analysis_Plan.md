# Phase 1 Plan · 버전별 아키텍처 분석

## 문제와 목표

같은 이름의 V0~V4가 실제 코드에서 어떻게 읽고 쓰는지 검증하고, 성능 숫자와 fault behavior를 잘못 연결하지 않는다. 각 버전별로 데이터 경로, transaction·commit·response 경계, source of truth, cache/worker, 장애 지점, 정합성 제약을 동일한 25개 항목으로 기록한다.

## 가설과 조사 범위

- V0~V2는 seat status DB write를 reservation/payment/expiry transaction에 동기 포함한다.
- V1/V2 Redis는 read projection이며 booking authorization은 DB에서 이뤄진다.
- V3/V4는 ledger write를 동기 커밋하고 물리 seat projection만 미룬다.
- V3/V4 MySQL job row와 seat update/delete는 worker의 DB transaction에 묶인다. Redis intent는 별도 store에서 먼저 기록한다.
- V4의 batch/coalescing이 중간 projection write를 줄이더라도 business rows/DB read/redo와 worker 실패 비용이 늘 수 있다.

## 기술 근거와 통제

- 실제 근거: 현재 저장소 Java 소스, `application.yml`, Compose 설정, Nginx/queue source, Phase 0 및 P1 실행 문서
- 성능 조건은 이미 완료한 1,000 seats / 1,500 user RR/RC×3 data로 고정하고 다시 고르지 않는다.
- 작업 코드가 dirty하므로 `HEAD`만을 소스 기준으로 가정하지 않고 source hash, branch/dirty status, OCI image digest를 기록한다.
- 확인하지 못한 PG, SQL 실행계획, service-level I/O, exception stack은 미확인으로 둔다.

## 완료 기준

- 각 버전이 동일 25-section architecture template을 가진다.
- 읽기/쓰기 흐름이 Mermaid로 구분되고 소스 링크가 있다.
- transaction/response/async projection boundaries가 구분된다.
- 성능 결과, 미측정 fault와 미해결 계측을 분리한다.
- 최종 아키텍처를 미리 선택하지 않는다.
