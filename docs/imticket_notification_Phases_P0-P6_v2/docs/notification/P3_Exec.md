# P3_Exec — 구현·실험 누적 기록

> 근거: [P3.md](P3.md) · 상태: **Outbox 구현 및 장애 복구 검증 완료** · 모든 측정값은 실제 실행 후에만 기입
> 이 문서는 누적 기록입니다. 실패 기록과 이전 결정을 덮어쓰지 않습니다.

## 빠른 읽기

1. [P3.md](P3.md)의 목적·시퀀스·TC·Gate를 먼저 읽습니다.
2. 아래 작업 기록을 시간순으로 읽습니다. **결정 이유 → 변경 코드 → 실행 증거 → 결론** 순서입니다.
3. 마지막 `Phase 판정`과 미완료 항목을 확인합니다.

## 검증 현황 (실행 후 상태 갱신)

- [x] `P3-F01` — 연결 단절 복구 후 같은 ID로 발행 및 수락.
- [x] `P3-F02` — 반환을 완료로 기록하지 않으며 경로 복구 후 수락.
- [x] `P3-F03` — 브로커 ACK 프레임 1개 차단. Timeout 후 같은 ID로 재발행, 게이트웨이 수락 1건.
- [x] `P3-F04` — 적용 전 수락 0건, 적용 후 Lease 회수로 같은 ID 수락 1건. [적용 전](results/p3/f04-result.json) · [적용 후](results/p3/outbox/f04.json)
- [x] `P3-F05` — Outbox INSERT 실패 시 원자적 롤백, ACK 이후 완료 갱신 실패 시 Lease 회복 및 수락 1건.

## 작업 기록

### [START] 2026-12-05 12:01:41 KST

- 계획 읽기: [P3.md](P3.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 12:01:41 KST] F04 커밋 직후 프로세스 종료 재현 착수

- **문제·요구사항 및 판단 이유:** 확정 예약의 이벤트 발행 유실을 DB와 브로커 원본으로 확인해야 복구 설계를 결정할 수 있다.
- **실제 변경 파일·코드·설정:** 구현 전 계획. 테스트 전용 JDWP 설정과 종료 지점 제어 도구.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 격리 앱의 AFTER_COMMIT listener가 Publisher를 호출하기 직전에 중단한다. 다른 DB 세션으로 커밋 상태를 확인하고 앱만 SIGKILL한 뒤 재시작과 동일 결제 확인을 수행한다.
- **코드 읽기/이해 순서:** PaymentCompletionService → ReservationConfirmedEventListener → NotificationPublisher
- **검증 명령·조건:** F04 전후 비교 계획. 아직 미실행.
- **실행 결과·관측·해석:** F04가 이번 승인 범위다. 다른 fault case나 Outbox 구현은 실행 결과와 요구사항 판단에 따라 진행한다.
- **증거(로그·run_id·커밋·메트릭):** P3.md F04 설계
- **남은 위험·다음 단계:** P2 pilot 뒤 격리 스택에서 실제 장애 재현.

### [2026-12-05 12:15:56 KST] F04 커밋 직후 발행 전 SIGKILL로 유실 재현

- **문제·요구사항 및 판단 이유:** 예매 확정과 발행 의도가 함께 남지 않으면 재기동 후 복구할 수 있는지 검증한다.
- **실제 변경 파일·코드·설정:** scripts/p3/compose-crash.yml, CommitBarrier.java, crash-after-commit.py, results/p3/f04-result.json 및 증거 보관본
- **어떻게 동작하는가(실행 흐름·트랜잭션):** AFTER_COMMIT로 호출된 비동기 listener의 첫 명령 전 스레드만 중단하고, 다른 MySQL 연결에서 예약·결제·좌석을 읽었다. 격리 앱을 SIGKILL하고 같은 DB와 큐에서 앱을 재기동했다.
- **코드 읽기/이해 순서:** PaymentCompletionService → ReservationConfirmedEventListener → CommitBarrier → f04-result.json
- **검증 명령·조건:** 격리 OCI에서 P2 종료 뒤 python3 -u crash-after-commit.py. 종료 코드 0. 전후 양성 대조 예약으로 파이프라인 정상을 확인했다.
- **실행 결과·관측·해석:** 1/1 재현. 종료 전 예약 410·결제 410·좌석 6002의 상태 CONFIRMED/APPLIED/RESERVED. 컨테이너 종료 코드 137. 재기동 후 같은 상태이며 재검증 3회도 CONFIRMED/APPLIED를 반환했다. 해당 eventId의 publish 로그·DB delivery·게이트웨이 수락 0. 정상 대조 예약 409/411은 각각 202 수락. 종료 후 약 23초까지 확인했다.
- **증거(로그·run_id·커밋·메트릭):** results/p3/f04-result.json, f04-evidence.tar.gz 및 체크섬
- **남은 위험·다음 단계:** F04 재현 완료. 확정 알림 유실 0건 목표를 위해 Outbox의 발행 복구를 다음 설계·구현 단계에서 검증한다. P3-F01/F02/F03/F05 및 적용 후 재시험 미실행.

### [2026-12-05 12:16:42 KST] 후속 기록과 문서 Gate 확인

- **문제·요구사항 및 판단 이유:** 이번에 실제로 검증한 범위와 다음 Phase 상태를 확인한다.
- **실제 변경 파일·코드·설정:** Phase 판정 및 상위 README 공통 SLO 링크
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 실험값과 대사는 원시 결과를 확인하고 phase_docs.py로 실행 기록과 판정 존재를 확인한다.
- **코드 읽기/이해 순서:** Phase 판정 및 결과 경로
- **검증 명령·조건:** phase_docs.py check P3, git diff --check, 원본 SHA-256
- **실행 결과·관측·해석:** P3 CHECK PASSED, records=2. F04 재현만 완료. 체크섬 일치 및 격리 환경 종료.
- **증거(로그·run_id·커밋·메트릭):** 각 Phase Exec와 결과 디렉터리
- **남은 위험·다음 단계:** Outbox 설계 및 같은 장애 조건에서의 복구 검증.

### [START] 2026-12-05 12:34:40 KST

- 계획 읽기: [P3.md](P3.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 12:34:40 KST] Outbox 채택 및 구현 순서 확정

- **문제·요구사항 및 판단 이유:** F04에서 커밋된 확정 예약의 알림이 재기동과 재검증에도 복구되지 않았다. 확정 알림 유실 0건 목표를 위해 발행 의도를 동일 MySQL 트랜잭션에 보존한다.
- **실제 변경 파일·코드·설정:** 설계 기록. Outbox 엔티티, Polling Relay, Confirm/Return 및 Lease, 장애 하네스와 SLO 회귀 계획.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 확정 트랜잭션에서 고유 이벤트를 INSERT. Relay는 짧은 TX에서 준비 및 만료 작업을 선점한 뒤 TX 밖에서 발행한다. ACK 및 미반환일 때만 완료하고, 실패·불확실은 같은 eventId로 재시도한다. Lease 토큰은 이전 작업자의 상태 갱신을 막는다.
- **코드 읽기/이해 순서:** P3.md → PaymentCompletionService → notification outbox → Publisher → 기존 Consumer
- **검증 명령·조건:** P3-F04 원본 및 기존 SLO 자료 확인. 새 구현/실험 미실행.
- **실행 결과·관측·해석:** AFTER_COMMIT 직접 발행 제거 계획. 기존 Spring 도메인 이벤트 관측은 유지. 발행 실패 로그만으로는 commit 직후 크래시 복구가 불가능하다.
- **증거(로그·run_id·커밋·메트릭):** results/p3/f04-result.json, docs/SLO.md, 사용자 진행 순서
- **남은 위험·다음 단계:** Outbox 저장 및 Relay를 구현한 뒤 F04부터 실제 장애를 재검증한다.

### [2026-12-05 12:48:19 KST] Outbox 영속화, Relay와 Confirm·Return·Lease 구현

- **문제·요구사항 및 판단 이유:** 예매 확정 이후 Publisher가 시작도 못 하고 죽는 F04를 복구하고 전송 결과 미확인을 상태로 분리한다.
- **실제 변경 파일·코드·설정:** PaymentCompletionService, notification/outbox, NotificationPublisher, NotificationRabbitConfig, application.yml, 별도 Worker 설정 및 회귀 테스트.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 결제 완료 TX에서 엔티티를 persist한다. 인덱스 기반 SKIP LOCKED로 준비/만료 행을 선점한 후 TX 밖에서 발행한다. ACK과 Return을 분리하며 시도마다 별도 correlation ID, 업무상 동일 eventId를 사용한다. Lease 토큰으로 종료 시점의 소유권을 검증한다.
- **코드 읽기/이해 순서:** PaymentCompletionService → OutboxWriter/NotificationOutbox → OutboxTransactions → NotificationOutboxRelay → NotificationPublisher
- **검증 명령·조건:** ./gradlew test bootJar --offline, 후속 ./gradlew test --offline, 기존 P0 Broker E2E 4건 별도 실행.
- **실행 결과·관측·해석:** Gradle 회귀 19건 중 실행 14건, gated 5건 제외, 실패·오류 0. P0 RabbitMQ/Mailpit E2E 4건 통과. 다중 poller 및 stale lease, timeout backoff, 결제와 Outbox 동시 rollback 검증.
- **증거(로그·run_id·커밋·메트릭):** build/test-results/test 및 결과 outbox/decision.md
- **남은 위험·다음 단계:** 실제 MySQL과 브로커에서 실패별 복구 대사.

### [2026-12-05 12:48:19 KST] F04 재실험 및 F01~F05 장애 복구 확인

- **문제·요구사항 및 판단 이유:** 정상 경로 외에 DB와 브로커의 실패 경계에서 알림이 미처리로 남거나 중복 수락되는지 확인한다.
- **실제 변경 파일·코드·설정:** scripts/p3/verify-outbox.py, confirm-proxy.py, CommitBarrier.java 및 outbox/f01~f05.json
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 로컬 MySQL 8.4.8와 기존 OCI P0 브로커 테스트 경로에 합성 이벤트만 사용했다. Publisher 실행 직전 스레드를 멈춘 뒤 PID에 SIGKILL을 보냈다. 로컬 프록시로 연결과 브로커 Confirm을 차단하고 DB 트리거로 쓰기 실패를 주입했다.
- **코드 읽기/이해 순서:** results/p3/outbox/decision.md → 장애별 JSON → 원시 로그 및 포인트
- **검증 명령·조건:** verify-outbox.py 최초 경로에서 F04·F01~F03 통과. F05의 첫 실행에서 기대한 HTTP 500 대신 403을 받아 중단했다. 실패 응답, 주입 근거, DB 상태를 검증하도록 바꾸고 --resume-f05 --slo를 실행했다.
- **실행 결과·관측·해석:** F04 1회 복구. 종료 뒤 10.026초에 같은 ID가 한 번 수락됐고 재확인 3회는 행을 늘리지 않았다. F01 SEND_ERROR, F02 RETURNED, F03 TIMEOUT으로 분리해 모두 2차 시도에서 복구. F05 INSERT 거절은 미확정/READY/LOCKED 상태를 유지했다. ACK 뒤 상태 저장 실패는 Lease를 회수해 발행 완료, 수락은 1회였다. 최초 403 관측은 보존했다.
- **증거(로그·run_id·커밋·메트릭):** results/p3/outbox/f0*.json, proxy-faults.jsonl 및 archive. OCI에 소스를 전송하는 제안은 자동 승인 검토에서 특정 원격 전송 승인 부족으로 거절됐다.
- **남은 위험·다음 단계:** 검증 환경 범위를 표시하고 SLO 결과를 판정.

### [2026-12-05 12:48:19 KST] 정상 예매 SLO 회귀 및 P3 종료 판정

- **문제·요구사항 및 판단 이유:** Outbox 변경 후 추가 성능 조정이 필요한지를 공통 SLO와 정합성으로 판단한다.
- **실제 변경 파일·코드·설정:** P3 Gate/판정, outbox/decision.md, mysql-plan.txt, slo-result.json 및 원시 압축본.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 기존 k6 musical-low single-attempt, 1,000석, 계정 64개. 3/s×8초 워밍업과 별개 fixture에서 8/s×40초 측정. SQL·k6·게이트웨이 이벤트를 연결해 대사한다.
- **코드 읽기/이해 순서:** docs/SLO.md → outbox/slo-result.json → raw k6 및 DB 대사
- **검증 명령·조건:** check-slo.py --profile normal, MySQL SHOW CREATE TABLE 및 EXPLAIN, SHA-256 check, git diff --check.
- **실행 결과·관측·해석:** 정상 API 계약 1,671/1,671건, 선점 p95/p99 8.69/13.22ms, 결제 검증 8.63/13.04ms. 예매 237건·좌석 329석, 확정 알림 237/237건이 10초 안에 수락, 알림 p95/p99 312/359ms. dropped와 불변식 위반 0. MySQL ready/lease 쿼리는 각 인덱스 range. 로컬 1회이며 OCI 직접 전후 비교는 미실행. 임시 P3 큐 정리 및 원본 SHA 검증.
- **증거(로그·run_id·커밋·메트릭):** results/p3/outbox/mysql-plan.txt, slo-result.json, p3-local-evidence.tar.gz 및 체크섬.
- **남은 위험·다음 단계:** P3 구현 및 복구 검증 종료. Consumer 외부 수락 직후 장애는 P4에서 다룬다.

### [2026-12-05 12:48:42 KST] P3 Gate 검사와 임시 환경 정리

- **문제·요구사항 및 판단 이유:** 검증을 끝낸 구현 상태와 원본의 재검증 가능 여부를 확인한다.
- **실제 변경 파일·코드·설정:** P3 Gate 검토 기록.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 실제 검증 증거는 압축 보존하고, 비어 있는 P3 전용 RabbitMQ 큐·Exchange 및 로컬 임시 MySQL을 정리한다.
- **코드 읽기/이해 순서:** P3.md Gate → P3_Exec.md → results/p3/outbox
- **검증 명령·조건:** phase_docs.py check P3, git diff --check, shasum -a 256 -c p3-local-evidence.sha256
- **실행 결과·관측·해석:** P3 CHECK PASSED, 검사 시 records=7, gate_review_needed=False. 압축 SHA 일치, 검증용 DB·브로커 라우팅 및 포워딩 종료.
- **증거(로그·run_id·커밋·메트릭):** results/p3/outbox/p3-local-evidence.sha256와 단계 판정
- **남은 위험·다음 단계:** 공통 SLO 충족으로 추가 성능 최적화 종료.

### [2026-12-05 13:09:15 KST] F05 HTTP 403 원인 확인 및 좁은 수정 계획

- **문제·요구사항 및 판단 이유:** DB 롤백은 통과했으나 원래 인증된 요청의 오류 응답이 HTTP 403으로 바뀌었다.
- **실제 변경 파일·코드·설정:** 수정 전 Spring Security, OncePerRequestFilter, GlobalExceptionHandler를 확인.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 처리되지 않은 SQL 오류가 Servlet ERROR dispatch로 넘어가고 해당 dispatch에서 stateless JWT 필터가 다시 실행되지 않아 일반 보호 라우팅 규칙이 인증 없이 적용된다. 내부 /error dispatch만 허용할 예정이다.
- **코드 읽기/이해 순서:** GlobalExceptionHandler → JwtAuthenticationFilter → SecurityConfig → F05
- **검증 명령·조건:** 기존 F05 403 관찰. 수정 및 최신 재검증 예정.
- **실행 결과·관측·해석:** 일반 직접 요청과 메서드 권한은 유지하며 서버 오류의 원래 500 응답을 보존하도록 설계.
- **증거(로그·run_id·커밋·메트릭):** results/p3/outbox/f05.json 및 app 로그
- **남은 위험·다음 단계:** 실제 HTTP 오류와 정상 권한 경계를 재검증.

### [2026-12-05 13:17:03 KST] F05 MySQL INSERT 실패 HTTP 500으로 재검증

- **문제·요구사항 및 판단 이유:** ERROR 디스패치의 /error가 JWT 재인가에 걸려 내부 오류가 403으로 바뀜
- **실제 변경 파일·코드·설정:** SecurityConfig ERROR /error 허용, verify-outbox.py F05에서 500 검증
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 원래 요청의 인가는 유지하고 내부 오류 디스패치에만 500 매핑을 허용
- **코드 읽기/이해 순서:** SecurityConfig → GlobalExceptionHandler → F05 SQL trigger
- **검증 명령·조건:** 전용 MySQL과 RabbitMQ에서 F05 동일 장애 두 종류 재실행
- **실행 결과·관측·해석:** INSERT 실패 HTTP 500, PENDING_PAYMENT/READY/LOCKED 롤백, 트리거 해제 후 동일 결제 확정. Publish 완료 갱신 실패도 Lease 이후 두 번째 시도에서 완료.
- **증거(로그·run_id·커밋·메트릭):** results/p3/outbox/f05-http-recheck.json
- **남은 위험·다음 단계:** P4 Consumer 장애 검증으로 이동

### [START] 2026-12-15 15:48:11 KST

- 계획 읽기: [P3.md](P3.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-15 15:48:34 KST] Spring event 관측 경로 정리 계획

- **문제·요구사항 및 판단 이유:** P3에서 Spring event 관측을 의도적으로 유지했으나 현재 production Spring listener는 없고 Outbox에 eventId와 도메인 필드가 영속화된다. 테스트 대사 기준을 commit된 Outbox로 옮기는 후속 결정을 기록한다.
- **실제 변경 파일·코드·설정:** 변경 예정: PaymentCompletionService, NotificationOutboxRepository, ReservationConfirmationEventIntegrationTest, ReservationEmailBrokerE2ETest, NotificationQueueLoadExperimentTest, P3_Exec.md
- **어떻게 동작하는가(실행 흐름·트랜잭션):** ReservationConfirmedEvent 생성과 OutboxWriter enqueue는 같은 결제 transaction에 유지하고 publishEvent만 제거한다. 통합/E2E 테스트는 예약별 Outbox row로 eventId와 이벤트 필드를 대사하며, 재전송 시 row에서 ReservationConfirmedEvent를 복원한다.
- **코드 읽기/이해 순서:** PaymentCompletionService → OutboxWriter/NotificationOutbox → NotificationOutboxRepository → 관련 통합/E2E 테스트
- **검증 명령·조건:** 설계 전 코드·문서·develop 파일 확인만 수행; 수정과 검증은 미실행.
- **실행 결과·관측·해석:** 기존 P3 관측 결정은 후속 리팩터링으로 대체하기로 정함. 이 기록 시점에는 코드 변경 없음.
- **증거(로그·run_id·커밋·메트릭):** P3_Exec.md의 2026-12-05 Outbox decision; PaymentCompletionService; NotificationOutboxRepository; 세 테스트의 기존 ApplicationEvents 사용
- **남은 위험·다음 단계:** 구현 후 실제 변경과 요청된 범위의 미실행 테스트를 별도 기록하고 P3 history를 보존한다.

### [2026-12-15 15:51:26 KST] Spring event 관측 경로 제거 및 Outbox 대사 전환

- **문제·요구사항 및 판단 이유:** 현재 production Spring event listener가 없고, Outbox가 예매 확정 이벤트를 같은 DB transaction에 저장한다. P3의 기존 관측 결정을 후속 리팩터링으로 대체한다.
- **실제 변경 파일·코드·설정:** PaymentCompletionService의 ApplicationEventPublisher 제거; NotificationOutboxRepository에 예약 ID 집합 조회 추가; 세 통합/E2E 테스트를 Outbox 대사로 변경; 이 기록 갱신
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 예매 확정에서 ReservationConfirmedEvent를 만들고 OutboxWriter에 enqueue하는 경로는 유지한다. Event replay E2E는 Outbox 필드로 동일 이벤트를 복원하며, 확인·중복·만료 테스트는 committed Outbox row를 기준으로 한다.
- **코드 읽기/이해 순서:** PaymentCompletionService → OutboxWriter/NotificationOutbox → NotificationOutboxRepository → ReservationConfirmationEventIntegrationTest / ReservationEmailBrokerE2ETest / NotificationQueueLoadExperimentTest
- **검증 명령·조건:** git diff --check 통과; src/main/java 및 src/test/java에서 ApplicationEventPublisher, publishEvent, Spring listener, ApplicationEvents 사용 검색 결과 없음. phase_docs.py check P3 통과(records=11). Gradle 테스트는 실행하지 않음.
- **실행 결과·관측·해석:** 코드와 테스트를 Outbox 기준으로 바꿨다. 컴파일 및 테스트 결과는 미확인; 본 변경에서 런타임 회귀를 주장하지 않는다.
- **증거(로그·run_id·커밋·메트릭):** 현재 작업 트리의 코드 diff와 phase_docs.py check P3 출력
- **남은 위험·다음 단계:** 사용자가 테스트/검증을 요청할 때 세 변경 테스트를 실행하고 결과를 별도 기록한다.


## Phase 판정

- 상태: 완료. Outbox 구현, F01~F05 및 정상 부하 SLO 회귀를 검증했다.
- 통과한 재현: P3-F01~F05. 확정 예약과 알림 원자성, Relay 복구, 동일 ID 재발행 대사 통과.
- 한계: 로컬 정상 부하 1회. OCI 동일 환경 비교와 운영 보관·정리 비용 미확인. 최초 INSERT 오류에서 관측한 HTTP 403은 수정 후 동일 트리거로 재검증해 HTTP 500을 확인했다.
- 다음 작업: P4에서 Consumer의 외부 수락 직후 장애와 응답 유실을 검증한다.
- 증거: [ADR 및 검증 결과](results/p3/outbox/decision.md) · [SLO 결과](results/p3/outbox/slo-result.json) · [원시 보관본](results/p3/outbox/p3-local-evidence.tar.gz)
