# P1_Exec — 구현·실험 누적 기록

> 근거: [P1.md](P1.md) · 상태: **부분 완료 (2026-12-05)** · 모든 측정값은 실제 실행 후에만 기입
> 이 문서는 누적 기록입니다. 실패 기록과 이전 결정을 덮어쓰지 않습니다.

## 빠른 읽기

1. [P1.md](P1.md)의 목적·시퀀스·TC·Gate를 먼저 읽습니다.
2. 아래 작업 기록을 시간순으로 읽습니다. **결정 이유 → 변경 코드 → 실행 증거 → 결론** 순서입니다.
3. 마지막 `Phase 판정`과 미완료 항목을 확인합니다.

## 검증 현황 (실행 후 상태 갱신)

- [~] `P1-T01` — 부분: 1천/1만/5만 각 1회 정상 대사, 1만 1회 실패 기록 보존. 3회 반복과 목표 주입률 조건 미실행.
- [~] `P1-T02` — 부분: 200건에서 0/100/500ms 단일 pilot. 1만 건 및 3회 반복 미실행.
- [~] `P1-T03` — 부분: 100ms·200건에서 consumer 1/3/5 각 1회 비교. 1만 건 반복 및 자원별 계측 미실행.
- [~] `P1-T04` — 부분: 100ms·200건에서 prefetch 1/10/50 각 1회 비교. 1만 건 반복 미실행.
- [x] `P1-T05` — P0의 실제 Mailpit 100건 SMTP 결과에 더해 P1 후속 Mailpit/RabbitMQ E2E 4건 재실행 통과; 성능 측정과 분리 기록.
- [x] `P1-T06` — 모든 완료 pilot에서 Ready/Unacked 0 및 drain 시간을 기록.

## 작업 기록

### [START] 2026-12-05 00:58:07 KST

- 계획 읽기: [P1.md](P1.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 01:00:34 KST] P1 실험 설계와 진행 경계

- **문제·요구사항 및 판단 이유:** P0 완료 Gate와 실제 RabbitMQ 경로가 확인되어 P1을 시작한다. 현재 FakeEmailGateway는 in-process라 HTTP 연결·상대 응답 지연을 재현하지 않으므로 독립 Fake HTTP Gateway를 추가하고 실험 변수를 실행 시 설정하도록 한다.
- **실제 변경 파일·코드·설정:** 설계 기록만 수행. 구현 예정: 독립 Fake HTTP gateway, HTTP EmailGateway adapter, gated load test, Rabbit Prometheus sampler.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 합성 TEST_EMAIL 이벤트를 이미 CONFIRMED인 fixture 예약 ID에 연결해 기존 EmailConsumer 경로로 발행한다. source 구분, publisher confirm, HTTP 수락, delivery row, Rabbit Ready/Unacked와 drain을 runId로 대사한다.
- **코드 읽기/이해 순서:** P1.md 실험 매트릭스 → NotificationPublisher/EmailConsumer/NotificationDeliveryService → Fake HTTP Gateway → P1 load experiment
- **검증 명령·조건:** 아직 코드·부하 실행 미실행. 계획값만 있고 측정값은 입력하지 않는다.
- **실행 결과·관측·해석:** 현재 P0 broker E2E와 전체 회귀는 통과. P1 load harness 및 matrix는 아직 시작 전.
- **증거(로그·run_id·커밋·메트릭):** P0_Exec.md P0 Gate complete; P1.md T01-T06 and A-G experiment matrix
- **남은 위험·다음 단계:** HTTP gateway, concurrency/prefetch env config, load sampler/test harness를 구현하고 200건 정도의 저위험 Pilot부터 측정한다.

### [2026-12-05 01:04:59 KST] HTTP Gateway와 부하 측정 harness 구현

- **문제·요구사항 및 판단 이유:** P1의 외부 네트워크 구간을 재현하고 Consumer concurrency/prefetch를 실행 중 조절할 수 있도록 독립 gateway와 실험용 발행 테스트를 추가했다.
- **실제 변경 파일·코드·설정:** src/main/java/org/example/ticket/notification/gateway/HttpEmailGateway.java; k6/scripts/fake_email_gateway.py; NotificationDeliveryRepository.java prefix 조회; application.yml concurrency/prefetch 및 HTTP timeout/url; docker-compose.yml 변수 전달; NotificationQueueLoadExperimentTest.java
- **어떻게 동작하는가(실행 흐름·트랜잭션):** TEST_EMAIL 이벤트는 production RESERVATION_CONFIRMED와 다른 eventType 및 runPrefix를 사용하지만 같은 Email Queue/Consumer를 거친다. test listener는 independent Python ThreadingHTTPServer에 JSON POST와 Idempotency-Key를 보낸다. harness는 confirms, HTTP accepted, delivery status, Prometheus Ready/Unacked/ack counters, drain time과 consumer latency를 모아 JSON/CSV로 저장한다.
- **코드 읽기/이해 순서:** fake_email_gateway.py → HttpEmailGateway → NotificationDeliveryService → EmailConsumer → NotificationQueueLoadExperimentTest
- **검증 명령·조건:** ./gradlew compileTestJava; Python syntax check는 다음 실행에서 수행. Broker-backed load experiment는 미실행.
- **실행 결과·관측·해석:** BUILD SUCCESSFUL in 1s. 신규 production adapter와 test harness가 compile 됨. 아직 Fake HTTP Gateway 실행이나 message load 측정은 하지 않았다.
- **증거(로그·run_id·커밋·메트릭):** Gradle compileTestJava output; 신규 k6/scripts/fake_email_gateway.py and NotificationQueueLoadExperimentTest.java
- **남은 위험·다음 단계:** Fake HTTP Gateway와 RabbitMQ metrics endpoint를 띄워 200건/0ms Pilot을 실행하고 결과 JSON/CSV를 검사한다.

### [2026-12-05 01:06:34 KST] P1 첫 200건 0ms Pilot 통과

- **문제·요구사항 및 판단 이유:** P1 load test와 독립 HTTP gateway가 함께 작동하는지 먼저 확인하고, 실험 결과를 실제 파일로 남기는지를 검증했다.
- **실제 변경 파일·코드·설정:** NotificationQueueLoadExperimentTest.java; k6/scripts/fake_email_gateway.py; docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p1/p1-248bb8192652.json and CSV
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 200개의 eventType=TEST_EMAIL 메시지를 RabbitMQ로 발행하고 correlated confirm을 수집했다. Consumer는 0ms Fake HTTP Gateway에 POST한 뒤 ACCEPTED delivery를 저장하고 ACK했다. Prometheus Ready/Unacked와 global received-confirm/ack counter를 동시 샘플링했다.
- **코드 읽기/이해 순서:** NotificationQueueLoadExperimentTest summary JSON → per-event CSV → fake_gateway.jsonl → RabbitMQ metrics
- **검증 명령·조건:** NOTIFICATION_PERF=true NOTIFICATION_LOAD_COUNT=200 NOTIFICATION_LOAD_DELAY_MS=0 NOTIFICATION_CONSUMER_CONCURRENCY=3 NOTIFICATION_CONSUMER_PREFETCH=10 RABBITMQ_PORT=25672 NOTIFICATION_RABBIT_METRICS_URL=http://127.0.0.1:25692/metrics NOTIFICATION_FAKE_GATEWAY_URL=http://127.0.0.1:18181 NOTIFICATION_HTTP_GATEWAY_URL=http://127.0.0.1:18181/send ./gradlew test --tests org.example.ticket.notification.NotificationQueueLoadExperimentTest --rerun-tasks
- **실행 결과·관측·해석:** BUILD SUCCESSFUL. 200/200 publisher confirms ACK, HTTP gateway accepted 200, database delivery rows ACCEPTED 200, Rabbit global acknowledged/received-confirm deltas 200/200, returned 0, final ready/unacked 0. Publish 926ms (~216/s); confirm p50/p95/p99 32/73/92ms; consumer processing p50/p95/p99 5/13/22ms; event-to-accept p50/p95/p99 47/82/115ms; drain 301ms. 12 metrics samples, sampled peak Ready/Unacked 0; no claim about higher-volume peaks.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-248bb8192652.json; results/p1/p1-248bb8192652.csv; results/p1/fake_gateway.jsonl; Gradle XML TEST-org.example.ticket.notification.NotificationQueueLoadExperimentTest.xml
- **남은 위험·다음 단계:** Use the passing pilot harness to run 1000/10000/50000 at 0ms and a small 100/500ms delay matrix; compare one-variable-at-a-time consumer and prefetch settings.

### [2026-12-05 01:07:11 KST] P1 1000건 0ms baseline

- **문제·요구사항 및 판단 이유:** P1-T01의 첫 규모별 발행량 1000건을 Pilot과 동일 설정으로 측정했다.
- **실제 변경 파일·코드·설정:** 실험 산출물 docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p1/p1-6f08aab4f30c.json and CSV
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 동일 TEST_EMAIL queue 경로를 통해 발행·confirm·HTTP gateway 처리·delivery 저장·consumer ACK를 완료하고 Prometheus/global ack 카운터로 대사했다.
- **코드 읽기/이해 순서:** p1-6f08aab4f30c.json → matching CSV → NotificationQueueLoadExperimentTest XML
- **검증 명령·조건:** NOTIFICATION_PERF=true NOTIFICATION_LOAD_COUNT=1000 NOTIFICATION_LOAD_DELAY_MS=0 NOTIFICATION_CONSUMER_CONCURRENCY=3 NOTIFICATION_CONSUMER_PREFETCH=10 RABBITMQ_PORT=25672 ./gradlew test --tests org.example.ticket.notification.NotificationQueueLoadExperimentTest --rerun-tasks
- **실행 결과·관측·해석:** BUILD SUCCESSFUL. 1000/1000 confirm, fake HTTP accepted, DB ACCEPTED and Rabbit ack; return 0; Ready/Unacked at end 0. publish 1787ms (~560/s); confirm p50/p95/p99 19/34/58ms; consumer processing p50/p95/p99 3/8/11ms; event-to-accept p50/p95/p99 219/283/293ms; drain 398ms. sampled peak Ready/Unacked 0 over 22 metric scrapes.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-6f08aab4f30c.json and CSV; Gradle XML
- **남은 위험·다음 단계:** 10k and 50k at 0ms are next. 0ms actual rate exceeded the 200 message/s pilot due run variance; continue recording achieved rates rather than assume configured rate.

### [2026-12-05 01:12:13 KST] P1 10000건 pilot에서 DLQ 2건으로 drain 실패

- **문제·요구사항 및 판단 이유:** 10000건/0ms run은 publish confirm은 모두 ACK됐지만, 10000개를 전부 수락했다고 확인하기 전에 두 메시지가 dead-letter queue로 이동해 실험을 성공 처리할 수 없었다.
- **실제 변경 파일·코드·설정:** 결과 파일 완성 전 중단됨. fake_gateway.jsonl에 runPrefix p1-35a6a2bd2e23의 게이트웨이 요청 기록 9998건 보존.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** RabbitMQ global received-confirm 증가량은 run의 10000건과 맞았지만, consumer가 두 메시지를 DLQ로 NACK해 ACCEPTED row가 9998건에서 멈췄다. 격리 broker에서 DLQ payload를 ack_requeue_true로 읽었고 eventId는 p1-35a6a2bd2e23-03303 및 p1-35a6a2bd2e23-09817이었다. failureType은 당시 H2 test context 종료 전 조회하지 못했다.
- **코드 읽기/이해 순서:** NotificationQueueLoadExperimentTest → EmailConsumer NACK → notification.email.dlq → fake_gateway.jsonl
- **검증 명령·조건:** NOTIFICATION_PERF=true NOTIFICATION_LOAD_COUNT=10000 NOTIFICATION_LOAD_DELAY_MS=0 NOTIFICATION_CONSUMER_CONCURRENCY=3 NOTIFICATION_CONSUMER_PREFETCH=10 RABBITMQ_PORT=25672 ./gradlew test --tests org.example.ticket.notification.NotificationQueueLoadExperimentTest --rerun-tasks
- **실행 결과·관측·해석:** 실험 실패/중단. 9998 HTTP accepted, 2 messages DLQ, global queue ready=2/unacked=0. 해당 시점에 Gradle test를 중단해 summary JSON/CSV가 생성되지 않았고 처리 p95/drain은 미확인이다. 임의 성공 수치로 대체하지 않는다.
- **증거(로그·run_id·커밋·메트릭):** results/p1/fake_gateway.jsonl; RabbitMQ detailed queue metrics showed notification.email.dlq ready=2 and notification.email ready=0; rabbitmqadmin read-and-requeued the two payloads without deleting them
- **남은 위험·다음 단계:** RabbitMQ per-queue metrics를 사용하도록 harness를 바꾸고 FAILED delivery와 failureType을 terminal condition에 포함해 원인을 출력한다. DLQ에 남은 두 synthetic payload는 기록 후 격리 test stack에서 제거해 다음 run을 깨끗하게 시작한다.

### [2026-12-05 01:14:15 KST] DLQ 원인을 드러내도록 harness 보강

- **문제·요구사항 및 판단 이유:** 10k run에서 두 메시지가 DLQ로 빠졌고 전역 queue gauge는 source queue와 DLQ를 구분하지 못했다. 다음 실행은 per-queue metrics와 FAILED row/failureType을 기록해 실패를 빨리 분류하게 한다.
- **실제 변경 파일·코드·설정:** NotificationQueueLoadExperimentTest.java: detailed Prometheus per-queue Ready/Unacked/DLQ gauge, terminal ACCEPTED/FAILED 대기, failureType/CSV 기록; P1 JSON summary includes accepted/failed and DLQ; Rabbit detailed metrics URL input
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 하네스는 queue_coarse_metrics에서 notification.email 및 notification.email.dlq를 각각 읽고, 모두 처리된 뒤 실패 delivery row를 요약·보존한다. DLQ가 생기면 성공 경로로 처리하지 않고 failureType, queue depth, HTTP accepted, ACK 차이를 남긴다.
- **코드 읽기/이해 순서:** P1 failed run record → Rabbit detailed metrics → NotificationDelivery failureType → updated harness
- **검증 명령·조건:** ./gradlew compileTestJava 예정; 재실험은 격리 DLQ 정리 후 실행 예정.
- **실행 결과·관측·해석:** 수정 반영. compile 및 재실행은 아직 미확인.
- **증거(로그·run_id·커밋·메트릭):** isolated RabbitMQ detailed metrics showed notification.email ready=0 and notification.email.dlq ready=2; prior payload IDs recorded above
- **남은 위험·다음 단계:** compileTestJava로 harness를 확인한 뒤 이 두 synthetic DLQ 메시지만 격리 stack에서 제거하고 10k 진단 run을 다시 수행한다.

### [2026-12-05 01:14:26 KST] DLQ 진단 harness compile 통과

- **문제·요구사항 및 판단 이유:** Per-queue metrics와 terminal delivery failure 기록 변경의 Java/API 호환성을 확인했다.
- **실제 변경 파일·코드·설정:** NotificationQueueLoadExperimentTest.java; NotificationDeliveryRepository.java
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Gradle test source compilation checks Spring RabbitTemplate, JPA derived query names, Java HTTP metrics sampler, and artifact writer signatures.
- **코드 읽기/이해 순서:** NotificationQueueLoadExperimentTest → NotificationDeliveryRepository derived queries → RabbitMQ detailed metrics parser
- **검증 명령·조건:** ./gradlew compileTestJava
- **실행 결과·관측·해석:** BUILD SUCCESSFUL in 977ms. Broker-backed diagnostic rerun remains pending.
- **증거(로그·run_id·커밋·메트릭):** Gradle console compileTestJava BUILD SUCCESSFUL
- **남은 위험·다음 단계:** Clear only the two previously recorded synthetic DLQ messages and rerun 10000 messages to capture status, failure type, and per-queue drain.

### [2026-12-05 01:15:33 KST] Per-queue 진단 compile 통과 및 DLQ reset

- **문제·요구사항 및 판단 이유:** 진단 harness에 per-queue detailed gauge와 failure row 출력이 추가되어 다시 재현할 준비가 됐다.
- **실제 변경 파일·코드·설정:** NotificationQueueLoadExperimentTest.java per-queue sampler, FAILED/PENDING status report, result artifact fields; isolated test RabbitMQ DLQ was reset after recording two synthetic event IDs
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Rabbit detailed metrics separate notification.email from notification.email.dlq. The two known synthetic payloads were then purged from only the isolated notification test queue; both queue Ready/Unacked counters now read zero.
- **코드 읽기/이해 순서:** P1_Exec failure record → detailed queue metrics endpoint → updated load test
- **검증 명령·조건:** ./gradlew compileTestJava; ssh imticket rabbitmqadmin purge queue name=notification.email.dlq; detailed Prometheus per-queue metrics
- **실행 결과·관측·해석:** BUILD SUCCESSFUL in 870ms. Both notification.email and notification.email.dlq show Ready=0, Unacked=0, Consumers=0 before the next app test starts.
- **증거(로그·run_id·커밋·메트릭):** Gradle compileTestJava; rabbitmqctl list_queues and /metrics/detailed?family=queue_coarse_metrics output
- **남은 위험·다음 단계:** Rerun 10000/0ms with early DLQ detection; capture ACCEPTED/FAILED/PENDING rows, provider accepted count and detailed queue drain.

### [2026-12-05 01:17:36 KST] P1 10000건 재실행에서 Fake HTTP 연결 reset 2건

- **문제·요구사항 및 판단 이유:** per-queue diagnostics captured the complete delivery breakdown. The listener reached the fake provider for 9998 items; two requests failed with TCP connection reset and were dead-lettered.
- **실제 변경 파일·코드·설정:** results/p1/p1-343b2041fc23.json and CSV; results/p1/fake_gateway.jsonl now contains the 9998 provider request records; k6/scripts/fake_email_gateway.py updated to HTTP/1.1 keep-alive
- **어떻게 동작하는가(실행 흐름·트랜잭션):** RabbitMQ confirmed all 10000 publications. The two failures were in HttpEmailGateway.send and the nested cause was IOException: HTTP/1.1 header parser received no bytes, caused by SocketException Connection reset. Those event IDs were absent from fake gateway request logs. Detailed per-queue sampling observed max Unacked 26 with concurrency=3/prefetch=10; 9998 provider accepts, database ACCEPTED, and Rabbit ACKs matched.
- **코드 읽기/이해 순서:** P1 result JSON → Gradle XML cause stack → HttpEmailGateway → Fake HTTP Handler protocol → Rabbit DLQ
- **검증 명령·조건:** NOTIFICATION_PERF=true NOTIFICATION_LOAD_COUNT=10000 NOTIFICATION_LOAD_DELAY_MS=0 NOTIFICATION_CONSUMER_CONCURRENCY=3 NOTIFICATION_CONSUMER_PREFETCH=10 with Rabbit detailed metrics and independent Fake HTTP Gateway
- **실행 결과·관측·해석:** FAIL, not a completed 10k run: 10000 publisher confirms, 9998 gateway accepts and ACKs, two FAILED rows with IllegalStateException wrapper, 2 dead-lettered, 0 duplicate HTTP calls. Publish 17493ms (~572/s); confirm p50/p95/p99 26/51/78ms; delivery processing p50/p95/p99 1/3/5ms; event-to-accept 29/61/79ms; observed max Unacked 26; DLQ prevents claiming successful reconciliation.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-343b2041fc23.json; matching CSV; Gradle XML with Connection reset causes; detailed Rabbit queue metrics and message IDs p1-343b2041fc23-00072 / 09703
- **남은 위험·다음 단계:** The independent Python fake server previously used HTTP/1.0 close-per-request. Switch it to HTTP/1.1 persistent connections, restart it, clear only the two recorded synthetic DLQ rows, and rerun 10k before comparing.

### [2026-12-05 01:18:58 KST] P1 10000건 baseline 재실행 통과

- **문제·요구사항 및 판단 이유:** HTTP/1.1 keep-alive가 적용된 후 동일한 10000건/0ms 조건을 다시 실행해 이전 TCP reset이 재현되는지 확인했다.
- **실제 변경 파일·코드·설정:** results/p1/p1-f3a729eced5e.json and CSV; results/p1/fake_gateway.jsonl; k6/scripts/fake_email_gateway.py now serves persistent HTTP/1.1
- **어떻게 동작하는가(실행 흐름·트랜잭션):** TEST_EMAIL 10000개를 persistent HTTP connections로 처리했다. all confirms, gateway accept, delivery ACCEPTED, and broker ack counters reconciled; per-queue metrics report source and DLQ empty after completion.
- **코드 읽기/이해 순서:** P1 prior failure record → fake gateway HTTP/1.1 change → p1-f3a729eced5e.json/CSV
- **검증 명령·조건:** NOTIFICATION_PERF=true NOTIFICATION_LOAD_COUNT=10000 NOTIFICATION_LOAD_DELAY_MS=0 NOTIFICATION_CONSUMER_CONCURRENCY=3 NOTIFICATION_CONSUMER_PREFETCH=10 with Rabbit basic and detailed metrics, localhost fake gateway HTTP/1.1
- **실행 결과·관측·해석:** BUILD SUCCESSFUL. 10000/10000 confirms, HTTP accepts, ACCEPTED rows, and Rabbit ACKs; 0 failed/duplicate/DLQ. publish 17408ms (~574.5/s); confirm p50/p95/p99 26/50/73ms; consumer processing p50/p95/p99 1/4/7ms; event-to-accept p50/p95/p99 30/183/222ms; max Unacked 26; Ready peak 0 in 178 samples; drain 446ms. The earlier two Connection reset errors were not reproduced after the HTTP/1.1 server change.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-f3a729eced5e.json and CSV; Gradle XML TEST-org.example.ticket.notification.NotificationQueueLoadExperimentTest.xml; fake gateway JSONL
- **남은 위험·다음 단계:** Attempt 50000/0ms once at 3/10, then run bounded 100/500ms and concurrency/prefetch pilots. Planned three repeats and high-delay 10000 runs remain unmeasured until pilots establish sustainable duration.

### [2026-12-05 01:19:23 KST] HTTP Gateway 성공 로그 수준 조정

- **문제·요구사항 및 판단 이유:** 10k run에선 성공 요청마다 INFO 로그가 남아 50k 실험의 로그 I/O와 원시 XML을 불필요하게 키울 수 있어 success log를 DEBUG로 낮췄다. 실패는 계속 ERROR로 보존된다.
- **실제 변경 파일·코드·설정:** src/main/java/org/example/ticket/notification/gateway/HttpEmailGateway.java success log INFO → DEBUG
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Gateway request outcome counters/timer는 유지하고 per-message success detail은 DEBUG에만 출력한다. transport failure와 non-2xx는 exception 흐름에서 ERROR로 보존된다.
- **코드 읽기/이해 순서:** HttpEmailGateway.send → MeterRegistry counters/timer → failed request exception handling
- **검증 명령·조건:** ./gradlew compileJava
- **실행 결과·관측·해석:** BUILD SUCCESSFUL in 767ms. No load rerun after the log-level change yet.
- **증거(로그·run_id·커밋·메트릭):** Gradle console compileJava BUILD SUCCESSFUL
- **남은 위험·다음 단계:** Run 50000 at 0ms once at 3 consumers/prefetch10, capturing actual publish rate, peak Unacked, accepted, ACK, and drain.

### [2026-12-05 01:21:52 KST] P1 50000건 0ms baseline 통과

- **문제·요구사항 및 판단 이유:** P1-T01 maximum planned volume was attempted once after the 10000 run passed and the fake gateway moved to HTTP/1.1 keep-alive.
- **실제 변경 파일·코드·설정:** results/p1/p1-11111b813a85.json and CSV; results/p1/fake_gateway.jsonl; HttpEmailGateway success logs set DEBUG
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 50000 synthetic TEST_EMAIL messages used the same durable email queue, 3 consumers/prefetch10, independent 0ms HTTP gateway, correlated confirms and per-queue detailed Rabbit metrics. All delivery rows and Rabbit ACK counters reconciled.
- **코드 읽기/이해 순서:** p1-11111b813a85.json → CSV → fake gateway JSONL → NotificationQueueLoadExperimentTest result XML
- **검증 명령·조건:** NOTIFICATION_PERF=true NOTIFICATION_LOAD_COUNT=50000 NOTIFICATION_LOAD_DELAY_MS=0 NOTIFICATION_CONSUMER_CONCURRENCY=3 NOTIFICATION_CONSUMER_PREFETCH=10 with Rabbit Prometheus detailed metrics and HTTP/1.1 Fake Gateway
- **실행 결과·관측·해석:** BUILD SUCCESSFUL in 1m36s. 50000/50000 publisher confirms, HTTP accepted, ACCEPTED delivery rows, and Rabbit ACKs; return, failures, duplicates, and DLQ all 0. Publish 87366ms (~572.3/s); confirm p50/p95/p99 27/51/79ms; consumer processing p50/p95/p99 0/2/4ms; event-to-accept p50/p95/p99 26/52/76ms; sampled max Unacked 26, Ready 0 in 878 samples; drain 505ms. One run only, not three planned repetitions.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-11111b813a85.json and CSV; Gradle XML TEST-org.example.ticket.notification.NotificationQueueLoadExperimentTest.xml; gateway JSONL
- **남은 위험·다음 단계:** Run 200-message 100ms and 500ms pilots, then vary consumer and prefetch one variable at a time at 100ms. Use these runs to estimate sustainable drain time and bottleneck changes.

### [2026-12-05 01:22:43 KST] P1 200건 100ms delay baseline

- **문제·요구사항 및 판단 이유:** P1-T02's 100ms fake gateway condition was measured at the initial 3 consumers/prefetch10 configuration.
- **실제 변경 파일·코드·설정:** results/p1/p1-b33d98099009.json and CSV; results/p1/fake_gateway.jsonl
- **어떻게 동작하는가(실행 흐름·트랜잭션):** The independent gateway delayed each HTTP send by 100ms. Three consumers processed messages concurrently; per-queue Ready/Unacked was sampled every 100ms while the load ran.
- **코드 읽기/이해 순서:** p1-b33d98099009.json → per-event CSV → fake gateway request log
- **검증 명령·조건:** NOTIFICATION_PERF=true NOTIFICATION_LOAD_COUNT=200 NOTIFICATION_LOAD_DELAY_MS=100 NOTIFICATION_CONSUMER_CONCURRENCY=3 NOTIFICATION_CONSUMER_PREFETCH=10 with Rabbit detailed metrics and independent HTTP gateway
- **실행 결과·관측·해석:** BUILD SUCCESSFUL. 200/200 confirm, HTTP accepts, accepted rows and ACK; zero failed/duplicate/DLQ. publish 718ms; confirm p50/p95/p99 23/55/70ms; consumer processing p50/p95/p99 112/125/179ms; max Ready 80, max Unacked 30; E2E p50/p95/p99 3455/6878/7129ms; queue drain 7958ms. The local DB/business fixture is not part of this measured latency range; event-to-accept includes queue wait from serial publishing.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-b33d98099009.json and CSV; Gradle XML; fake gateway JSONL
- **남은 위험·다음 단계:** Run 200 messages at 500ms to measure the larger worker/service-time effect, then compare consumer concurrency and prefetch one variable at a time at 100ms.

### [2026-12-05 01:24:10 KST] P1 200건 500ms delay baseline

- **문제·요구사항 및 판단 이유:** P1-T02's 500ms fake provider delay estimates the consumer service-time ceiling at the default concurrency before varying worker settings.
- **실제 변경 파일·코드·설정:** results/p1/p1-a1bc182146d7.json and CSV; results/p1/fake_gateway.jsonl
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 200 synthetic events were injected while three consumers each waited about 500ms on the independent HTTP gateway. Ready/Unacked were sampled per queue and completion was counted from delivery row update times.
- **코드 읽기/이해 순서:** p1-a1bc182146d7.json → per-event CSV → notification.email detailed gauges
- **검증 명령·조건:** NOTIFICATION_PERF=true NOTIFICATION_LOAD_COUNT=200 NOTIFICATION_LOAD_DELAY_MS=500 NOTIFICATION_CONSUMER_CONCURRENCY=3 NOTIFICATION_CONSUMER_PREFETCH=10 with isolated RabbitMQ and Fake HTTP Gateway
- **실행 결과·관측·해석:** BUILD SUCCESSFUL. 200/200 confirms/accepted/ACK, no failed, duplicate or DLQ. publish 863ms; confirm p50/p95/p99 26/66/75ms; consumer processing p50/p95/p99 516/522/532ms; max Ready 154, max Unacked 30; E2E p50/p95/p99 17254/32574/33626ms; drain 35602ms. Gateway delay dominates completion time and queue wait at this pilot size.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-a1bc182146d7.json and CSV; Gradle test XML; fake gateway JSONL
- **남은 위험·다음 단계:** Compare concurrency 1/3/5 and prefetch 1/10/50 at 100ms using 200 messages per pilot; keep the other variable fixed for each comparison.

### [2026-12-05 02:48:48 KST] P1 200건 consumer 동시성 1 Pilot

- **문제·요구사항 및 판단 이유:** 3/10 기준에서 consumer concurrency만 1로 낮춰 100ms gateway 조건의 처리량·대기를 비교했다.
- **실제 변경 파일·코드·설정:** 결과 JSON/CSV: results/p1/p1-8dbba0536f31.json, .csv
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 200 TEST_EMAIL을 1 consumer로 처리; publisher confirm, HTTP accept, delivery row, Rabbit ACK와 Ready/Unacked를 대사.
- **코드 읽기/이해 순서:** NotificationQueueLoadExperimentTest → p1-8dbba0536f31.json/CSV → fake_gateway.jsonl
- **검증 명령·조건:** NOTIFICATION_LOAD_COUNT=200 NOTIFICATION_LOAD_DELAY_MS=100 CONCURRENCY=1 PREFETCH=10; 격리 RabbitMQ와 독립 HTTP gateway
- **실행 결과·관측·해석:** BUILD SUCCESSFUL; 200/200 confirm·accept·ACCEPTED·ACK. publish 796ms; confirm p50/95/99 24/62/72ms; consumer 114/120/121ms; 최대 Ready/Unacked 159/10; event-to-accept p50/95/99 11449/21852/22729ms; drain 23364ms; 실패·DLQ 0.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-8dbba0536f31.json and CSV; Gradle XML; gateway JSONL
- **남은 위험·다음 단계:** concurrency 3/5와 비교. run은 각 1회이며 통계적 반복 아님.

### [2026-12-05 02:48:48 KST] P1 200건 consumer 동시성 5 Pilot

- **문제·요구사항 및 판단 이유:** 3/10 기준에서 consumer concurrency만 5로 높여 100ms gateway 조건의 처리량·대기를 비교했다.
- **실제 변경 파일·코드·설정:** 결과 JSON/CSV: results/p1/p1-8b6bb596a219.json, .csv
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 200 TEST_EMAIL을 5 consumer로 처리하고 provider·DB·Rabbit 대사 및 queue gauge를 수집.
- **코드 읽기/이해 순서:** NotificationQueueLoadExperimentTest → p1-8b6bb596a219.json/CSV → fake_gateway.jsonl
- **검증 명령·조건:** NOTIFICATION_LOAD_COUNT=200 NOTIFICATION_LOAD_DELAY_MS=100 CONCURRENCY=5 PREFETCH=10; 격리 RabbitMQ와 독립 HTTP gateway
- **실행 결과·관측·해석:** BUILD SUCCESSFUL; 200/200 confirm·accept·ACCEPTED·ACK. publish 700ms; confirm p50/95/99 22/54/65ms; consumer 109/112/117ms; 최대 Ready/Unacked 0/40; event-to-accept p50/95/99 1827/3606/3787ms; drain 5708ms; 실패·DLQ 0.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-8b6bb596a219.json and CSV; Gradle XML; gateway JSONL
- **남은 위험·다음 단계:** concurrency 1/3 결과와 비교하되 낮은 작업량과 1회 run 한계를 유지한다.

### [2026-12-05 02:48:48 KST] P1 200건 prefetch 1 Pilot

- **문제·요구사항 및 판단 이유:** 3 consumer/100ms 조건에서 prefetch만 1로 낮춰 미확인 작업 수와 drain 변화를 관찰했다.
- **실제 변경 파일·코드·설정:** 결과 JSON/CSV: results/p1/p1-1dd19319fd04.json, .csv
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 동일한 200개 synthetic email 작업을 prefetch 1 설정으로 발행·소비하고 Rabbit detailed metrics를 수집.
- **코드 읽기/이해 순서:** NotificationQueueLoadExperimentTest → p1-1dd19319fd04.json/CSV → Rabbit queue gauges
- **검증 명령·조건:** NOTIFICATION_LOAD_COUNT=200 NOTIFICATION_LOAD_DELAY_MS=100 CONCURRENCY=3 PREFETCH=1; 격리 RabbitMQ와 독립 HTTP gateway
- **실행 결과·관측·해석:** BUILD SUCCESSFUL; 200/200 confirm·accept·ACCEPTED·ACK. publish 751ms; confirm p50/95/99 23/56/65ms; consumer 112/120/152ms; 최대 Ready/Unacked 124/3; event-to-accept p50/95/99 4151/8251/8607ms; drain 10860ms; 실패·DLQ 0.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-1dd19319fd04.json and CSV; Gradle XML; gateway JSONL
- **남은 위험·다음 단계:** prefetch 10/50 결과와 비교. 현재 각 설정 1회만 측정했다.

### [2026-12-05 02:48:48 KST] P1 200건 prefetch 50 Pilot

- **문제·요구사항 및 판단 이유:** 3 consumer/100ms 조건에서 prefetch만 50으로 높여 in-flight와 대기열 변화를 관찰했다.
- **실제 변경 파일·코드·설정:** 결과 JSON/CSV: results/p1/p1-7c74b53157a7.json, .csv
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 동일한 200개 synthetic email 작업을 prefetch 50 설정으로 처리하고 publisher/provider/DB/Rabbit 수치를 대사.
- **코드 읽기/이해 순서:** NotificationQueueLoadExperimentTest → p1-7c74b53157a7.json/CSV → Rabbit queue gauges
- **검증 명령·조건:** NOTIFICATION_LOAD_COUNT=200 NOTIFICATION_LOAD_DELAY_MS=100 CONCURRENCY=3 PREFETCH=50; 격리 RabbitMQ와 독립 HTTP gateway
- **실행 결과·관측·해석:** BUILD SUCCESSFUL; 200/200 confirm·accept·ACCEPTED·ACK. publish 659ms; confirm p50/95/99 21/51/59ms; consumer 110/121/123ms; 최대 Ready/Unacked 0/101; event-to-accept p50/95/99 3411/6697/6960ms; drain 8384ms; 실패·DLQ 0. Prefetch 10보다 Ready는 낮았지만 Unacked peak가 높았고 drain은 약간 길었다.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-7c74b53157a7.json and CSV; Gradle XML; gateway JSONL
- **남은 위험·다음 단계:** prefetch 1/10 결과와 비교하고 P1 전체는 부분 완료로 닫는다.

### [2026-12-05 02:50:32 KST] P1 결과 종합 및 부분 완료 판정

- **문제·요구사항 및 판단 이유:** 측정된 표본을 비교해 이메일 worker와 queue 동작을 설명하고, 계획 matrix와 실제 수행 범위를 분리해 기록한다.
- **실제 변경 파일·코드·설정:** docs/imticket_notification_Phases_P0-P6_v2/docs/notification/P1_Exec.md; results/p1 JSON/CSV 10개
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 0ms 1000/10000/50000건 및 100ms 200건 동시성·prefetch 비교, 500ms 200건을 각각 단일 run으로 대사했다. HTTP Fake Gateway 요청 로그, DB delivery row, publisher confirm, Rabbit ACK, Ready/Unacked, drain이 모두 교차 확인됐다.
- **코드 읽기/이해 순서:** P1.md matrix → P1_Exec.md 실행 기록 → results/p1/p1-*.json/CSV → NotificationQueueLoadExperimentTest
- **검증 명령·조건:** 200개 pilot별 NOTIFICATION_PERF gated Gradle test; 1000/10000/50000 0ms; 200개 100/500ms 및 c1/3/5, p1/10/50. 각 조건의 횟수 1회.
- **실행 결과·관측·해석:** 모든 성공 run은 confirm/HTTP accept/ACCEPTED row/ACK 수가 목표와 일치하고 DLQ 0. 0ms 발행은 1000건 약 560/s, 10000건 약 575/s, 50000건 약 572/s로 이 harness의 serial publisher가 만든 관측률이다. 100ms에서 3/10 drain 7.958s, 동시성 1/3/5는 23.364/7.958/5.708s, prefetch 1/10/50은 10.860/7.958/8.384s였다. prefetch 1/10/50의 max Unacked는 3/30/101. 500ms·3/10에서는 drain 35.602s. 이는 작은 200건 표본에서 gateway 지연과 consumer 동시성이 drain을 좌우함을 보이나 안정 TPS나 서비스 SLA로 일반화할 수 없다.
- **증거(로그·run_id·커밋·메트릭):** results/p1/p1-11111b813a85.json; p1-f3a729eced5e.json; p1-b33d98099009.json; p1-a1bc182146d7.json; p1-8dbba0536f31.json; p1-8b6bb596a219.json; p1-1dd19319fd04.json; p1-7c74b53157a7.json; 실패 결과 p1-343b2041fc23.json 보존; phase_docs.py check P1
- **남은 위험·다음 단계:** 부분 완료. 미실행: 각 조건 3회, 목표율 입력/정밀 pace, 10k 100/500ms와 10k 설정 변경 matrix, 자원별 CPU/DB/I/O 분리. 이후 P2 실측과 겹치지 않도록 실행 조건·환경을 먼저 고정.

### [2026-12-05 02:52:39 KST] P1 변경 뒤 P0 broker E2E와 전체 회귀 통과

- **문제·요구사항 및 판단 이유:** P1에서 production HTTP EmailGateway와 consumer 설정을 바꿨으므로 실제 SMTP 경로와 예약·결제 전체 테스트를 다시 확인했다.
- **실제 변경 파일·코드·설정:** 변경 없음; 기존 P1 구현 및 P0 E2E 테스트 실행
- **어떻게 동작하는가(실행 흐름·트랜잭션):** NOTIFICATION_E2E=true에서 H2 test app이 실제 격리 RabbitMQ로 publish하고 Mailpit SMTP를 거치는 3개 E2E, 별도 3초 지연 HTTP 응답 테스트를 실행한 뒤 일반 전체 Gradle suite를 별도 실행했다.
- **코드 읽기/이해 순서:** ReservationEmailBrokerE2ETest; ReservationHttpLatencyBrokerE2ETest; build/test-results/test/TEST-*.xml
- **검증 명령·조건:** NOTIFICATION_E2E=true RABBITMQ_PORT=25672 MAIL_PORT=11025 NOTIFICATION_E2E_MAILPIT_URL=http://127.0.0.1:18026 ./gradlew test --tests org.example.ticket.notification.ReservationEmailBrokerE2ETest --tests org.example.ticket.notification.ReservationHttpLatencyBrokerE2ETest --rerun-tasks; then ./gradlew test --rerun-tasks
- **실행 결과·관측·해석:** 두 명령 모두 BUILD SUCCESSFUL. Broker E2E 범위의 4개 테스트 통과. 전체 회귀 XML 합계: 7 suites, 15 tests, failures=0, errors=0, skipped=5 (NOTIFICATION_E2E 및 NOTIFICATION_PERF gated class). E2E run은 격리 RabbitMQ/Mailpit을 사용했으며 기존 OCI app/DB 컨테이너는 변경하지 않았다.
- **증거(로그·run_id·커밋·메트릭):** Gradle console output; build/test-results/test XML (전체 회귀 결과); P0_Exec.md P0-T01~T07 기존 broker evidence
- **남은 위험·다음 단계:** P1 Gate에서 P0 E2E 회귀 완료 표시. P2는 동일한 서버 앱·MySQL·Prometheus·RabbitMQ 환경에서 예약 기준선과 합성 Email 부하를 시간 동기화해야 하며 별도 서버 조정이 필요하다.

### [2026-12-05 03:00:35 KST] P1 측정 요약표 작성

- **문제·요구사항 및 판단 이유:** 조건별 단일 실행 결과를 비교하고 재현용 원시 JSON/CSV 경로를 한 곳에서 찾을 수 있도록 요약 표를 작성했다.
- **실제 변경 파일·코드·설정:** docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p1/summary.md
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 원시 결과 JSON의 publishMs, p50/p95/p99, Ready/Unacked, drain 값을 설정별 표로 정리하고 측정 한계와 실패 이력을 붙였다.
- **코드 읽기/이해 순서:** results/p1/summary.md → 해당 run JSON/CSV → P1_Exec.md
- **검증 명령·조건:** 원시 JSON 10개와 P1_Exec 실행 기록 대조; 별도 테스트 실행 없음.
- **실행 결과·관측·해석:** 0ms 규모별 200/1000/10000/50000, 100ms consumer 1/3/5 및 prefetch 1/10/50, 500ms 지연 200건을 한 표로 정리했다. 이 표는 각 1회 pilot의 비교이며 통계적 반복 결과가 아니다.
- **증거(로그·run_id·커밋·메트릭):** docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p1/summary.md 및 연결된 원시 JSON/CSV
- **남은 위험·다음 단계:** P1 상태 부분 완료. P2는 OCI 앱에 P0 알림 코드가 없어 격리 test stack 실행 여부 확인이 필요하다.

### [2026-12-05 03:12:39 KST] 독립 검증으로 큐 관측값 해석 보완

- **문제·요구사항 및 판단 이유:** 사용자가 별도 에이전트로 이전 실험의 코드와 증거를 검증하도록 요청했다.
- **실제 변경 파일·코드·설정:** results/p1/summary.md
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 성공 CSV의 예정 ID, 게이트웨이 202 ID 집합, 지연 백분위 및 발행률을 원본에서 재계산했다.
- **코드 읽기/이해 순서:** P1 JSON/CSV → fake_gateway.jsonl → NotificationQueueLoadExperimentTest
- **검증 명령·조건:** 읽기 전용 독립 대사. 실험 재실행 없음.
- **실행 결과·관측·해석:** 성공 10회 62,400건의 유일 ID와 백분위 일치. Ready 및 Unacked는 샘플 최대치이며 drain 수치는 빈 큐 확인 지연이다. 10k HTTP reset은 keep-alive 변경 이후 관찰되지 않았다.
- **증거(로그·run_id·커밋·메트릭):** results/p1/summary.md 및 원시 JSON/CSV
- **남은 위험·다음 단계:** P2에서는 management CLI의 종료 큐 수와 Prometheus의 샘플을 구분한다.


## Phase 판정

- 상태: 부분 완료
- 통과한 TC: P1-T05, P1-T06 (P1-T01~T04는 pilot 범위만 확인)
- 부분/미실행 TC: P1-T01~T04 — 각 조건 3회, 목표율 입력, 10k 지연·동시성·prefetch matrix 및 CPU/DB/I/O 병목 분리 계측 미실행
- 기록된 실패: p1-35a6a2bd2e23 미완료; p1-343b2041fc23에서 HTTP/1.0 fake gateway 연결 reset 2건, keep-alive 적용 뒤 p1-f3a729eced5e에서 10k 재실행 정상
- 다음 작업: P2 시작 전 서버 측 예매·Consumer·DB 환경과 동일 시간대 계측 구성을 확정
