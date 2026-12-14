# P5_Exec — 구현·실험 누적 기록

> 근거: [P5.md](P5.md) · 상태: **기능 구현 및 격리 검증 완료, T09 미실행**
> 이 문서는 누적 기록입니다. 실패 기록과 이전 결정을 덮어쓰지 않습니다.

## 빠른 읽기

1. [P5.md](P5.md)의 목적·시퀀스·TC·Gate를 먼저 읽습니다.
2. 아래 작업 기록을 시간순으로 읽습니다. **결정 이유 → 변경 코드 → 실행 증거 → 결론** 순서입니다.
3. 마지막 `Phase 판정`과 미완료 항목을 확인합니다.

## 검증 현황 (실행 후 상태 갱신)

- [x] `P5-T01` — 신규 예매 6건, Email·SMS 각각 6건 수락. [결과](results/p5/channels.json)
- [x] `P5-T02` — Email 503 동안 SMS 수락 완료, SMS 오류 네 종류에서도 각 1회 수락. [결과](results/p5/channels.json)
- [x] `P5-T03` — 같은 eventId 재전달 뒤 두 채널 외부 요청 각 1회, 인앱 알림 1건. [결과](results/p5/channels.json)
- [x] `P5-T04` — 커서 페이지, 반복 읽음, 미확인 수 및 타인 읽음 HTTP 404. [결과](results/p5/inbox-api.json)
- [x] `P5-T05` — 배치·결제 만료의 실제 좌석 반환, 구독자 수신, 비구독자 0건. [결과](results/p5/seat-release.json)
- [x] `P5-T06` — 알림 처리 전 해지·재선점 및 동일 이벤트 재전달로 중복·늦은 알림 억제. [결과](results/p5/seat-release.json)
- [x] `P5-T07` — 10·60·1440분 오프셋 저장, 변경 전 큐 작업 2건 및 해지 건의 인앱 알림 0건. [결과](results/p5/sale-opening.json)
- [x] `P5-T08` — 일정 저장·Outbox 커밋 뒤 발행 직전 SIGKILL. 재기동 후 같은 작업이 복구되고 재전달 뒤 인앱 알림 1건. [결과](results/p5/sale-opening.json)
- [ ] `P5-T09` — 운영 Email/SMS 소량 발송 미실행. 실제 제공자 브리지·설정과 발송이 승인된 수신처 필요. 테스트 HTTP Gateway 및 Mailpit 수락은 검증.
- [x] `P5-T10` — 1천·1만 인앱 알림 전수 대사, 이벤트→최종 저장 지연 및 DB 카운터, 처리 전후 Queue ready 측정. [1천 명](results/p5/fanout-1000.json) · [1만 명](results/p5/fanout-10000.json) · [수신자 대사](results/p5/fanout-audit.json)

## 작업 기록

### [START] 2026-12-05 14:22:21 KST

- 계획 읽기: [P5.md](P5.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 14:24:09 KST] 채널과 인앱 작업의 영속 경계 결정

- **문제·요구사항 및 판단 이유:** P5의 네 기능을 기존 예매·결제 전이와 P3/P4 보장 위에서 구현
- **실제 변경 파일·코드·설정:** 구현 전 설계. Outbox에 인앱 이벤트를 추가하고 기존 확정 이벤트는 Email·SMS·인앱 Queue에서 소비. 별도 주소·구독·알림함·도래 일정 저장.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 일정 Claim과 Outbox INSERT를 같은 DB 트랜잭션에서 처리. 인앱은 수신자·이벤트 고유성 및 활성 구독·판매 버전 재검증. 발송 주소는 DB에서 검증된 수신처를 작업 버전과 대사.
- **코드 읽기/이해 순서:** PaymentCompletionService → ReservationExpirationService → OutboxWriter → NotificationRabbitConfig → DeliveryTransactions
- **검증 명령·조건:** P5 명세와 기존 전이·락·인가를 읽음. 실험 미실행.
- **실행 결과·관측·해석:** 결제 승인 후 예약 만료와 배치 만료의 두 좌석 반환 경로 확인. REFUNDED enum과 메서드는 있으나 호출 경로 없음. 공연 판매 시각 별도 저장 필요.
- **증거(로그·run_id·커밋·메트릭):** P5.md 및 기존 Java 코드
- **남은 위험·다음 단계:** Outbox, 연락처, 채널, 인앱 API 및 스케줄을 구현하고 격리 환경에서 검증

### [2026-12-05 14:29:53 KST] 네 가지 알림의 백엔드 경로 구현

- **문제·요구사항 및 판단 이유:** 확정 이벤트 재사용과 현재 좌석·판매 상태 재검증
- **실제 변경 파일·코드·설정:** NotificationEvent, Outbox, ReservationExpiryTransition, 연락처·Email/SMS, 알림함·구독·스케줄 및 RabbitMQ 토폴로지
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 확정 메시지를 독립 큐로 전달하고 채널별 작업에 확인된 수신처 버전을 기록. 반환 좌석과 활성 구독을 페이지마다 확인. 판매 버전과 구독 세대를 검증해 도착이 늦은 메시지를 걸러낸다.
- **코드 읽기/이해 순서:** PaymentCompletionService → OutboxRelay → 각 Consumer → NotificationInboxController
- **검증 명령·조건:** 구현 반영. 빌드·통합 검증 예정.
- **실행 결과·관측·해석:** 공연 시작과 티켓 판매 시작을 분리. 실제 연락처 인증은 신뢰된 운영 경로에서 이뤄져야 하며 일반 회원은 주소와 동의만 변경.
- **증거(로그·run_id·커밋·메트릭):** src/main/java/org/example/ticket/notification 및 P5.md
- **남은 위험·다음 단계:** 스키마 이행과 테스트 준비

### [2026-12-05 14:35:12 KST] P4 스키마 이행·이메일/SMS 독립 처리 검증

- **문제·요구사항 및 판단 이유:** 기존 이력 호환, 외부 장애 분리, 같은 이벤트 재전달에서 채널별 멱등성을 대사
- **실제 변경 파일·코드·설정:** 기존 만료 테스트는 확정 이벤트 금지와 만료/반환/환불 대기 Outbox를 검증하도록 갱신. 격리 E2E harness와 MySQL 이행 SQL 추가.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** P4로 기존 이메일 1건 수락 및 이력 적재 후 ALTER와 P5 기동. 검증 주소 없는 계정, 채널 분리, 지연·응답 유실을 시험.
- **코드 읽기/이해 순서:** results/p5/mysql-upgrade.json 및 channels.json
- **검증 명령·조건:** ./gradlew test bootJar --offline 및 P5 격리 E2E
- **실행 결과·관측·해석:** 기본 Gradle 14 통과/5 gated skip. 예매 6건 이메일/SMS 각 6회 수락. 이메일 503 시 SMS 선행 수락, 동일 확정 이벤트 재전달 오류 없음. SMS 429·503·타임아웃·수락 후 응답 유실에서 각각 수락 1회. 타인 읽음 API가 404를 반환했지만 테스트 스크립트가 HTTP 상태 필드를 잘못 읽어 중단. 필드를 고친 뒤 창구와 나머지 시나리오를 이어서 실행.
- **증거(로그·run_id·커밋·메트릭):** results/p5/{mysql-upgrade,channels}.json
- **남은 위험·다음 단계:** inbox, 좌석 반환 경합, 판매 시각 변경/크래시, 1천 및 1만 명 팬아웃 검증

### [2026-12-05 14:37:11 KST] 인앱 접근 제어와 두 좌석 반환 경로 통과

- **문제·요구사항 및 판단 이유:** 실제 만료와 결제 직전 만료에서 동일 구독 규칙이 동작하는지 확인
- **실제 변경 파일·코드·설정:** HTTP 상태를 http_status에서 읽도록 E2E 스크립트 수정, 격리된 후속 fixture로 재실행
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 실제 배치 만료 및 결제 시 만료를 주입. 소비자를 잠시 중단해 알림 생성 전에 구독 해지와 좌석 재선점을 재현.
- **코드 읽기/이해 순서:** results/p5/inbox-api.json 및 seat-release.json
- **검증 명령·조건:** verify-channels.py --remaining, 로컬 MySQL·RabbitMQ·HTTP
- **실행 결과·관측·해석:** 페이지 간 중복 없음. 타인 읽음 404, 반복 읽음의 미확인 수 감소 1건. 실제 배치 만료 구독자 1건·비구독자 0건·재전달 뒤에도 1건. 결제 시 만료 후 환불 대기, 미리 해지한 구독 0건, 재선점한 반환 좌석 알림 0건.
- **증거(로그·run_id·커밋·메트릭):** results/p5/{inbox-api,seat-release}.json
- **남은 위험·다음 단계:** 판매 알림 변경/해지/강제 종료, 1천 및 1만 명 팬아웃, 기존 SMTP 회귀

### [2026-12-05 14:38:39 KST] 판매 일정 변경·해지·강제 종료 및 팬아웃 대사 완료

- **문제·요구사항 및 판단 이유:** 이전 버전 작업 무효화와 도래 일정의 복구 및 규모별 수신자 정합성 확인
- **실제 변경 파일·코드·설정:** 판매·팬아웃 JSON과 MySQL 대사 결과 추가.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 기존 판매 작업 두 건을 큐에 넣은 뒤 일정을 변경하고 한 명 해지. 새 Outbox COMMIT 이후 발행 직전 SIGKILL. 1천/1만 구독자는 200개씩 조회.
- **코드 읽기/이해 순서:** results/p5/sale-opening.json, fanout-1000.json, fanout-10000.json, fanout-audit.json
- **검증 명령·조건:** verify-channels.py --remaining. 실제 JDI SIGKILL, 별도 MySQL 조회로 발행 건수·수신자 ID 대사.
- **실행 결과·관측·해석:** 이전 일정 2건 및 해지자 0건. 새 일정은 2차 발행 시도에 복구, 재전달 후에도 알림 1건. 1천/1만 명에 각 1000/10000개 인앱 생성, 부적격·중복 수신자 0명. 이벤트 발생→마지막 인앱 행 생성 311.868/1613.373ms. 큐 ready는 시작·끝 0건을 관측.
- **증거(로그·run_id·커밋·메트릭):** results/p5/{sale-opening,fanout-1000,fanout-10000,fanout-audit}.json
- **남은 위험·다음 단계:** 기존 SMTP 회귀와 P5 검증 Gate 정리. 운영 제공자 소량 실발송 T09는 미실행으로 기록.

### [2026-12-05 14:40:14 KST] 레거시 SMTP·비동기 회귀 및 최종 Gate

- **문제·요구사항 및 판단 이유:** P5 합류 후 기존 예매·메일 경로 보존 및 검증 상태 정리
- **실제 변경 파일·코드·설정:** P5.md, P5_Exec.md, results/p5/decision.md 및 증거 압축
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 전용 RabbitMQ와 Mailpit에서 실제 SMTP 수락 및 대사, Fake 지연 조건에서 결제 비동기 경계 확인
- **코드 읽기/이해 순서:** results/p5/smtp-regression.json과 Phase 판정
- **검증 명령·조건:** 기본 ./gradlew test bootJar --offline, 두 기존 BrokerE2ETest, phase_docs.py check P5 및 증거 SHA-256 대사
- **실행 결과·관측·해석:** 기본 14개 통과/5 gated skip. 별도 기존 SMTP·비동기 4개 통과. P5 문서 CHECK PASSED, 증거 SHA-256 일치. T09는 운영 실발송 조건이 확보될 때까지 미실행.
- **증거(로그·run_id·커밋·메트릭):** results/p5/{decision.md,smtp-regression.json,p5-local-evidence.sha256}
- **남은 위험·다음 단계:** P5 기능 및 격리 검증 종료. P6은 별도 통합 검증.

### [2026-12-05 17:03:38 KST] 압축 내 개별 증거와 Compose 설정 최종 대사

- **문제·요구사항 및 판단 이유:** 실행 종료 전에 개별 JSON과 압축본의 실제 내용 및 설정 구문 확인
- **실제 변경 파일·코드·설정:** 실행 기록 추가
- **어떻게 동작하는가(실행 흐름·트랜잭션):** SHA-256을 검증하고 압축 내 주요 JSON 6개와 개별 파일을 바이트 단위로 비교
- **코드 읽기/이해 순서:** results/p5/p5-local-evidence.sha256 및 decision.md
- **검증 명령·조건:** shasum -a 256 -c, tar -xOzf 및 cmp, docker compose config --quiet, git diff --check, phase_docs.py check P5
- **실행 결과·관측·해석:** 증거 파일 일치 및 전체 점검 통과. 테스트용 RabbitMQ·Mailpit·MySQL과 터널 종료 확인.
- **증거(로그·run_id·커밋·메트릭):** results/p5/p5-local-evidence.tar.gz 및 체크섬
- **남은 위험·다음 단계:** 자동 승인 검토 사용량 한도로 약 298MB 임시 디렉터리 삭제는 미실행. T09 운영 실발송은 별도 조건 필요.


## Phase 판정

- 상태: 기능 구현 및 격리 검증 완료.
- 통과한 TC: P5-T01~T08, T10. 기본 Gradle 14개와 기존 SMTP·결제 비동기 E2E 4개 통과.
- 미실행: P5-T09 운영 Email/SMS 소량 실발송, 실제 수신과 비용 계측. 공급자 브리지와 승인된 수신처가 필요하다.
- 측정 범위: 단일 RabbitMQ·MySQL과 테스트 Gateway에서 채널 및 기능 검증. 팬아웃은 규모별 1회 측정이다.
- 다음 작업: P6 통합 회귀는 별도 Phase로 진행한다. [P5 판정](results/p5/decision.md)
