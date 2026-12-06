# P0_Exec — 구현·실험 누적 기록

> 근거: [P0.md](P0.md) · 상태: **완료** · 모든 측정값은 실제 실행 후에만 기입
> 이 문서는 누적 기록입니다. 실패 기록과 이전 결정을 덮어쓰지 않습니다.

## 빠른 읽기

1. [P0.md](P0.md)의 목적·시퀀스·TC·Gate를 먼저 읽습니다.
2. 아래 작업 기록을 시간순으로 읽습니다. **결정 이유 → 변경 코드 → 실행 증거 → 결론** 순서입니다.
3. 마지막 `Phase 판정`과 미완료 항목을 확인합니다.

## 검증 현황 (실행 후 상태 갱신)

- [x] `P0-T01` — HTTP 200/CONFIRMED, RabbitMQ와 Mailpit SMTP까지 실제 E2E 통과.
- [x] `P0-T02` — 동일 결제 10회 재검증 시 이벤트 추가 발행 0건.
- [x] `P0-T03` — 만료 예약은 EXPIRED/REFUND_PENDING 유지, 확정 이벤트 0건.
- [x] `P0-T04` — 3000ms Fake Gateway 지연 조건에서 verify HTTP 42ms, 발송은 후속 ACCEPTED.
- [x] `P0-T05` — unroutable route에서 Publisher Confirm ACK와 Return 312를 분리 확인.
- [x] `P0-T06` — Mailpit에서 수신자·제목·예매번호 본문 확인.
- [x] `P0-T07` — `./gradlew test --rerun-tasks` 성공; 14 tests, failures/errors 0, skipped 4.

## 작업 기록

### [START] 2026-12-05 00:26:45 KST

- 계획 읽기: [P0.md](P0.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 00:27:28 KST] 착수 조사 및 구현 경계 확인

- **문제·요구사항 및 판단 이유:** P0 정상 경로는 PaymentCompletionService의 새 PENDING_PAYMENT→CONFIRMED 전이에서만 이벤트를 만들고, 기존 APPLIED 재검증 및 만료·환불 경로는 발행하지 않아야 한다. 현재 트랜잭션/결제 응답 경계를 먼저 확인하고 그 경계를 유지한다.
- **실제 변경 파일·코드·설정:** 실행 기록만 시작함. 확인 파일: src/main/java/org/example/ticket/payment/service/PaymentVerificationService.java, PaymentCompletionService.java, docker-compose.yml, build.gradle. 알림 코드·의존성은 아직 없음.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** PaymentVerificationService.verify가 PaymentCompletionService.complete를 호출하며 complete는 @Transactional이다. COMMIT 성공 이후에만 MQ publish할 수 있도록 AFTER_COMMIT 경계를 설계할 예정이며, HTTP 응답 형식은 유지한다.
- **코드 읽기/이해 순서:** PaymentVerificationService → PaymentCompletionService → Reservation/PaymentOrder 전이 → Rabbit publisher/listener → Consumer/Gateway → 통합 테스트 순으로 읽는다.
- **검증 명령·조건:** 초기 코드·구성 읽기만 수행. Docker daemon 연결 확인은 실패(현재 desktop-linux socket 미실행), Phase 구현/TC는 미실행.
- **실행 결과·관측·해석:** 이벤트/AMQP/Mailpit 구성은 아직 없다. Docker Desktop 앱은 설치돼 있으나 daemon에 연결되지 않아 Compose 실행 검증은 아직 막혀 있다.
- **증거(로그·run_id·커밋·메트릭):** docs/imticket_notification_Phases_P0-P6_v2/docs/notification/P0.md §§1,3,5; PaymentCompletionService.complete; docker-compose.yml services
- **남은 위험·다음 단계:** Docker Desktop을 기동할 수 있는지 확인한다. 이어 P0의 경로·발송기록·E2E를 구현하고 의미 있는 변경 및 검증 직후 이 기록에 누적한다.

### [2026-12-05 00:31:51 KST] 테스트 런타임 조사

- **문제·요구사항 및 판단 이유:** P0 Gate requires RabbitMQ and Mailpit Compose verification. Local Docker Desktop app cannot launch and no local Lima VM exists; the already used OCI test host has Docker 29.10.0. Use an isolated notification test stack there rather than changing its currently running reservation app.
- **실제 변경 파일·코드·설정:** No runtime or application files changed. Checked local docker context/daemon, Docker Desktop launch, Lima instances, and remote docker ps/system df.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** The remote test host can run RabbitMQ/Mailpit beside the existing app, but P0 verification should use a separate app/test database container so the active reservation stack and its data are not modified.
- **코드 읽기/이해 순서:** docker-compose.yml services and network → app container DB/health config → isolated P0 compose stack.
- **검증 명령·조건:** docker version locally failed because desktop-linux socket is absent; `open /Applications/Docker.app` failed with missing executable. `ssh imticket docker version` returned 29.10.0; remote existing containers and volume usage inspected.
- **실행 결과·관측·해석:** Local Compose tests remain unavailable. Remote Docker is available with the existing test stack up; no remote container was created or changed in this inspection.
- **증거(로그·run_id·커밋·메트릭):** docker context ls; local open failure -10827; remote `docker ps` and `docker system df` output in this turn.
- **남은 위험·다음 단계:** Implement P0 RabbitMQ/Email code and an isolated compose setup; verify dependency downloads and available remote resource headroom before starting containers.

### [2026-12-05 00:35:17 KST] P0 예매 확정 이벤트와 Email 수직 경로 구현

- **문제·요구사항 및 판단 이유:** P0 요구대로 신규 결제 확인으로 예약이 새로 CONFIRMED될 때만 알림을 추가한다. 기존 결제 HTTP 응답과 예약/좌석/결제 트랜잭션은 유지하고, 외부 SMTP는 COMMIT 후 별도 Executor/Consumer에서 실행한다.
- **실제 변경 파일·코드·설정:** build.gradle; docker-compose.yml; src/main/resources/application.yml; src/test/resources/application-test.yml; monitoring/prometheus/prometheus.yml; src/main/java/org/example/ticket/payment/service/PaymentCompletionService.java; src/main/java/org/example/ticket/notification/** (event, config, publisher, consumer, gateway, domain, repository, service).
- **어떻게 동작하는가(실행 흐름·트랜잭션):** PaymentCompletionService의 신규 confirm/apply 분기에서만 ReservationConfirmedEvent를 application event로 발행한다. @TransactionalEventListener(AFTER_COMMIT)+@Async가 correlated-confirm/mandatory-return 설정의 durable topic exchange로 JSON 이벤트를 발행한다. 수동 ACK consumer는 DB delivery unique key(eventId,channel,recipientId)로 중복을 건너뛰고 Mailpit SMTP 또는 지연/실패 설정 가능한 Fake Gateway를 호출한 뒤 ACCEPTED/FAILED 기록을 남긴다. 실패는 DLQ로 보낸다.
- **코드 읽기/이해 순서:** PaymentVerificationService → PaymentCompletionService → ReservationConfirmedEvent/Listener → NotificationPublisher/NotificationRabbitConfig → EmailConsumer → NotificationDeliveryService → EmailGateway 순서.
- **검증 명령·조건:** 코드 패치만 끝났으며 Gradle compile/test, Compose, RabbitMQ, Mailpit 검증은 아직 미실행. 로컬 Docker daemon은 사용할 수 없고 OCI 테스트 서버에는 서비스를 아직 만들지 않았다.
- **실행 결과·관측·해석:** P0의 event/queue/consumer/gateway/config 골격을 추가했다. after-commit은 커밋 전 롤백 이벤트를 억제하며, 이미 APPLIED인 주문은 기존 조기 반환에서 이벤트를 만들지 않는다. 서비스 외부 SMTP 성공·유실 보장은 검증되지 않았다.
- **증거(로그·run_id·커밋·메트릭):** src/main/java/org/example/ticket/payment/service/PaymentCompletionService.java; src/main/java/org/example/ticket/notification/**; docker-compose.yml; application.yml; prometheus.yml
- **남은 위험·다음 단계:** Spring AMQP/Mail 의존성 resolve 및 컴파일을 확인하고, 오류를 보완한 뒤 RabbitMQ/Mailpit이 있는 격리된 Compose 환경에서 P0 TC를 실행한다.

### [2026-12-05 00:35:43 KST] P0 코드 컴파일 확인

- **문제·요구사항 및 판단 이유:** AMQP/Mail 의존성과 신규 이벤트/consumer 코드를 실행 가능한 Spring API와 호환하는지 먼저 확인한다.
- **실제 변경 파일·코드·설정:** No code changes in this validation step; validated build.gradle and all current main-source changes with Gradle compileJava.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Gradle resolved the Spring AMQP and Spring Mail dependencies, then compiled the modified payment completion service, notification configuration, publisher, consumer, gateway, and JPA delivery record.
- **코드 읽기/이해 순서:** compile output → NotificationRabbitConfig → NotificationPublisher → ReservationConfirmedEventListener → EmailConsumer.
- **검증 명령·조건:** ./gradlew compileJava
- **실행 결과·관측·해석:** BUILD SUCCESSFUL in 4s; 1 task executed. Runtime broker behavior, Spring context and P0 TC remain untested.
- **증거(로그·run_id·커밋·메트릭):** Local Gradle console: :compileJava BUILD SUCCESSFUL.
- **남은 위험·다음 단계:** Add focused integration tests for event gating/idempotency and delivery, then run them against RabbitMQ/Mailpit on the isolated OCI test sidecar because local Docker is unavailable.

### [2026-12-05 00:37:29 KST] 신규 확정 분기 회귀 테스트 추가

- **문제·요구사항 및 판단 이유:** P0-T02/T03은 메시지 인프라와 독립적으로 먼저 확인할 수 있어야 한다. 신규 결제 확정 1회, APPLIED 재검증 10회, 만료 후 환불 대기 경로의 도메인 이벤트 수를 기록한다.
- **실제 변경 파일·코드·설정:** src/test/java/org/example/ticket/notification/ReservationConfirmationEventIntegrationTest.java 추가. 새 예매 fixture, 결제 검증·만료 서비스 사용 및 Spring ApplicationEvents 관찰을 포함.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** test 프로필에서는 notification.enabled=false로 Rabbit consumer를 구동하지 않지만 PaymentCompletionService가 발행하는 Spring event를 기록한다. 신규 CONFIRMED 전이만 1건인지, APPLIED 재검증은 증가시키지 않는지, EXPIRED/REFUND_PENDING 경로는 0건인지 검증한다.
- **코드 읽기/이해 순서:** ReservationConfirmationEventIntegrationTest → PaymentVerificationService.verify → PaymentCompletionService.complete → ReservationConfirmedEvent.
- **검증 명령·조건:** focused ./gradlew test --tests org.example.ticket.notification.ReservationConfirmationEventIntegrationTest --rerun-tasks 예정; 아직 미실행.
- **실행 결과·관측·해석:** 테스트 코드는 작성 완료했으나 결과는 미확인. RabbitMQ/Mailpit delivery는 이 테스트 범위 밖이며 별도 E2E가 필요하다.
- **증거(로그·run_id·커밋·메트릭):** src/test/java/org/example/ticket/notification/ReservationConfirmationEventIntegrationTest.java
- **남은 위험·다음 단계:** Focused test를 실행하고 실패를 수정한다. 이후 broker-backed P0 integration test를 작성한다.

### [2026-12-05 00:37:47 KST] 이벤트 조건·멱등성 통합 테스트 결과

- **문제·요구사항 및 판단 이유:** 이벤트 발생 조건을 실제 H2/JPA 트랜잭션과 결제 흐름으로 검증해 외부 MQ 없이도 회귀를 분리한다.
- **실제 변경 파일·코드·설정:** ReservationConfirmationEventIntegrationTest.java: 신규 확정 1건, 같은 APPLIED 결제 10회 재검증, 만료 후 결제 승인 분기를 테스트.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Spring ApplicationEvents가 트랜잭션 경계에서 발행된 ReservationConfirmedEvent를 수집해 실제 예약/결제 상태와 개수를 대조했다.
- **코드 읽기/이해 순서:** ReservationConfirmationEventIntegrationTest → PaymentCompletionService.complete.
- **검증 명령·조건:** ./gradlew test --tests org.example.ticket.notification.ReservationConfirmationEventIntegrationTest --rerun-tasks
- **실행 결과·관측·해석:** BUILD SUCCESSFUL; 이 클래스의 2개 테스트 통과. 신규 확정에서 이벤트 1건, 재검증에서 추가 이벤트 0건, 만료 후 EXPIRED/REFUND_PENDING 및 이벤트 0건 확인. broker/SMTP는 미실행.
- **증거(로그·run_id·커밋·메트릭):** Gradle test XML: build/test-results/test/TEST-org.example.ticket.notification.ReservationConfirmationEventIntegrationTest.xml
- **남은 위험·다음 단계:** RabbitMQ/Mailpit을 별도 테스트 런타임에 준비하고 P0 E2E, duplicate, 100건 대사, Confirm/Return, 3초 gateway 지연을 검증한다.

### [2026-12-05 00:42:38 KST] Broker E2E test compile attempt failed

- **문제·요구사항 및 판단 이유:** 실제 broker가 있을 때만 실행되는 E2E test를 전체 기본 회귀에서 skip 가능하도록 만들었으며, 조건부 실행 annotation을 잘못된 Spring 패키지에서 import했다.
- **실제 변경 파일·코드·설정:** src/test/java/org/example/ticket/notification/ReservationEmailBrokerE2ETest.java에 EnabledIfSystemProperty import 추가.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 컴파일이 해당 annotation class를 찾지 못해 테스트 코드 컴파일 단계에서 중단됐다. 테스트 메서드나 애플리케이션 런타임은 실행되지 않았다.
- **코드 읽기/이해 순서:** ReservationEmailBrokerE2ETest.java import/annotation → Gradle compiler error.
- **검증 명령·조건:** ./gradlew test --tests org.example.ticket.notification.ReservationEmailBrokerE2ETest --rerun-tasks
- **실행 결과·관측·해석:** 실패: compileTestJava에서 org.springframework.test.context.junit.jupiter.EnabledIfSystemProperty 심볼을 찾지 못함. E2E는 미실행.
- **증거(로그·run_id·커밋·메트릭):** Gradle compiler output: ReservationEmailBrokerE2ETest.java lines 37,57.
- **남은 위험·다음 단계:** annotation import를 org.junit.jupiter.api.condition.EnabledIfSystemProperty로 바꾸고 같은 compile/test command를 재실행한다.

### [2026-12-05 00:56:38 KST] Gateway 지연 E2E 조회 방식 수정 전 실패

- **문제·요구사항 및 판단 이유:** 3초 Fake Gateway와 결제 HTTP의 분리를 계측하기 위해 실제 HTTP 요청을 보냈다. 응답시간은 165ms였지만 테스트 이벤트 수집기가 HTTP 요청 스레드의 이벤트를 읽지 못해 후속 조회가 실패했다.
- **실제 변경 파일·코드·설정:** src/test/java/org/example/ticket/notification/ReservationHttpLatencyBrokerE2ETest.java 테스트 초안
- **어떻게 동작하는가(실행 흐름·트랜잭션):** POST /api/payments/{id}/verify는 165ms에 응답했고 RabbitMQ publisher confirm 로그가 남았다. 테스트는 ApplicationEvents 조회에서 NoSuchElementException으로 종료되어 이메일 처리 완료까지 검증하지 못했다.
- **코드 읽기/이해 순서:** ReservationHttpLatencyBrokerE2ETest → PaymentController → PaymentVerificationService → ReservationConfirmedEventListener
- **검증 명령·조건:** NOTIFICATION_E2E=true RABBITMQ_PORT=25672 MAIL_PORT=11025 NOTIFICATION_E2E_MAILPIT_URL=http://127.0.0.1:18026 ./gradlew test --tests org.example.ticket.notification.ReservationHttpLatencyBrokerE2ETest --rerun-tasks
- **실행 결과·관측·해석:** 실패. Gradle XML에는 HTTP 응답 165ms와 NoSuchElementException이 기록됐다. 발송 완료는 이 실행에서 미확인이다.
- **증거(로그·run_id·커밋·메트릭):** build/test-results/test/TEST-org.example.ticket.notification.ReservationHttpLatencyBrokerE2ETest.xml 및 해당 실행 로그
- **남은 위험·다음 단계:** 이벤트 수집기 대신 새 NotificationDelivery 레코드를 기준으로 ACCEPTED 상태를 대기하도록 수정하고 재실행한다.

### [2026-12-05 00:56:39 KST] Mailpit E2E에서 과거 메시지를 선택한 실패

- **문제·요구사항 및 판단 이유:** HTTP latency 재실행에서는 지연 분리가 확인됐으나 Mailpit 목록 첫 메시지를 고정 선택해 이전 실행의 메일 본문을 현재 예매번호와 비교했다.
- **실제 변경 파일·코드·설정:** src/test/java/org/example/ticket/notification/ReservationEmailBrokerE2ETest.java: Mailpit 상세 메시지를 현재 예매번호와 대조하도록 수정
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Mailpit에 이전 테스트 메일이 누적된 상태에서 첫 제목 일치 메시지가 이번 테스트 메일이라는 가정을 했고, 오래된 본문을 선택해 코드 비교가 실패했다.
- **코드 읽기/이해 순서:** ReservationEmailBrokerE2ETest → Mailpit /api/v1/messages → /api/v1/message/{ID}
- **검증 명령·조건:** NOTIFICATION_E2E=true RABBITMQ_PORT=25672 MAIL_PORT=11025 NOTIFICATION_E2E_MAILPIT_URL=http://127.0.0.1:18026 ./gradlew test --tests org.example.ticket.notification.ReservationEmailBrokerE2ETest --rerun-tasks
- **실행 결과·관측·해석:** 실패. 메시지 본문에는 이전 실행의 예매번호가 있었다. 이후 limit=1000 목록을 조회하고 각 상세 본문에서 현재 예매번호를 찾아 검증하도록 고쳤다.
- **증거(로그·run_id·커밋·메트릭):** build/test-results/test/TEST-org.example.ticket.notification.ReservationEmailBrokerE2ETest.xml; 실패 위치 ReservationEmailBrokerE2ETest.java:131
- **남은 위험·다음 단계:** HTTP 정상 경로에서 E2E를 실행하고, 100개 고유 ID와 Mailpit 실제 메시지를 대사한다.

### [2026-12-05 00:56:39 KST] P0 broker E2E, Return, 100건 대사 및 지연 측정 통과

- **문제·요구사항 및 판단 이유:** P0 Gate의 HTTP 정상 경로, Mailpit 전송, 100개 이벤트 대사, 재전송 중복 방지, Confirm/Return 분리, 3초 Gateway 지연 영향 항목을 실제 RabbitMQ/Mailpit으로 확인했다.
- **실제 변경 파일·코드·설정:** src/test/java/org/example/ticket/notification/ReservationEmailBrokerE2ETest.java; src/test/java/org/example/ticket/notification/ReservationHttpLatencyBrokerE2ETest.java; src/main/java/org/example/ticket/notification/repository/NotificationDeliveryRepository.java
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 실제 POST /api/payments/{id}/verify 요청이 CONFIRMED 응답 후 RabbitMQ를 거쳐 Mailpit SMTP로 전달됐다. 100건은 eventId, ACCEPTED delivery row, 예매번호 포함 Mailpit 본문 100개를 대사했고 동일 이벤트 100개 재전송은 duplicate metric 100 증가와 함께 추가 메일 없이 건너뛰었다. 바인딩 없는 routing key는 Confirm ACK와 Return 312를 따로 확인했다. 3초 지연 Fake Gateway에서 HTTP 응답은 42ms였다.
- **코드 읽기/이해 순서:** PaymentController → PaymentVerificationService → PaymentCompletionService → AFTER_COMMIT listener → NotificationPublisher → RabbitMQ → EmailConsumer → NotificationDeliveryService → SmtpEmailGateway → Mailpit
- **검증 명령·조건:** NOTIFICATION_E2E=true RABBITMQ_PORT=25672 MAIL_PORT=11025 NOTIFICATION_E2E_MAILPIT_URL=http://127.0.0.1:18026 ./gradlew test --tests org.example.ticket.notification.ReservationEmailBrokerE2ETest --tests org.example.ticket.notification.ReservationHttpLatencyBrokerE2ETest --rerun-tasks
- **실행 결과·관측·해석:** BUILD SUCCESSFUL. 총 4개 테스트 통과: 100개 고유 eventId, 100개 ACCEPTED 발송 기록, Mailpit 메시지 100개, 재전송 100개 skip. HTTP 확인 응답 42ms, Fake Gateway 지연 설정 3000ms. unroutable 메시지는 broker Confirm ACK와 Return replyCode=312를 모두 받았다.
- **증거(로그·run_id·커밋·메트릭):** build/test-results/test/TEST-org.example.ticket.notification.ReservationEmailBrokerE2ETest.xml (100건 대사/HTTP-to-Mailpit/T05); build/test-results/test/TEST-org.example.ticket.notification.ReservationHttpLatencyBrokerE2ETest.xml (42ms/3000ms); isolated OCI RabbitMQ and Mailpit test stack
- **남은 위험·다음 단계:** 전체 ./gradlew test 회귀를 실행한다. COMMIT 이후 publisher 실행 전 프로세스 종료에 따른 유실은 P3 대상이므로 남은 위험으로 유지한다.

### [2026-12-05 00:57:32 KST] P0 기존 전체 테스트 회귀 통과

- **문제·요구사항 및 판단 이유:** P0-T07 요구대로 알림 변경 외의 기존 예매·결제 테스트를 포함한 전체 Gradle test suite를 실행해 회귀 여부를 확인했다.
- **실제 변경 파일·코드·설정:** 검증만 수행했으며 구현 파일 변경 없음
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 기본 test profile에서 broker-dependent E2E는 환경변수 NOTIFICATION_E2E가 없으면 비활성이고, 도메인 이벤트·예약·결제 회귀 테스트를 실행했다. live broker E2E 4개는 별도 실행 결과를 P0 이전 기록에 보존했다.
- **코드 읽기/이해 순서:** Gradle test task → JUnit XML test suites → notification event gating and reservation/payment regression tests
- **검증 명령·조건:** ./gradlew test --rerun-tasks
- **실행 결과·관측·해석:** BUILD SUCCESSFUL in 8s. XML 요약 suites=6, tests=14, failures=0, errors=0, skipped=4. broker-backed 테스트는 앞선 별도 실행에서 4개 통과.
- **증거(로그·run_id·커밋·메트릭):** build/test-results/test/TEST-*.xml; Gradle console BUILD SUCCESSFUL
- **남은 위험·다음 단계:** 모든 P0 Gate와 TC를 완료로 정리하고 phase_docs.py check P0를 실행한다. 이후 P1은 소량 측정부터 진행하고 계획 매트릭스 중 미실행 조건을 분명히 기록한다.

### [2026-12-05 00:58:03 KST] P0 Gate 검토 완료

- **문제·요구사항 및 판단 이유:** P0 TC와 완료 Gate 증거를 대조하고 phase_docs.py가 요구하는 종료 검토를 수행했다.
- **실제 변경 파일·코드·설정:** P0.md Gate 및 P0_Exec.md 검증현황·Phase 판정 갱신
- **어떻게 동작하는가(실행 흐름·트랜잭션):** check P0는 계획 존재, start 기록, 실행 기록, Gate 판정 갱신 여부를 확인한다. 실제 테스트 통과는 Gradle XML과 broker E2E 결과로 별도 확인했다.
- **코드 읽기/이해 순서:** P0.md 완료 Gate → P0_Exec.md TC 기록 → phase_docs.py check P0
- **검증 명령·조건:** python3 docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/phase_docs.py check P0
- **실행 결과·관측·해석:** CHECK PASSED: plan=yes started=True records=11 gate_review_needed=False. 당시 실행 기록 수 기준이며 이 검토 기록을 추가한 뒤 재검사 예정이다.
- **증거(로그·run_id·커밋·메트릭):** P0.md all six Gate checkboxes complete; P0_Exec.md P0-T01 through P0-T07 pass; Gradle reports and Mailpit/RabbitMQ E2E logs
- **남은 위험·다음 단계:** 최종 재검사 후 P1을 start하고 계획된 처리량 실험부터 작은 Pilot으로 실행한다.

### [2026-12-05 03:19:14 KST] P0 코드 및 회귀 증거 독립 검증

- **문제·요구사항 및 판단 이유:** 사용자 요청에 따라 P0의 정상 경로 증거와 운영 경계를 별도 에이전트로 확인했다.
- **실제 변경 파일·코드·설정:** 검증 기록만 추가
- **어떻게 동작하는가(실행 흐름·트랜잭션):** P0 테스트의 실행 경로, 최신 Gradle XML, Consumer 재전달 및 ACK 분기를 비교했다.
- **코드 읽기/이해 순서:** ReservationEmailBrokerE2ETest.java → NotificationDeliveryService.java → EmailConsumer.java
- **검증 명령·조건:** 현재 작업 트리 Gradle test --offline, XML 및 테스트 코드 읽기.
- **실행 결과·관측·해석:** Gradle 테스트는 15개 중 10개 실행, gated 5개 제외, 실패·오류 0건이었다. 100건 Mailpit 대사는 booking 및 payment 서비스 진입점으로 수행했고, 실제 HTTP verify부터 SMTP까지는 별도 테스트 1건이다. 별도 브로커 실행의 과거 XML은 전체 회귀가 덮어써 이전 Exec 및 코드에서 확인했다.
- **증거(로그·run_id·커밋·메트릭):** Gradle XML, P0 기존 검증 항목, 서브에이전트 검토
- **남은 위험·다음 단계:** claim 후 앱 종료 시 PENDING/PROCESSING 재전달이 중복으로 ACK될 수 있다. 운영 재처리와 확정 트랜잭션-발행 사이 유실은 P3 이후 경계다.

### [2026-12-05 11:53:12 KST] OCI RabbitMQ·Mailpit 재검증 증거 보존

- **문제·요구사항 및 판단 이유:** 독립 검증에서 과거 broker XML이 전체 회귀에 덮인 점을 확인해 최신 변경으로 실제 연결 테스트를 재실행했다.
- **실제 변경 파일·코드·설정:** results/p0/broker-e2e-recheck.json
- **어떻게 동작하는가(실행 흐름·트랜잭션):** P2 종료 뒤 별도 P0 broker 및 SMTP에 연결했다. Gradle 단위별 건수와 HTTP 응답 측정 값을 유출 가능한 로그 없이 JSON에 저장했다.
- **코드 읽기/이해 순서:** P0 broker E2E 재검증 JSON → ReservationEmailBrokerE2ETest, ReservationHttpLatencyBrokerE2ETest
- **검증 명령·조건:** NOTIFICATION_E2E=true ./gradlew test --offline --rerun-tasks --tests ReservationEmailBrokerE2ETest --tests ReservationHttpLatencyBrokerE2ETest (실제 호출은 정규 클래스 이름 사용). 서브에이전트 JUnit 대조.
- **실행 결과·관측·해석:** 4개 모두 통과. 앱 HTTP 결제 확인 20ms, 테스트 Gateway 3,000ms. 100개 발송 대사, 같은 이벤트 재전송 억제, unroutable 반환을 최신 XML에 다시 확인했다.
- **증거(로그·run_id·커밋·메트릭):** results/p0/broker-e2e-recheck.json 및 Gradle JUnit
- **남은 위험·다음 단계:** P0 완료 유지.


## Phase 판정

- 상태: 완료
- 통과한 TC: P0-T01, P0-T02, P0-T03, P0-T04, P0-T05, P0-T06, P0-T07
- 미실행/실패/미확인 TC: 없음. 초기 테스트 실패는 원인·수정·재검증 기록을 보존함.
- 다음 작업: P1 알림 단독 처리량 실험을 시작하고, 장시간 전체 매트릭스는 실행 가능성과 실측 결과를 보고 판정.
