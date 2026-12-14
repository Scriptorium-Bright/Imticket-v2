# P4_Exec — 구현·실험 누적 기록

> 근거: [P4.md](P4.md) · 상태: **완료**
> 이 문서는 누적 기록입니다. 실패 기록과 이전 결정을 덮어쓰지 않습니다.

## 빠른 읽기

1. [P4.md](P4.md)의 목적·시퀀스·TC·Gate를 먼저 읽습니다.
2. 아래 작업 기록을 시간순으로 읽습니다. **결정 이유 → 변경 코드 → 실행 증거 → 결론** 순서입니다.
3. 마지막 `Phase 판정`과 미완료 항목을 확인합니다.

## 검증 현황 (실행 후 상태 갱신)

- [x] `P4-F01` — 503이 30초 지속되는 동안 총 세 번 요청한 뒤 DB `UNKNOWN`으로 보류. 후속 실행에서 RabbitMQ DLQ가 0→1건으로 늘고 본문의 eventId와 예약 ID가 원본과 일치하는 것을 확인. [최초 실행](results/p4/f01-503.json) · [DLQ 직접 대사](results/p4/f01-503-dlq-recheck.json)
- [x] `P4-F02` — 429 응답의 2초 `Retry-After`를 준수하고 재시도해 수락. [결과](results/p4/f02-429.json)
- [x] `P4-F03` — 영구 400은 한 번 요청하고 DLQ에 적재. [결과](results/p4/f03-f08-dlq-replay.json)
- [x] `P4-F04` — 외부 호출 전 SIGKILL 이후 RabbitMQ 재전달 및 Lease 복구. [결과](results/p4/f04-before-provider.json)
- [x] `P4-F05` — 외부 수락 직후와 DB 저장 후 ACK 직전을 나누어 SIGKILL 및 수락 횟수 대사. [수락 직후](results/p4/f05-after-provider.json) · [ACK 직전](results/p4/f05-before-ack.json)
- [x] `P4-F06` — 외부 수락 후 응답 유실에서 같은 키로 재시도하거나 UNKNOWN 보류. [멱등 활성](results/p4/f06-response-lost.json) · [멱등 비활성](results/p4/f06-non-idempotent.json) · [타임아웃](results/p4/timeout.json)
- [x] `P4-F07` — 재시도 시각 커밋 후 ACK 이전 SIGKILL. 예약된 시각 이후 한 번 회복. [결과](results/p4/f07-retry-persisted.json)
- [x] `P4-F08` — DLQ의 eventId 대사 후 DB에서 단일 행을 재처리하고 같은 eventId 수락. [결과](results/p4/f03-f08-dlq-replay.json)
- [x] `P4-F09` — 전용 RabbitMQ 재시작 전후 같은 대기 메시지 보존, 소비 재개 후 수락. [결과](results/p4/f09-broker-restart.json)

## 작업 기록

### [START] 2026-12-05 13:09:16 KST

- 계획 읽기: [P4.md](P4.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 13:09:16 KST] Consumer 장애 경계 및 복구 방식 선택

- **문제·요구사항 및 판단 이유:** 기존 구현은 PROCESSING까지 중복 완료로 처리해 프로세스 종료에서 발송이 누락되며, 결과 유실 때는 Gateway까지 대사해야 한다.
- **실제 변경 파일·코드·설정:** 구현 전 계획. Fake Provider fault와 기존 Consumer 배리어로 기준선을 재현한다.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** DB delivery 행에 원본 이벤트 및 다음 처리 시각을 남기고 Commit 뒤 ACK한다. 기존 Lease 방식으로 재처리하되 HTTP 결과 불명은 명시적으로 멱등 지원한 경우에만 동일 키로 재시도한다. 터미널 작업의 DLQ 발행도 DB에 남겨 Confirm 후 종료한다.
- **코드 읽기/이해 순서:** P4.md → EmailConsumer → NotificationDeliveryService → HTTP Gateway
- **검증 명령·조건:** 최초 결함은 기존 코드상 확인. 실제 장애 재현과 회귀 미실행.
- **실행 결과·관측·해석:** 장애별 전수 ID·시도·수락을 비교한다. P3의 발행 및 성능 튜닝은 범위에 추가하지 않는다.
- **증거(로그·run_id·커밋·메트릭):** P4.md, P3 원본
- **남은 위험·다음 단계:** 403 먼저 수정한 뒤 Consumer의 재전달과 Gateway 상태를 실험한다.

### [2026-12-05 13:17:03 KST] Consumer Lease, 재시도 기록 및 확정 DLQ 구현

- **문제·요구사항 및 판단 이유:** 프로세스 종료 및 외부 응답 유실에서 동일 이벤트를 안전하게 추적
- **실제 변경 파일·코드·설정:** NotificationDelivery, DeliveryTransactions, NotificationDeliveryService, EmailConsumer, HttpEmailGateway, NotificationPublisher, application.yml
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 짧은 트랜잭션에서 작업 획득 후 네트워크 호출. DLQ 의도는 Confirm 후 정리하고 발송 결과 불명은 Provider 멱등 보장 여부에 따라 재시도 또는 UNKNOWN 보류
- **코드 읽기/이해 순서:** EmailConsumer → DeliveryTransactions → NotificationDeliveryService → HttpEmailGateway
- **검증 명령·조건:** ./gradlew test bootJar --offline 실행 중
- **실행 결과·관측·해석:** 구현 반영. 장애별 실제 결과는 별도 누적.
- **증거(로그·run_id·커밋·메트릭):** src/main/java/org/example/ticket/notification
- **남은 위험·다음 단계:** 기존 JAR 및 변경 JAR을 실제 MySQL/RabbitMQ로 비교

### [2026-12-05 13:18:43 KST] 수정 전 Consumer 사망 시 발송 누락 재현

- **문제·요구사항 및 판단 이유:** DB 고유 키만으로는 PROCESSING 작업이 복구되지 않음을 검증
- **실제 변경 파일·코드·설정:** scripts/p4/verify-delivery.py, CommitBarrier.java
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 외부 API 진입점에서 JDI로 해당 스레드를 정지시키고 프로세스를 SIGKILL
- **코드 읽기/이해 순서:** 이전 NotificationDeliveryService.claim → 외부 Gateway 진입 → 재기동
- **검증 명령·조건:** 같은 MySQL/RabbitMQ/HTTP 테스트 Gateway에서 수정 전 JAR 재기동
- **실행 결과·관측·해석:** 재전달이 중복으로 처리됨, PROCESSING 행 유지, 외부 요청 및 수락 0건
- **증거(로그·run_id·커밋·메트릭):** results/p4/before-provider-old.json
- **남은 위험·다음 단계:** 같은 장애에서 수정 후 Lease 회수 및 외부 수락 대사

### [2026-12-05 13:20:50 KST] 강제 종료, 외부 응답 유실, DLQ 복구 1차 검증

- **문제·요구사항 및 판단 이유:** Consumer ACK와 외부 수락 사이의 복구 및 중복 접수 범위를 검증
- **실제 변경 파일·코드·설정:** JDI MethodEntry 대신 함수 첫 위치에 Breakpoint 설치, p4 BrokerProbe로 DLQ 원본 확인
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 같은 이벤트의 DB 상태, RabbitMQ 재전달, Provider 요청/수락을 대사
- **코드 읽기/이해 순서:** results/p4/f04-before-provider.json → f05-after-provider.json → f05-before-ack.json
- **검증 명령·조건:** 초기 MethodEntry 중 계측 API 타임아웃으로 중단. 함수 위치 Breakpoint로 재실행. 로컬 JVM·MySQL/전용 RabbitMQ 및 HTTP Fake Provider
- **실행 결과·관측·해석:** F04 외부 요청 0→1 회복. F05 외부 수락 직후는 외부 요청 2/수락 1, DB 커밋 후 ACK 직전은 요청 1/수락 1. F06 응답 유실은 동일 키로 회복. HTTP 400은 DLQ 적재 후 같은 ID로 수락. 직접 unauthenticated /error는 여전히 403.
- **증거(로그·run_id·커밋·메트릭):** results/p4/{f04-before-provider,f05-after-provider,f05-before-ack,f06-response-lost,f03-f08-dlq-replay,direct-error}.json
- **남은 위험·다음 단계:** 503, 429, timeout, 재시도 등록 직후 종료, 멱등 미지원, RabbitMQ 재시작 및 SLO 마무리

### [2026-12-05 13:21:32 KST] 503·429·타임아웃·재시도 예약 복구 확인

- **문제·요구사항 및 판단 이유:** 응답 유형별 시도 제한과 ACK 직전의 재전달을 검증
- **실제 변경 파일·코드·설정:** Provider fault JSON, 예약 시각 및 DLQ 대사
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Retry-After와 지수 Backoff를 DB next_action_at에 기록. 수락 불명은 멱등 미지원 환경에서 UNKNOWN으로 보류
- **코드 읽기/이해 순서:** f01-503 → f02-429 → timeout → f07-retry-persisted → f06-non-idempotent
- **검증 명령·조건:** 503 30초 지속, 429 Retry-After 2초, 1초 HTTP timeout, Retry-After 10초 상태에서 ACK 직전 SIGKILL
- **실행 결과·관측·해석:** 503은 3회 및 간격 1372/2185ms 후 UNKNOWN과 DLQ, 429는 2035ms 뒤 재시도해 수락. Timeout 및 ACK 직전 종료는 각각 수락 1회. 멱등 비활성으로 응답 유실 시 외부 요청 1회 후 UNKNOWN 보류.
- **증거(로그·run_id·커밋·메트릭):** results/p4/{f01-503,f02-429,timeout,f07-retry-persisted,f06-non-idempotent}.json
- **남은 위험·다음 단계:** 브로커 재시작 및 정상 부하 SLO의 결과 확정

### [2026-12-05 13:21:49 KST] RabbitMQ 재시작 후 대기 메시지 복구 검증

- **문제·요구사항 및 판단 이유:** 전용 브로커의 durable queue와 persistent 메시지가 재시작을 견디는지 확인
- **실제 변경 파일·코드·설정:** BrokerProbe passive peek 및 재기동 검증 경로
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Consumer 중지 상태로 1건 대기, 전용 RabbitMQ 컨테이너 재시작, 동일 eventId 대사 후 Consumer를 다시 시작
- **코드 읽기/이해 순서:** results/p4/f09-broker-restart.json
- **검증 명령·조건:** docker restart imticket-notify-p4-rabbitmq 및 재기동 응답 확인
- **실행 결과·관측·해석:** 재시작 전과 후 동일 이벤트 1건, Consumer 재개 후 Provider 수락 1건. Broker가 시작되는 동안의 첫 probe 실패 이후 재확인 성공.
- **증거(로그·run_id·커밋·메트릭):** results/p4/f09-broker-restart.json
- **남은 위험·다음 단계:** 정상 부하 SLO 및 SMTP E2E

### [2026-12-05 13:23:13 KST] 정상 부하 SLO 및 전수 정합성 통과

- **문제·요구사항 및 판단 이유:** P4가 예매 API와 확정 알림 품질 목표를 충족하는지 확인
- **실제 변경 파일·코드·설정:** results/p4/slo-result.json, normal-slo-audit.json, p4-local-evidence.tar.gz, SHA-256
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 원시 API 포인트로 정상 SLO 비율 평가. 예약·결제·좌석·Outbox·Delivery·Gateway를 동일 ID로 대사
- **코드 읽기/이해 순서:** slo-result.json → normal-slo-audit.json → 압축 내 원시 k6 데이터와 DB 행
- **검증 명령·조건:** musical-low 워밍업 3 Journey/s × 8초, 측정 8 Journey/s × 40초, warm MySQL/JVM, 전용 RabbitMQ, 장애 해제된 Fake HTTP Gateway
- **실행 결과·관측·해석:** 정상 API 계약 1671/1671, 확정 알림 237/237, 예약 좌석 329석, dropped iteration 및 정합성 위반 0. p95 조회 7.781ms, 선점 6.517ms, 결제 6.656ms, 확정→수락 293ms.
- **증거(로그·run_id·커밋·메트릭):** results/p4/{slo-result.json,normal-slo-audit.json,p4-local-evidence.tar.gz,p4-local-evidence.sha256}
- **남은 위험·다음 단계:** SMTP 회귀 확인과 Phase Gate 판정. 운영 Provider 멱등성 및 최종 메일함은 적용 환경에서 별도 확인.

### [2026-12-05 13:24:41 KST] 기존 SMTP·비동기 E2E 실행 및 Gate 완료

- **문제·요구사항 및 판단 이유:** Consumer 변경 이후 기존 SMTP 연동과 HTTP 응답의 비동기 경계를 검증
- **실제 변경 파일·코드·설정:** P4.md 및 P4_Exec.md Gate, results/p4/decision.md
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 실제 RabbitMQ를 경유해 Mailpit SMTP 수락 및 재전달 중복 억제 대사. 3초 Fake 발송 지연에서 결제 HTTP 응답 검증
- **코드 읽기/이해 순서:** ReservationEmailBrokerE2ETest → ReservationHttpLatencyBrokerE2ETest → P4 Phase 판정
- **검증 명령·조건:** ./gradlew test bootJar --offline, 전용 RabbitMQ·Mailpit을 사용한 NOTIFICATION_E2E=true ./gradlew test --offline --tests *ReservationEmailBrokerE2ETest --tests *ReservationHttpLatencyBrokerE2ETest
- **실행 결과·관측·해석:** 기본 Gradle 14 통과/5 gated skip, 기존 별도 E2E 4 통과. P4 F01~F09 및 정상 SLO 통과.
- **증거(로그·run_id·커밋·메트릭):** Gradle test XML, results/p4/decision.md 및 p4-local-evidence.sha256
- **남은 위험·다음 단계:** P4 완료. 운영 Provider 멱등성과 최종 수신은 적용 환경에서 확인.

### [2026-12-05 13:25:06 KST] Phase 문서 점검과 증거 무결성 확인

- **문제·요구사항 및 판단 이유:** 종료 기준과 실제 실행 증거를 교차 확인
- **실제 변경 파일·코드·설정:** P3 및 P4 Phase 판정 검토
- **어떻게 동작하는가(실행 흐름·트랜잭션):** phase_docs.py로 작업 기록과 Gate 판정 확인. 원시 근거 묶음의 멤버와 SHA-256 검증
- **코드 읽기/이해 순서:** P3_Exec.md 및 P4_Exec.md의 Phase 판정 → results/p4/decision.md
- **검증 명령·조건:** phase_docs.py check P3 및 check P4, shasum -a 256 -c p4-local-evidence.sha256, tar -tzf p4-local-evidence.tar.gz, git diff --check
- **실행 결과·관측·해석:** P3·P4 CHECK PASSED. 증거 묶음 SHA-256 OK, 23개 멤버. 추적 파일 diff whitespace 오류 없음.
- **증거(로그·run_id·커밋·메트릭):** results/p4/p4-local-evidence.sha256 및 p4-local-evidence.tar.gz
- **남은 위험·다음 단계:** Phase 종료.

### [START] 2026-12-05 14:13:43 KST

- 계획 읽기: [P4.md](P4.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 14:13:44 KST] F01 실제 DLQ 적재 근거 보완 시작

- **문제·요구사항 및 판단 이유:** 기존 F01 JSON은 세 차례 503 및 DB UNKNOWN을 기록했고 RabbitMQ 메시지 자체는 저장하지 않음
- **실제 변경 파일·코드·설정:** 기존 결과와 압축 보존, F01 재실행에서 BrokerProbe로 DLQ 전후 수량과 첫 메시지 본문 대사 예정
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 전용 큐에서 503을 30초 지속하고 DB와 Gateway 및 RabbitMQ 데이터를 동일 eventId로 연결
- **코드 읽기/이해 순서:** P4-F01 → verify-delivery.py → BrokerProbe.java → 기존 f01-503.json
- **검증 명령·조건:** 기존 JSON과 테스트 코드를 확인. 별도 재실행 예정.
- **실행 결과·관측·해석:** 직접 브로커 근거 보완으로 결정
- **증거(로그·run_id·커밋·메트릭):** results/p4/f01-503.json 및 p4-local-evidence.sha256
- **남은 위험·다음 단계:** F01만 실행해 별도 JSON 생성

### [2026-12-05 14:14:19 KST] F01 격리 실행 및 RabbitMQ 대사 추가

- **문제·요구사항 및 판단 이유:** DB 상태와 브로커 메시지를 독립적으로 확인
- **실제 변경 파일·코드·설정:** verify-delivery.py --only-f01 및 DLQ 수량·본문 검증
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 빈 전용 DLQ를 검증한 뒤 503 재시도 소진. Basic.Get의 첫 메시지를 같은 eventId와 reservationId로 대사하고 재큐잉
- **코드 읽기/이해 순서:** lasting_503 → broker → BrokerProbe
- **검증 명령·조건:** python3 -m py_compile verify-delivery.py
- **실행 결과·관측·해석:** 스크립트 구문 검사 통과. 브로커 실험 예정.
- **증거(로그·run_id·커밋·메트릭):** scripts/p4/verify-delivery.py
- **남은 위험·다음 단계:** 로컬 JVM·MySQL 및 전용 RabbitMQ에서 F01만 실행

### [2026-12-05 14:15:55 KST] F01 재실행에서 RabbitMQ DLQ 본문 대사 통과

- **문제·요구사항 및 판단 이유:** 최초 F01은 MySQL 종료 상태를 기록했고 DLQ 수량과 본문을 증거에 포함하지 않았음
- **실제 변경 파일·코드·설정:** results/p4/f01-503-dlq-recheck.json 추가. 최초 JSON 및 압축본 보존.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 빈 전용 DLQ에서 503을 30초 지속. 수량을 관측하고 AMQP Basic.Get으로 가져온 본문을 원래 eventId와 예약 ID에 대사한 뒤 재큐잉.
- **코드 읽기/이해 순서:** f01-503.json은 기존 DB·Gateway 관측, f01-503-dlq-recheck.json은 새 독립 브로커 관측까지 포함
- **검증 명령·조건:** ./gradlew bootJar --offline 및 verify-delivery.py <격리 디렉터리> --only-f01. 로컬 JVM·MySQL, 전용 RabbitMQ 3.13, Fake HTTP Gateway.
- **실행 결과·관측·해석:** 503 3회, 재시도 간격 1227ms·2184ms, Gateway 수락 0건, DB UNKNOWN(HTTP_503). DLQ 0→1건이고 본문 eventId와 reservationId가 원본과 일치.
- **증거(로그·run_id·커밋·메트릭):** results/p4/f01-503-dlq-recheck.json, SHA-256 cc0e2dc2bbada03ea207d5d3aa644810447baf1e45286c4ed02f7849ea3bc47f
- **남은 위험·다음 단계:** P4 완료 판정 유지.


## Phase 판정

- 상태: 완료. F01~F09, HTTP 타임아웃, 정상 SLO, 기존 SMTP/비동기 E2E가 통과했다.
- 통과한 TC: P4-F01~F09. 위 체크리스트에 개별 검증 증거를 남겼다.
- 검증 범위: 정상 부하 1회, 단일 RabbitMQ의 컨테이너 재기동, 테스트 HTTP Provider 수락 및 Mailpit SMTP 수락. 실서비스 Provider의 키 보존, 메일함 배달, 피크 부하와 다중 노드 장애는 이 실행에서 미측정이다.
- 다음 작업: 검증 기록을 확정하고 P4를 종료한다. [실험 판정](results/p4/decision.md)
