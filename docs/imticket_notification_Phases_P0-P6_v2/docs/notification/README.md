# imticket-v2 알림 시스템 — Phase별 실행 문서

> 문서 버전: 2.0 / 2026-12-02 · 대상: `Scriptorium-Bright/Imticket-v2`의 `develop` 브랜치
>
> Phase 계획과 실제 실행은 각 Exec에서 확인합니다. 이후 모든 Phase의 성능·정합성 판정은 [공통 SLO](../../../SLO.md)와 [SLI 정의](../../../SLI.md)를 따릅니다.

전체 코드 walkthrough를 준비한다면 [대기열·알림 코드 해부 가이드](../../../대기열_알림_코드_해부.md)를 먼저 읽고, 실제 변경·장애·수치 근거는 아래 Phase EXEC와 결과 원본에서 확인하세요. 가이드는 최신 코드의 책임 경계와 리뷰에서 확인한 잔여 위험을 설명하며, 당시의 원본 기록을 대체하지 않습니다.

## 구조

```text
docs/notification/
  README.md                 # 전체 순서 및 사용법
  P0.md ... P6.md           # 각 Phase별 완결형 계획, 시퀀스, 구현, 실험, 학습, Gate
  P0_Exec.md ... P6_Exec.md # 실제 구현·실험 과정의 누적 기록(최초에는 미수행)
  scripts/phase_docs.py     # 실행 기록 시작/추가/검사 CLI
AGENTS.md                   # 저장소 루트에 병합하거나 추가: 코딩 에이전트 작업 규칙
```

## 전체 흐름

| 순서 | Phase 계획 | 핵심 | 실행 기록 |
|---|---|---|---|
| 1 | [P0.md](P0.md) | RabbitMQ 도입, 예매 확정 → Email | [P0_Exec.md](P0_Exec.md) |
| 2 | [P1.md](P1.md) | Email 대량 발행·소비, Queue 적체 및 처리량 | [P1_Exec.md](P1_Exec.md) |
| 3 | [P2.md](P2.md) | 예매와 Email 부하 병렬, 자원 경합 | [P2_Exec.md](P2_Exec.md) |
| 4 | [P3.md](P3.md) | Publisher 장애, 메시지 누락·중복, Outbox 판단 | [P3_Exec.md](P3_Exec.md) |
| 5 | [P4.md](P4.md) | Consumer 장애, 재시도, 외부 발송 결과 불확실성 | [P4_Exec.md](P4_Exec.md) |
| 6 | [P5.md](P5.md) | SMS 채널 + 3종 인앱/좌석/오픈 예약 기능 | [P5_Exec.md](P5_Exec.md) |
| 7 | [P6.md](P6.md) | 최종 회귀·비교·정리·프로젝트 종료 | [P6_Exec.md](P6_Exec.md) |

**선행 조건:** 기존 3000VU 병목 진단·대기열·Nginx 유입 제한과 알림 실험은 범위를 분리합니다. 알림 P2에서 사용할 **안정적인 예매 기준 부하**를 미리 정리합니다. 3000VU 통과를 필수 전제로 설정하지 않습니다.

## 문서를 읽고 작업하는 방법

1. 진행할 `Px.md`에서 **이번에 만들 것 → 데이터 흐름 → 구현 순서 → TC → 측정 → 완료 조건**을 읽습니다.
2. `학습/이해 로드맵`의 코드 및 공식 문서를 순서대로 읽습니다. 이해 확인 질문에 답할 수 있는지 점검합니다.
3. **시작 기록**: `python3 docs/notification/scripts/phase_docs.py start P0` (번호는 현재 Phase로 변경).
4. 실제 코드 한 단위를 구현/검증할 때마다 `Px_Exec.md`에 자동 기록합니다. **코딩 에이전트가 `AGENTS.md` 규칙을 따라 도구를 호출하도록 구성**합니다.
5. 실행 명령, 실측 수치, 에러 로그, Git commit/hash 및 결과 파일 경로를 기록합니다. **실행하지 않은 결과는 작성하지 않습니다.**
6. 종료 전에 `python3 docs/notification/scripts/phase_docs.py check P0`로 누락을 검사하고 Gate를 판정합니다.

### 코딩 에이전트에 줄 작업 요청 예시

> `docs/notification/P0.md`에 따라 P0를 구현해 주세요. 프로젝트 루트의 `AGENTS.md`를 준수하고, 작업을 시작하면서 `P0_Exec.md`를 초기화한 뒤 변경 단위마다 실제 구현 코드·동작 흐름·코드 읽기 순서·설계 판단·실행 테스트 및 결과를 누적 기록하세요. Phase Gate 미달이면 완료라고 쓰지 말고 남은 항목을 기록하세요.

**자동 기록의 정확한 의미:** `phase_docs.py`는 파일 생성/항목 추가/누락 검사까지 자동화합니다. 코드 변경의 목적·검증 결과·수치는 구현을 수행하는 코딩 에이전트가 실제 실행 결과를 확인해 스크립트에 전달해야 합니다. 단순 명령 실행만으로 테스트 내용이나 설계 판단이 저절로 생성되지는 않습니다.

## 구현 기준 코드 (2026-12-02 확인)

- `PaymentCompletionService.complete(...)`: 예약·결제·좌석 상태 전이 및 `PaymentVerificationResponse` 생성, `@Transactional`.
- 기존 적용된 주문은 조기 반환하므로 예매 확정 이벤트는 **새 `PENDING_PAYMENT → CONFIRMED` 상태 전이**에서만 생성.
- `ReservationExpirationService.expire(...)`: 만료 예약 및 좌석 반환, `@Transactional`.
- `Member`는 `username`, `passwordHash`, `role`만 보유. Email/전화번호 및 검증/동의 모델은 새로 설계.
- `PerformanceTime.startsAt`은 공연 시작 시각. 판매 시작 `saleOpensAt`과 구분.
- 이미 있는 도구: `docker-compose.yml`, Prometheus/Grafana, k6 스크립트, JFR/async-profiler.

관련 코드: https://github.com/Scriptorium-Bright/Imticket-v2/tree/develop

## 작업 중 항상 유지할 원칙

- 기존 API 응답 형식, 예매 멱등성·락·트랜잭션을 유지합니다. 외부 Email/SMS 호출을 예매 트랜잭션 안에서 실행하지 않습니다.
- RabbitMQ Publisher Confirm / Consumer Ack / 외부 제공자 수락 / 최종 전달은 서로 구분합니다.
- DB COMMIT 후 발행 전 크래시 위험은 P3에서 재현합니다. 그 전까지 신뢰성 100%를 주장하지 않습니다.
- 외부 서비스 대량 실발송 금지: 성능·장애 시험은 Fake Gateway, SMTP 연동 검증은 Mailpit, 실제 발송은 본인 수신처 소량만.
- 테스트 수치, 시간, 실행 환경, 부하 주입 속도와 총량, 메트릭 스냅샷을 함께 남깁니다.
- 정해둔 해결책을 시험 결과 없이 적용하지 않습니다. 특히 Outbox/Redis/별도 Worker 서버 분리는 관측한 문제와 요구사항으로 정합니다.

## 공식 참고 문서

- [RabbitMQ Consumer Acknowledgements / Publisher Confirms](https://www.rabbitmq.com/docs/confirms)
- [RabbitMQ Publisher Confirms](https://www.rabbitmq.com/docs/publishers)
- [RabbitMQ Dead Letter Exchanges](https://www.rabbitmq.com/docs/dlx)
- [RabbitMQ Prometheus](https://www.rabbitmq.com/docs/prometheus)
- [Spring AMQP Reference](https://docs.spring.io/spring-amqp/reference/)
- [리디 Transactional Outbox 사례](https://ridicorp.com/story/transactional-outbox-pattern-ridi/)

> 외부 사례와 공식 문서는 설계 참고 자료입니다. imticket-v2의 장애/성능을 실제로 측정했다는 뜻은 아닙니다.
