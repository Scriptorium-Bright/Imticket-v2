# P2_Exec — 구현·실험 누적 기록

> 근거: [P2.md](P2.md) · 상태: **실험 완료, 잠정 지연 목표 미달** · 모든 측정값은 실제 실행 후에만 기입
> 이 문서는 누적 기록입니다. 실패 기록과 이전 결정을 덮어쓰지 않습니다.

## 빠른 읽기

1. [P2.md](P2.md)의 목적·시퀀스·TC·Gate를 먼저 읽습니다.
2. 아래 작업 기록을 시간순으로 읽습니다. **결정 이유 → 변경 코드 → 실행 증거 → 결론** 순서입니다.
3. 마지막 `Phase 판정`과 미완료 항목을 확인합니다.

## 검증 현황 (실행 후 상태 갱신)

- [x] `P2-T01` — 예매 단독 A1~A3. 유효한 3회 결과와 기준선 변동 기록.
- [x] `P2-T02` — 300/s B1~B3. 실제 주입률과 큐 회복, 자원 및 예매 지연 계측.
- [x] `P2-T03` — 1,000/s C1~C3. 120,000건 및 큐 회복 계측.
- [x] `P2-T04` — A/B/C에서 예매 2,128건, 좌석 2,951석 및 이메일 ID 전수 대사. 불변식 위반 0.
- [x] `P2-T05` — 예매 지연과 DB 작업량·CPU 상승이 동반됐다. 행 락/Hikari 대기 증가는 없었으며 단일 병목 자원은 미확인.
- [x] `P2-T06` — 1,000/s에서 Consumer 2개로 3회 재실행. 선점 지연 개선 미확인, 큐 회복 중앙값 29% 증가로 미채택.

## 작업 기록

### [START] 2026-12-05 02:51:55 KST

- 계획 읽기: [P2.md](P2.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 02:57:20 KST] P2 서버 사전점검 — 현재 앱은 P0 알림 코드 미배포

- **문제·요구사항 및 판단 이유:** P2는 실제 예약 API와 Email Consumer가 같은 앱·DB 자원을 공유하는 효과를 재야 한다. 현재 서버 앱이 P0 notification 구현을 포함하는지 확인하고 실행 가능 경계를 정했다.
- **실제 변경 파일·코드·설정:** 코드/서비스 변경 없음; 원격 OCI 서비스·이미지·환경변수명·리소스만 읽음
- **어떻게 동작하는가(실행 흐름·트랜잭션):** ssh imticket로 docker ps, docker inspect, 환경변수명 목록(값 미수집), docker port, docker stats를 관찰했다. 로컬 K6 설정과 현재 shell의 target 변수 존재 여부도 확인했다.
- **코드 읽기/이해 순서:** P2.md 실험 요구 → remote app image/notification env → k6/config/pilot.local.json → P2_Exec
- **검증 명령·조건:** ssh imticket docker ps --format ...; ssh imticket docker inspect ... imticket-v2-app; docker exec app printenv | cut -d= -f1 (변수명만); docker stats --no-stream; NOTIFICATION_E2E/P2 shell 변수 존재 확인; k6 version
- **실행 결과·관측·해석:** 원격 imticket-v2-app 이미지 생성 시각 2026-12-04T14:57:20Z로 P0 구현 시작(2026-12-04 16:00Z 이후)보다 이르다. 앱 환경에서 notification/Rabbit 설정 키는 없고 DB_POOL_MAX_SIZE만 보였다. 기존 앱, MySQL, Prometheus, queue 서비스는 실행 중이며 P0 전용 RabbitMQ/Mailpit도 별도 건강 상태로 실행 중이다. 한 시점 stats: app 0.62% CPU/397.4MiB, MySQL 0.64%/693.6MiB, Prometheus 0.38%/58.39MiB. 로컬 K6 v1.6.1 존재; P2 BASE_URL/TEST_TOKENS_FILE/PROMETHEUS_URL은 현재 shell에 없음. 따라서 기존 앱으로는 P0 Email Consumer와 예약 API 동시부하를 검증할 수 없어 P2-A/B/C 측정은 미실행.
- **증거(로그·run_id·커밋·메트릭):** 원격 read-only docker ps/inspect/stats console output; local k6 v1.6.1; P2.md required A/B/C and same-time Prometheus criteria
- **남은 위험·다음 단계:** 보류. 기존 imticket-v2-app은 유지한다. P2를 유효하게 실행하려면 P0 코드가 포함된 별도 격리 앱+MySQL/Rabbit/Prometheus test stack을 서버에 올리거나 현재 테스트 앱을 교체해야 한다. 안전한 선택은 별도 stack이며, P2 load run 전에는 해당 외부 서버 변경 승인이 필요하다.

### [START] 2026-12-05 03:06:21 KST

- 계획 읽기: [P2.md](P2.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 03:06:52 KST] 격리 스택과 P2 비교 실행 설계

- **문제·요구사항 및 판단 이유:** 사용자가 OCI P2 진행 및 독립 코드·증거 검증을 승인했다. 같은 앱 JVM과 MySQL을 공유하는 발송 소비자의 영향을 세 조건에서 비교한다.
- **실제 변경 파일·코드·설정:** 구현 전 계획. 로컬 결과를 보존할 isolated Compose와 P2 실행 도구를 추가한다.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 현재 작업 트리의 Boot JAR를 별도 프로젝트에 띄운다. 기존 k6 single-attempt, 별도 AMQP 발행기, Fake HTTP, MySQL과 Prometheus를 사용한다.
- **코드 읽기/이해 순서:** P2.md → k6/pilot.js 및 pilot_runner.py → P2 실행 도구와 결과
- **검증 명령·조건:** OCI docker 이미지 및 도구 읽기 확인. P2 본 실험 미실행.
- **실행 결과·관측·해석:** OCI ARM64, 4 vCPU, MySQL 및 RabbitMQ 이미지와 호스트 Java/Python 확인. P0/P1은 독립 검토 중이다.
- **증거(로그·run_id·커밋·메트릭):** 현행 P2.md, OCI ssh read-only preflight
- **남은 위험·다음 단계:** 스택을 올리고 smoke 및 A/B/C 3회씩 실행한다.

### [2026-12-05 03:08:03 KST] 격리 스택과 발행기 계측 설정 추가

- **문제·요구사항 및 판단 이유:** 기존 앱과 분리한 MySQL, RabbitMQ, Fake HTTP, Prometheus에서 하나의 앱 JVM을 계측한다.
- **실제 변경 파일·코드·설정:** scripts/p2/compose.yml, prometheus.yml, NotificationRabbitConfig.java, fake_email_gateway.py
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 루프백 포트로만 앱과 메트릭을 제공한다. Micrometer로 실제 앱 Publisher 큐와 거절 건수를 계측하고, Fake Gateway는 합성 및 실예약 수락을 eventId와 예매 숫자 ID로 남긴다.
- **코드 읽기/이해 순서:** P2 Compose → NotificationRabbitConfig → Fake Gateway
- **검증 명령·조건:** OCI 배포 준비, 런타임 검증 예정
- **실행 결과·관측·해석:** 설정과 계측을 구현했다. 런타임 실험 미실행.
- **증거(로그·run_id·커밋·메트릭):** scripts/p2/compose.yml, prometheus.yml, 위 코드
- **남은 위험·다음 단계:** OCI isolated image와 Boot JAR를 연결하고 health와 topology를 확인한다.

### [2026-12-05 03:12:39 KST] OCI 격리 스택과 실행기 배포

- **문제·요구사항 및 판단 이유:** 현행 앱과 별도 DB 및 브로커에서 예매와 합성 발행을 함께 실행할 수 있게 한다.
- **실제 변경 파일·코드·설정:** scripts/p2/compose.yml, prometheus.yml, PublishEmails.java, run.py
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 기존 k6 runner의 측정 단계에서 독립 Java AMQP publisher를 열고 timestamp를 보존한다. 종료 후 SQL과 Fake Gateway 이벤트를 대사하며, 기존 fixture cleanup으로 데이터를 정리한다.
- **코드 읽기/이해 순서:** P2 Compose → run.py → PublishEmails.java → k6 pilot runner
- **검증 명령·조건:** Boot JAR 빌드 성공. OCI 이미지 pull, 전용 Compose up, k6 v1.6.1, rabbitmqctl list_queues. 첫 시도 실패.
- **실행 결과·관측·해석:** Snap Docker가 OCI /tmp 경로 파일 마운트를 거부해 사용자 홈의 격리 경로로 이동했다. 포트 38080/39090/35672/35692는 loopback에 연결됐다. 큐 두 개를 확인했다. 앱 readiness UP이지만 종합 health 503이라 HTTP 전용 실험에 SMTP health를 비활성화해 재시작했다.
- **증거(로그·run_id·커밋·메트릭):** output/app-health.json, images.txt, app-sha256.txt 및 배포 콘솔
- **남은 위험·다음 단계:** 300/s 스모크와 DB/MySQL/Prometheus 검증 후 본 실행.

### [2026-12-05 03:17:01 KST] 300건/초 스모크 대사 통과 및 A/B/C 실행 시작

- **문제·요구사항 및 판단 이유:** 본 실험 전에 기존 k6와 AMQP 주입을 겹쳐 실행하고 MySQL 및 게이트웨이 대사 경로를 확인한다.
- **실제 변경 파일·코드·설정:** k6/scripts/common.py, pilot_observations.py, pilot_prometheus.py, P2 run.py의 SQL 및 대사 gate
- **어떻게 동작하는가(실행 흐름·트랜잭션):** k6가 출력하는 나노초 RFC3339를 Python 3.10에서 마이크로초로 읽는다. 예매 DB, k6 카운터, 합성 ID와 실제 예약 ID의 수락 로그를 교차 확인한다.
- **코드 읽기/이해 순서:** run.py 및 PublishEmails.java → k6 원시 결과, p2-audit.json 및 Prometheus JSON
- **검증 명령·조건:** OCI python3 -u run.py smoke. 로컬 unittest test_result_timezone.py 4건, test_pilot.py 11건, Gradle test --offline 실행.
- **실행 결과·관측·해석:** 첫 시도는 metric-inventory.json 누락, 두 번째는 Python 3.10 나노초 파싱 실패였다. 수정 후 6초간 매초 정확히 300건을 주입했다. 합성 1,800/1,800, 실제 결제 및 이메일 45/45, 예약 좌석 71석, 불변식 위반·중복·DLQ 0. 명목 유입 창의 겹침 97.6%. P2 직접 Prometheus 원시 시계열 수집 성공. 기존 k6 Prometheus final-scrape 파서도 교체했다. 로컬 회귀 통과.
- **증거(로그·run_id·커밋·메트릭):** output/smoke-B, 이전 스모크 시도 기록, 스모크 k6 결과 및 p2-audit.json
- **남은 위험·다음 단계:** 인젝터와 예매 8건/초를 40초씩 9회 실행하고, queue 관측 및 동일 시계열을 독립 대조한다.

### [2026-12-05 03:18:51 KST] A1 첫 기준선 및 수집 경로 보완

- **문제·요구사항 및 판단 이유:** 예매 단독 기준을 먼저 대사하고 경합 비교에 필요한 자원 시계열의 누락을 확인했다.
- **실제 변경 파일·코드·설정:** pilot_prometheus.py final scrape 시간 파서 및 run.py MySQL 자원 샘플러 경로 보완
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 별도 P2 direct Prometheus 결과와 기존 k6 수집 상태를 구분한다. k6 shim 내부에서 자원 샘플러를 원본 경로로 시작한다.
- **코드 읽기/이해 순서:** A1의 pilot-observations, p2-audit, p2-prometheus, prometheus/collection-status
- **검증 명령·조건:** OCI matrix A1. Python timing 및 기존 k6 pilot 단위 테스트.
- **실행 결과·관측·해석:** 예매 319회 시작, 236건 결제/이메일 완료, 좌석 327개 대사, 경쟁에 의한 seat-unavailable 83건, dropped·5xx·대사 오류 0. HTTP p95/p99 19.37/29.82ms, 예약 완료 5.90건/초. P2 직접 Prometheus 결과 정상. 기존 Prometheus final-scrape 및 MySQL CPU sampler에 각각 실패가 있어 수정했다. 동일 근거 확보를 위해 A1 재실행 대상.
- **증거(로그·run_id·커밋·메트릭):** output/A1 및 연결된 k6 결과
- **남은 위험·다음 단계:** 남은 A/B/C를 실행하고 계측이 누락된 초기 run은 재실행한다.

### [2026-12-05 03:22:19 KST] B1 진단 큐 배출 및 가짜 게이트웨이 응답 쓰기 보정

- **문제·요구사항 및 판단 이유:** 0ms 가짜 게이트웨이에서 앱의 실측 HTTP 왕복이 약 38ms여서 계획이 측정하려는 예매·Consumer 자원 경쟁보다 가짜 서버 전송 지연이 크게 작용했다.
- **실제 변경 파일·코드·설정:** fake_email_gateway.py의 HTTP 응답 버퍼, P2 run.py의 게이트웨이 호출 시간 지표와 drain 한도
- **어떻게 동작하는가(실행 흐름·트랜잭션):** HTTP 헤더와 짧은 JSON 응답을 한 버퍼에서 써서 연결당 불필요한 분할 전송을 줄인다. 초기 진단의 큐를 비우고 원시 증거를 보존한 뒤 게이트웨이만 재시작한다.
- **코드 읽기/이해 순서:** B1-preflight injector, p2-audit 및 gateway.jsonl → 새 본 실험의 gateway_time
- **검증 명령·조건:** B1 진단 40초 12,000건. OCI의 /actuator/prometheus, rabbitmqctl 및 gateway 수락 기록을 조회. A1/B1을 preflight로 보존.
- **실행 결과·관측·해석:** B1 합성 발행 초마다 300, 12,000/12,000 수락, 예약 237건과 이메일 대사 통과. 주입 종료 이후 관리 조회에서 Ready 10,312, Unacked 30 관측. 최종 두 큐 0. 중간의 전체 HTTP gateway timer 평균 약 38ms. 응답 버퍼 변경 후 영향은 본 실험에서 확인한다.
- **증거(로그·run_id·커밋·메트릭):** output/A1-preflight, B1-preflight, matrix-preflight.log, JAR와 gateway source SHA
- **남은 위험·다음 단계:** 같은 수정 버전으로 A/B/C 9회를 다시 실행한다.

### [2026-12-05 03:26:58 KST] A1/B1 첫 정식 비교

- **문제·요구사항 및 판단 이유:** 게이트웨이 전송 보정 뒤 같은 예매 workload로 이메일 동시부하의 영향을 확인한다.
- **실제 변경 파일·코드·설정:** 코드 변경 없음. A1/B1 원시 자료와 독립 대사 확보.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 예매 A/B는 8회/초 40초, B는 별도 synthetic publisher 300건/초 40초. 각 실행의 새 fixture와 MySQL·브로커 지표를 대사한다.
- **코드 읽기/이해 순서:** A1/B1 수치 요약 → k6-points와 Prometheus → p2-audit
- **검증 명령·조건:** OCI python3 -u run.py matrix A1/B1 실행분 및 서브에이전트 A1 원시 재계산.
- **실행 결과·관측·해석:** A1/B1 예약 완료 237/237건, HTTP p95 19.10/46.12ms 및 p99 27.07/74.88ms. 선점 p95 25.16/67.48ms, 결제 확인 p95 18.85/64.33ms. B1 합성 12,000건 전부 수락, 종료 큐 0 확인까지 81.667초. HTTP gateway 평균 34.69ms에서 보정 후 2.79ms. A1/B1 모두 Hikari pending/timeout, MySQL lock wait 증가, 5xx 및 dropped 0. MySQL CPU 최고 24.75%→63.35%, Rabbit 83.94%→96.90%. 단일 쌍에서 보인 변화이며 전체 비교 전 원인을 확정하지 않는다.
- **증거(로그·run_id·커밋·메트릭):** output/A1, output/B1 및 각 k6 원시 결과. A1 좌석 329석, 이벤트 ID 및 p95/p99 원본 재계산 일치.
- **남은 위험·다음 단계:** C1 1,000/s에서 자원 계측 및 큐 회복을 확인하고 반복 비교한다.

### [2026-12-05 03:33:13 KST] C1 1,000건/초 주입, 적체 및 회복 관측

- **문제·요구사항 및 판단 이유:** 같은 예매 부하에서 1,000/s 메시지 주입을 검증한다.
- **실제 변경 파일·코드·설정:** 코드 변경 없음. 실측과 큐 회복 기록.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** AMQP 독립 발행기 40초, k6 single-attempt 8/s. 발행 확인, 두 큐 상태, 게이트웨이 수락 ID, MySQL delivery 및 도메인 상태를 교차 대사한다.
- **코드 읽기/이해 순서:** C1 injector 및 timeline → k6-points와 p2-audit → Prometheus queue 및 MySQL
- **검증 명령·조건:** OCI python3 -u run.py matrix C1 실행분. 종료 관리 조회 및 2초 주기 Prometheus 원시.
- **실행 결과·관측·해석:** 합성 40,000/40,000, 매초 998~1,002건, confirm ACK, 반환 0. 예매 319회 중 결제 236건, k6/DB/게이트웨이 일치. 5xx/dropped/DLQ 0. 전체 HTTP p95/p99 48.57/72.92ms, 선점 62.09/79.73ms. 주입 직후 관리 조회 Ready 36,817/Unacked 30. 마지막 수락은 주입 뒤 313.257초, 빈 큐 조회는 313.594초. Prometheus 표본에서 Ready 36,594이며 broker 갱신 지연 때문에 관리 조회와 시각 차이가 있다.
- **증거(로그·run_id·커밋·메트릭):** output/C1 및 연결된 원시 시계열, DB 및 gateway 이벤트 목록
- **남은 위험·다음 단계:** 반복 회차에서 같은 응답·적체 패턴이 나타나는지 확인한다.

### [2026-12-05 03:35:46 KST] B2 반복과 k6 실행기 전체 회귀

- **문제·요구사항 및 판단 이유:** 300/s 동시부하가 반복에서 재현되는지와 기존 k6 실행기 변경의 회귀 여부를 확인한다.
- **실제 변경 파일·코드·설정:** 코드 변경 없음. 원시 결과 요약 및 Hikari·예매 회귀 확인.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 동일 8/s k6 예약 fixture에 300/s 독립 발행 40초를 겹친다. MySQL, 게이트웨이, Rabbit 종료 상태를 대사한다.
- **코드 읽기/이해 순서:** B2 p2-audit, k6 summary/points와 MySQL·큐 시계열
- **검증 명령·조건:** OCI B2. 로컬 python3 -m unittest discover -s k6/tests. Gradle XML에서 Hikari timeout 및 생애주기 suite 확인.
- **실행 결과·관측·해석:** B2 예약 236건, 합성 12,000/12,000. HTTP p95/p99 41.55/59.12ms, 큐 빈 상태 조회 74.555초. k6 기존 Python 테스트 89건 중 실패 0, 제외 1. Gradle Hikari timeout 처리 1건 및 예매 생애주기 회귀 6건 통과.
- **증거(로그·run_id·커밋·메트릭):** output/B2 및 연결 원시 결과, 로컬 unittest 콘솔 및 Gradle XML
- **남은 위험·다음 단계:** C2 queue 회복 후 두 번째 기준선과 세 번째 반복 진행.

### [2026-12-05 03:41:04 KST] C2 고부하 반복 대사 통과

- **문제·요구사항 및 판단 이유:** 첫 고부하 회차의 지연·적체가 반복에서 관측되는지 비교한다.
- **실제 변경 파일·코드·설정:** 코드 변경 없음.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 8/s 예매와 1,000/s 합성 발행 40초를 겹치고 종료 후 큐·DB·게이트웨이를 대사한다.
- **코드 읽기/이해 순서:** C2 k6 원시·p2-audit·Prometheus·resources.jsonl
- **검증 명령·조건:** OCI C2 본 실험.
- **실행 결과·관측·해석:** 40,000건 전부 confirm 및 수락, 결제 및 실제 알림 237건, 시스템 오류·dropped·DLQ 0. HTTP p95/p99 45.30/64.64ms, 선점 p95/p99 57.27/77.51ms, 큐 비움 조회 312.017초. 그중 실제 예매 알림 213건이 주입 종료 뒤에 수락됐다.
- **증거(로그·run_id·커밋·메트릭):** output/C2 및 원시 타임라인
- **남은 위험·다음 단계:** A2 기준선와 세 번째 반복을 그대로 진행한다.

### [2026-12-05 03:45:48 KST] A2 기준선 반복 확인

- **문제·요구사항 및 판단 이유:** 동시부하의 상대 비교를 위해 후속 예매 단독 구간을 확인한다.
- **실제 변경 파일·코드·설정:** 코드 변경 없음.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** C2가 끝나고 큐를 비운 뒤 동일한 k6 8/s, 40초 워크로드를 새 fixture에서 수행한다.
- **코드 읽기/이해 순서:** A2 k6 summary/points 및 DB·게이트웨이 대사
- **검증 명령·조건:** OCI A2 본 실험.
- **실행 결과·관측·해석:** 예매 완료 236건, 5.899건/초. HTTP p95/p99 15.82/22.72ms. 전체 경로의 시스템 오류·dropped와 대사 오류 0. A1 p95 19.10ms와 범위 차이를 본 결과에 보존한다.
- **증거(로그·run_id·커밋·메트릭):** output/A2 및 원시 k6/Prometheus/DB 결과
- **남은 위험·다음 단계:** C3/A3/B3로 반복 측정을 완료한다.

### [2026-12-05 03:48:32 KST] C3 종료와 고부하 3회 증거 확보

- **문제·요구사항 및 판단 이유:** 1,000/s 조건의 큐 회복 및 예매 지연을 세 회차로 확인한다.
- **실제 변경 파일·코드·설정:** 코드 변경 없음.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** C3도 같은 두 부하를 실행하고 발행 종료 후 게이트웨이/DB/브로커를 대사했다.
- **코드 읽기/이해 순서:** C3 p2-audit, p2-prometheus 및 k6 원시 결과
- **검증 명령·조건:** OCI C3 본 실험.
- **실행 결과·관측·해석:** 예약 완료 236건, 합성 40,000/40,000, 큐·DLQ 종료 0. HTTP p95/p99 45.68/68.01ms. 빈 큐 조회까지 310.675초. C1/C2/C3 빈 큐 조회 313.594/312.017/310.675초. 실제 예약 이메일 214/213/214건이 주입 종료 뒤에 수락됐다.
- **증거(로그·run_id·커밋·메트릭):** output/C1~C3의 주입, 대사 및 원시 관측
- **남은 위험·다음 단계:** A3/B3 완료 후 소비자 동시성 2로 C 조건을 재실험한다.

### [2026-12-05 03:55:26 KST] A·B·C 9회 및 예약·이메일 독립 전수 검증

- **문제·요구사항 및 판단 이유:** 같은 조건에서 반복 재현된 예매 영향과 확정 ID를 분리해 확인한다.
- **실제 변경 파일·코드·설정:** results/p2/summary.md, 원시 결과 요약 도구
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 원시 k6 요청으로 백분위/처리량을 다시 계산하고 k6-DB-HTTP 게이트웨이의 예약·좌석·이벤트 ID를 대사했다. 같은 예매 시간 창에서 CPU와 Hikari·MySQL·RabbitMQ를 비교했다.
- **코드 읽기/이해 순서:** results/p2/summary.md → A1~C3 원시 → p2-audit 및 독립 검증
- **검증 명령·조건:** 격리 OCI matrix exit 0. 서브에이전트 9회 원본 독립 재계산. fixture cleanup 18개 확인.
- **실행 결과·관측·해석:** 시작 2,875, 결제·예매 이메일 2,128, 확정 좌석 2,951, 좌석 충돌 747. 합성 156,000건 전부 수락. 누락·중복·5xx·dropped·DLQ 0. A/B/C의 선점 p95 중앙값 21.40/54.18/57.27ms, p99 27.74/74.85/77.51ms, TPS 5.899/5.908/5.899. 빈 큐 관측 B 74.56초, C 312.02초. MySQL CPU와 DB 쿼리·쓰기 증가. 행 락/Hikari pending 및 timeout 증거 없음. 단일 병목 자원은 미확정.
- **증거(로그·run_id·커밋·메트릭):** results/p2/summary.md 및 output/A1~C3, k6-points, DB/gateway/Prom 원시 기록
- **남은 위험·다음 단계:** Consumer 2개 D1~D3에서 동일 1,000/s 조건을 반복해 지연과 큐 회복 비용을 비교한다.

### [2026-12-05 03:56:10 KST] D1 소비자 2개 재실험 시작과 예매 구간

- **문제·요구사항 및 판단 이유:** A/B/C의 선점 p95가 기준선보다 10% 이상 커져 소비자 작업 수를 줄였을 때 예매와 배출 비용이 어떻게 달라지는지 확인한다.
- **실제 변경 파일·코드·설정:** P2 Compose에서 동시성을 매개변수화하고 D 조건 orchestration 추가. 격리 앱만 재시작.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** prefetch 10 및 1,000/s 주입·8/s 예매를 유지하고 Consumer 3개를 2개로 바꿨다. RabbitMQ에서 연결 2개를 확인했다.
- **코드 읽기/이해 순서:** D Compose 설정과 d-queue-consumers.tsv → D1 원시 k6 → 최종 큐·대사
- **검증 명령·조건:** OCI run.py matrix D1. 예매 구간 완료, 큐 배출 진행 중.
- **실행 결과·관측·해석:** 초기 회차에 40,000건 confirm, 예매 완료 236건. 전체 HTTP p95 92.67ms, 선점 p95 114.76ms, 결제 확인 p95 141.77ms. 주입 직후 Ready 38,669/Unacked 20. 재시작 이후 첫 측정이라는 변수가 있어 같은 설정을 두 번 더 반복한다.
- **증거(로그·run_id·커밋·메트릭):** output/D1/runner.log, d-queue-consumers.tsv, k6 및 주입 원시
- **남은 위험·다음 단계:** D1 drain과 D2·D3 비교 이후 설정 효용을 판단한다.

### [2026-12-05 04:08:42 KST] D1·D2 대사 및 컨슈머 감소에 따른 배출 비용 관측

- **문제·요구사항 및 판단 이유:** 같은 1,000/s에서 소비자 수 감소로 예매 지연이 줄었는지와 발송 비용을 비교한다.
- **실제 변경 파일·코드·설정:** 코드 변경 없음.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Consumer 2개를 유지하고 새 fixture에서 두 번째 측정을 수행했다. 두 회차의 실제 예매 및 합성 ID를 원본과 대사했다.
- **코드 읽기/이해 순서:** D1/D2 k6 원시 결과, p2-audit, p2-timeline 및 gateway log
- **검증 명령·조건:** OCI D1/D2. 각 40,000건 발행 및 수락, 종료 관리 조회.
- **실행 결과·관측·해석:** 예약 D1 236/D2 237건, 합성 각각 40,000/40,000, 큐·DLQ 최종 0. 선점 p95 114.76/57.37ms, 큐 비움 조회 417.430/402.597초. D1 앱 재시작 후 첫 run과 D2의 차이를 보존한다.
- **증거(로그·run_id·커밋·메트릭):** output/D1, output/D2와 관련 원시 시계열
- **남은 위험·다음 단계:** D3 결과와 Consumer 3개의 C1~C3을 나란히 비교한다.

### [2026-12-05 11:53:12 KST] Consumer 2개 3회 비교와 12회 원시 대사 완료

- **문제·요구사항 및 판단 이유:** 1,000건/초에서 Consumer 감소가 예매 지연을 줄일 수 있는지 검증한다.
- **실제 변경 파일·코드·설정:** P2.md Gate와 P2_Exec.md TC, results/p2/summary.md 및 summary.json
- **어떻게 동작하는가(실행 흐름·트랜잭션):** C1~C3과 D1~D3을 동일 40초/1,000건·초 및 예매 8회·초로 실행했다. D에서 앱을 한 번 재시작했고 Worker 연결 수가 2인지 브로커에서 검증했다.
- **코드 읽기/이해 순서:** 측정 요약 → C/D 원시 k6, Prometheus, DB 및 gateway 이벤트 → 독립 검증
- **검증 명령·조건:** D1, D2/D3 exit 0. 최종 원시 12회 및 JUnit을 별도 에이전트로 다시 대사.
- **실행 결과·관측·해석:** C→D 선점 p95/p99 중앙값 57.27/77.51→60.65/95.84ms, TPS 5.899→5.904, 빈 큐 확인 312.02→402.60초(+29%). 재시작 직후 D1 편차가 컸고 D2/D3에서도 선점 p99 및 배출이 느렸다. D 미채택. 12회 3,834시도, 확정 예약 2,838건·좌석 3,936석, 실제 2,838·합성 276,000 이메일. 불변식·누락·중복·시스템 오류·dropped·종료 DLQ 0.
- **증거(로그·run_id·커밋·메트릭):** results/p2/summary.md, summary.json 및 p2-oci-20261205.tar.gz
- **남은 위험·다음 단계:** 실험 완료. 지연 10% 이내의 잠정 목표 미달. 좌석·결제 DB와 이벤트 최종 상태는 통과.

### [2026-12-05 11:53:12 KST] 원시 데이터 체크섬 검증과 전용 스택 종료

- **문제·요구사항 및 판단 이유:** 실측 원본을 재검증 가능하게 남기고 사용한 임시 서버 리소스를 정리한다.
- **실제 변경 파일·코드·설정:** results/p2/p2-oci-20261205.tar.gz 및 p2-oci-20261205.sha256
- **어떻게 동작하는가(실행 흐름·트랜잭션):** k6 원시 포인트, Prometheus 조회와 +10초 회복 구간, 게이트웨이·DB·환경·실패 시도를 압축했다. 압축 해제 및 SHA-256 검증 후 격리 프로젝트를 종료했다.
- **코드 읽기/이해 순서:** P2 원시 압축 → output/*/attempt.json → k6/results/<run> → p2-audit 및 p2-prometheus
- **검증 명령·조건:** shasum -a 256 -c p2-oci-20261205.sha256, 아카이브 재대사, docker compose -f compose-d.yml down -v
- **실행 결과·관측·해석:** 압축 전 약 367MiB, 압축 파일 16,918,194 bytes. 체크섬 일치. P2 본 큐와 DLQ 최종 Ready·Unacked 0. P2 전용 컨테이너·네트워크·임시 디렉터리 정리 완료. 기존 예매 앱과 DB running 확인.
- **증거(로그·run_id·커밋·메트릭):** results/p2 원본/체크섬 및 output/final-queues.tsv, 스택 정리 콘솔
- **남은 위험·다음 단계:** P0~P2 문서 검사 후 보고.

### [2026-12-05 11:53:33 KST] P2 최종 Gate와 문서 검사

- **문제·요구사항 및 판단 이유:** TC 및 기록 존재 여부를 최종 확인하고 실험 완료와 성능 목표 미달을 명확히 남긴다.
- **실제 변경 파일·코드·설정:** P2 Gate 점검 기록 추가.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** phase_docs.py check로 start, 작업 기록, 판정이 모두 작성됐는지 확인했다. 테스트 수치와 대사는 원시 증거로 확인했다.
- **코드 읽기/이해 순서:** P2.md → P2_Exec.md 검증 현황 → 결과 요약과 원본.
- **검증 명령·조건:** phase_docs.py check P0/P1/P2, git diff --check, shasum -a 256 -c p2-oci-20261205.sha256.
- **실행 결과·관측·해석:** P0/P1/P2 모두 CHECK PASSED 및 gate_review_needed=False. P2는 검사 시 records=18이었다. 아카이브 SHA-256 일치. 지연 p95 증가 10% 이내 목표 미달은 별도 표기했다.
- **증거(로그·run_id·커밋·메트릭):** P0~P2 Exec 기록, P2 보관본 체크섬, 결과 summary.md.
- **남은 위험·다음 단계:** 실험 완료. Consumer 2개 설정 미채택.

### [START] 2026-12-05 12:01:41 KST

- 계획 읽기: [P2.md](P2.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 12:01:41 KST] 짧은 JVM 및 큐 분리 후속 비교 착수

- **문제·요구사항 및 판단 이유:** 예매 확정 알림이 합성 작업의 적체에 놓였으므로 JVM 분리와 큐 분리의 효과를 나눠 확인한다.
- **실제 변경 파일·코드·설정:** 구현 전 계획. 격리 Compose 설정과 기존 실행기 parameter를 사용한다.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 현재 JVM/큐 → JVM만 분리 → 확정·대량 큐 분리 순서. 예매 8회/초, 합성 300건/초, 각 16초 동일 조건. 총 Consumer·prefetch 및 CPU/풀 상한을 맞춘다.
- **코드 읽기/이해 순서:** P2.md 및 scripts/p2 run.py
- **검증 명령·조건:** 본 실험 미실행. 각 1회 pilot로 범위 고정.
- **실행 결과·관측·해석:** 기존 이미지 재사용 가능 확인. 원본 대사를 유지하고 실제 확정 이벤트 생성 시점부터 수락까지 새로 계산한다.
- **증거(로그·run_id·커밋·메트릭):** P2 A~D 기존 결과 및 사용자 승인
- **남은 위험·다음 단계:** 격리 스택으로 세 조건 실행.

### [2026-12-05 12:12:55 KST] SLO v1 초안으로 예매 원시 요청 재평가

- **문제·요구사항 및 판단 이유:** 상대 p95 변화율은 진단에 사용하고 사용자 품질의 절대 목표를 후속 종료 기준으로 적용한다.
- **실제 변경 파일·코드·설정:** docs/SLO.md, docs/SLI.md, k6/config/slo.json, k6/scripts/check-slo.py, results/p2/slo-v1-booking.json
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 기존 회차의 k6 원시 요청에서 API 계약 검사와 엔드포인트별 기준 시간 이내 건수를 대조한다. 확정 알림은 분리 실험의 이벤트 ID별 생성·수락 시각과 결제 건수를 사용한다.
- **코드 읽기/이해 순서:** 공통 SLO/SLI → 오프라인 k6 판정기 → 회차별 판정 원본
- **검증 명령·조건:** A1~C3 원시 tar.gz에서 각 k6-points 및 대사 결과를 읽어 check-slo.py --profile normal 실행.
- **실행 결과·관측·해석:** A/B/C 9회 모두 정상 부하 예매 API 목표 충족. 정상 계약 응답 15,009/15,009, dropped 0. 과거 알림은 개별 발생 시각을 보존하지 않아 같은 p95/p99 판정은 미확인으로 남김.
- **증거(로그·run_id·커밋·메트릭):** results/p2/slo-v1-booking.json 및 기존 원시 압축본
- **남은 위험·다음 단계:** 격리 비교에서 확정 알림의 개별 지연을 집계한다. 기존 P2의 상대 기준 판정은 실행 당시 기록으로 보존한다.

### [2026-12-05 12:15:56 KST] 격리 JVM 및 큐 분리 pilot 세 조건 완료

- **문제·요구사항 및 판단 이유:** 실제 예매 확정 이메일의 p95 10초 목표를 적용해 대량 적체에서의 대기를 직접 측정한다.
- **실제 변경 파일·코드·설정:** scripts/p2 isolation Compose 및 runner, Publisher DEBUG 타임스탬프, results/p2/isolation-pilot.md와 원본
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 예매 8/s 및 합성 300/s를 16초 실행했다. 통합 JVM·공유 큐, 분리 JVM·공유 큐, 분리 JVM·전용 큐를 각각 한 회차로 비교했다. 실제 확정 이벤트의 생성·게이트웨이 수락 시각과 동일 ID를 대사했다.
- **코드 읽기/이해 순서:** isolation-pilot.md → slo-v1-isolation-pilot.json → k6 원시 및 각 p2-confirmation-latency.json
- **검증 명령·조건:** 격리 OCI isolation.exit=0, 각 fixture 대사 및 체크섬 확인. 로컬 test_pilot.py 11건 통과.
- **실행 결과·관측·해석:** 각 조건 예매 112건과 합성 4,800건, 누락·중복·DLQ 0. 확정 알림 p95 46.343초/85.116초/0.150초, 10초 내 6/112, 1/112, 112/112. 큐 분리만 이번 pilot에서 예매 API와 확정 알림 기준을 모두 충족했다. 16초 1회씩으로 1,000/s 지속 처리·운영 SLO는 미확인.
- **증거(로그·run_id·커밋·메트릭):** results/p2/isolation-pilot.md, slo-v1-isolation-pilot.json, p2-isolation-pilot.tar.gz 및 SHA-256
- **남은 위험·다음 단계:** 추가 API 튜닝 종료. 확정용 전용 큐는 후속 설계 근거로 삼고 P3 발행 복구를 검증한다.

### [2026-12-05 12:16:42 KST] 후속 기록과 문서 Gate 확인

- **문제·요구사항 및 판단 이유:** 이번에 실제로 검증한 범위와 다음 Phase 상태를 확인한다.
- **실제 변경 파일·코드·설정:** Phase 판정 및 상위 README 공통 SLO 링크
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 실험값과 대사는 원시 결과를 확인하고 phase_docs.py로 실행 기록과 판정 존재를 확인한다.
- **코드 읽기/이해 순서:** Phase 판정 및 결과 경로
- **검증 명령·조건:** phase_docs.py check P2, git diff --check, 원본 SHA-256
- **실행 결과·관측·해석:** P2 CHECK PASSED, 검사 시 records=22. 임시 환경 종료 및 SHA 일치.
- **증거(로그·run_id·커밋·메트릭):** 각 Phase Exec와 결과 디렉터리
- **남은 위험·다음 단계:** API 성능 실험 종료. 확정 큐 분리 근거 보존.


## Phase 판정

- 상태: 완료 (실험과 대사). p95 증가 10% 이내의 잠정 목표 미달.
- 통과한 TC: P2-T01~T06. A/B/C/D 각 3회의 원시 지연, 예약·좌석·결제·이메일 상태를 독립 대조했다.
- 판단: 현 조건에서 파일럿 Consumer 2개 설정을 적용할 근거가 없다. 이메일 유입 시 지연과 큐 적체는 반복 관측됐고, 단일 자원으로 병목을 좁히지는 못했다.
- 결과: [측정 요약](results/p2/summary.md), [원시 데이터 보관본](results/p2/p2-oci-20261205.tar.gz).
