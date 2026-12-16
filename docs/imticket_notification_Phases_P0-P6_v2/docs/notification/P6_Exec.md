# P6_Exec — 구현·실험 누적 기록

> 근거: [P6.md](P6.md) · 상태: **개발·실험 종료, 일부 성능 SLO 미달**
> 이 문서는 누적 기록입니다. 실패 기록과 이전 결정을 덮어쓰지 않습니다.

## 빠른 읽기

1. [P6.md](P6.md)의 목적·시퀀스·TC·Gate를 먼저 읽습니다.
2. 아래 작업 기록을 시간순으로 읽습니다. **결정 이유 → 변경 코드 → 실행 증거 → 결론** 순서입니다.
3. 마지막 `Phase 판정`과 미완료 항목을 확인합니다.

## 검증 현황 (실행 후 상태 갱신)

- [x] `P6-T01` — 최신 구조 정상 부하 3회 SLO 통과. P2와 부하 생성 위치·Gateway 경계가 달라 개선율은 산정하지 않았다. [1회](results/p6/normal-1.json) · [2회](results/p6/normal-2.json) · [3회](results/p6/normal-3.json)
- [ ] `P6-T02` — 최종 병렬의 합성 Email 52,000건을 대사하고 대량 알림 SLO를 검증했다. P1과 동일한 단독 처리량 비교는 환경 차이로 미확인. [300건/s](results/p6/bulk-300.json) · [1,000건/s](results/p6/bulk-1000.json)
- [x] `P6-T03` — 300 및 1,000 EPS의 Email Ready 최고 샘플 8,933 및 37,913. 각 실행의 최종 터미널 상태 수와 큐 상태를 기록. [상세 결과](results/p6/decision.md)
- [x] `P6-T04` — 최종 OCI 앱의 COMMIT 이후 SIGKILL에서 Relay가 Lease를 회수했고 Email·SMS·인앱을 복구. [OCI F04](results/p6/oci-crash.json)
- [x] `P6-T05` — 외부 수락 이후 또는 ACK 이전 종료, 응답 유실의 수락 및 재전달 대사. [F05](results/p6/faults/p4-f05-after-provider.json) · [F06](results/p6/faults/p4-f06-response-lost.json)
- [x] `P6-T06` — Retry-After 준수, 503 시도 소진과 UNKNOWN·실제 DLQ 대사. [429](results/p6/faults/p4-f02-429.json) · [503](results/p6/faults/p4-f01-503.json)
- [x] `P6-T07` — 독립 HTTP Gateway에서 Email 503 중 SMS 수락, 두 채널 독립 상태와 재전달 검증. [채널 회귀](results/p6/faults/p5-channels.json)
- [x] `P6-T08` — 인앱 권한·구독 해지·좌석 재선점·오픈 시각 변경·스케줄 복구, OCI 1만 명 팬아웃 병렬 검증. [권한](results/p6/faults/p5-inbox-api.json) · [예약 스케줄](results/p6/faults/p5-sale-opening.json) · [OCI 병렬](results/p6/fanout.json)
- [x] `P6-T09` — 승인 배포 경로와 수정 후 재실행 구성, 원시 포인트 및 대사를 보존. [재현 안내](scripts/p6/README.md) · [실행 증거](results/p6/p6-final-evidence.tar.gz)

## 작업 기록

### [START] 2026-12-05 17:41:12 KST

- 계획 읽기: [P6.md](P6.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-05 17:41:12 KST] 최종 통합 검증 범위와 배포 분리

- **문제·요구사항 및 판단 이유:** P5 기능 종료 이후 SLO 및 정합성으로 프로젝트 종료를 판단
- **실제 변경 파일·코드·설정:** P6 계획의 OCI 배포·정상·병렬·피크·복구·전수 대사·문서 범위를 확인
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 기존 OCI 서비스와 데이터를 유지하고 전용 환경에서 최종 앱 및 스키마 검증. 원래 SLO 값과 기존 실험 설정을 재사용.
- **코드 읽기/이해 순서:** P6.md → k6/config/slo.json → P1/P2 산출물 → P3/P4/P5 회귀 하네스
- **검증 명령·조건:** 로컬 소스 및 환경 준비 단계, 실제 배포와 부하는 미실행
- **실행 결과·관측·해석:** P5 T09 운영 실발송 미검증은 그대로 이관. 테스트 Gateway에서 수락을 관측.
- **증거(로그·run_id·커밋·메트릭):** P6.md, P5_Exec.md, k6/config/slo.json
- **남은 위험·다음 단계:** OCI 호스트 기동 상태, 배포 경로, 테스트 하네스 확인

### [2026-12-05 17:45:04 KST] OCI 배포 아티팩트의 전송 결과 분리

- **문제·요구사항 및 판단 이유:** 최종 버전 배포와 기존 스키마 이행을 분리해서 검증
- **실제 변경 파일·코드·설정:** 최종 실행 JAR 1개는 지정 OCI 전용 경로로 SCP 성공. 비교용 P4 JAR 및 테스트 번들 전송은 자동 검토 거부.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 사용자 지정 imticket 호스트의 격리 디렉터리. 추가 번들의 원격 전송은 중단하고 승인된 최종 JAR와 이미 호스트에 설치된 서비스 자산으로 기동 가능 여부를 점검.
- **코드 읽기/이해 순서:** P6 배포 단계 및 결과 근거
- **검증 명령·조건:** aarch64, 4 vCPU, 메모리 24GB, 기존 서비스를 읽기 전용 확인. 최종 JAR SCP 반환 0.
- **실행 결과·관측·해석:** 추가 번들은 내부 테스트 구성과 비교 JAR 원격 전송 범위가 구체적으로 승인되지 않았다는 자동 검토 사유로 실행되지 않음.
- **증거(로그·run_id·커밋·메트릭):** 최종 app.jar SHA-256 f8bd2b345241794a4d29c3933baf8efc6ee3ef486614b5a7acfe6d9ac05c132f
- **남은 위험·다음 단계:** 기존 OCI 자산을 사용하는 격리 구성과 로컬 하네스 연동

### [2026-12-05 17:49:10 KST] 격리 OCI 최종 JAR 기동 확인

- **문제·요구사항 및 판단 이유:** 차단된 추가 전송 없이 승인된 최종 앱과 서버의 기존 이미지로 검증
- **실제 변경 파일·코드·설정:** 전용 Docker 네트워크·MySQL·RabbitMQ·Redis·이중 Queue·Nginx·앱을 기존 OCI 이미지로 시작. JAR만 승인 경로로 배치.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 별도 데이터베이스와 RabbitMQ/Redis, loopback 포트, Fake 결제 및 앱 내 Fake 채널
- **코드 읽기/이해 순서:** P6_Exec.md 및 scripts/p6/verify-load.py
- **검증 명령·조건:** remote sha256sum 및 Nginx 경유 actuator/health, docker ps label 확인
- **실행 결과·관측·해석:** 최종 JAR SHA 일치, Nginx 경유 UP. 새 OCI MySQL 스키마 기동. P4 사본 이행은 추가 전송 차단으로 OCI 미실행이며 P5 기존 이행 검증을 참조. P2와 HTTP Gateway 경계 및 부하 생성 위치가 달라 통제된 전후 비교는 미확인.
- **증거(로그·run_id·커밋·메트릭):** 실행 JAR f8bd2b345241794a4d29c3933baf8efc6ee3ef486614b5a7acfe6d9ac05c132f
- **남은 위험·다음 단계:** 로컬 k6로 OCI 정상·병렬·피크 검증 및 현행 SLO 판정

### [2026-12-05 17:51:40 KST] OCI 스모크 64 Journey 및 확정 알림 전수 대사 통과

- **문제·요구사항 및 판단 이유:** 본 부하 전 앱·MySQL·Email·SMS·인앱·스키마 동작을 확인
- **실제 변경 파일·코드·설정:** OCI 통합 부하·SLO 대사 하네스와 P3/P4/P5 재검증 경로. 초기 준비에서 phone_e164 조회명을 실제 phonee164로 수정.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** OCI 격리 서비스에 로컬 k6 연결. 동일 eventId의 도메인 확정·Outbox·두 채널·인앱을 대사.
- **코드 읽기/이해 순서:** scripts/p6/verify-load.py와 results/p6/smoke.json
- **검증 명령·조건:** verify-load.py <작업 디렉터리> smoke, 8 Journey/s × 8초. 테스트용 Fake Gateway 및 승인 전용 OCI.
- **실행 결과·관측·해석:** 64 시작·완료, 확정 61건, Email/SMS/인앱 각각 61건, 예약 좌석 93석, 정합성/시스템 오류 0건, 정상 SLO 통과. 초기 준비 쿼리 실패 이력 보존.
- **증거(로그·run_id·커밋·메트릭):** results/p6/smoke.json
- **남은 위험·다음 단계:** 정상 3회 및 300/1000 병렬, 팬아웃, 3000 VU 순차 실행

### [2026-12-05 17:56:15 KST] 정상 예매 3회 SLO 및 두 채널·인앱 대사 통과

- **문제·요구사항 및 판단 이유:** 최종 구조의 출발점 확인
- **실제 변경 파일·코드·설정:** 정상 부하 JSON, OCI 배포 근거, README 및 최종 Relay 구조도
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 3회 모두 1,000석·64명 풀·3 Journey/s 8초 워밍업·8 Journey/s 40초 측정
- **코드 읽기/이해 순서:** results/p6/{normal-1,normal-2,normal-3}.json
- **검증 명령·조건:** 로컬 k6를 OCI P6 앱으로 SSH 터널링. Fake Gateway 수락 후 DB ACCEPTED를 경계로 계산.
- **실행 결과·관측·해석:** 959 Journey 시작 및 완료, 확정 710건. Email/SMS/인앱 각각 710건, 정합성 위반 0건. 모든 실행 SLO 통과. 좌석 선점 p95 중앙값 61.694ms, 결제 확인 62.105ms, Email 307ms, SMS 308ms.
- **증거(로그·run_id·커밋·메트릭):** results/p6/{oci-deployment.txt,normal-1.json,normal-2.json,normal-3.json}
- **남은 위험·다음 단계:** 300/1,000 EPS 병렬 및 팬아웃·피크 측정

### [2026-12-05 17:58:30 KST] 병렬 부하 합성 발행 메타데이터 실패 격리

- **문제·요구사항 및 판단 이유:** P5 다형 인앱 큐에서 실제 P3 발행과 같은 타입 헤더를 별도 합성 발행기에 적용
- **실제 변경 파일·코드·설정:** 공용 합성 PublishEmails.java에 기존 ReservationConfirmedEvent 타입 헤더를 추가. 최종 앱 JAR 변경 없음.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 인앱 Listener가 테스트 이벤트를 판별하기 전에 본문 타입을 결정해야 함. 헤더 누락 메시지의 conversion 오류와 인앱 DLQ를 직접 확인.
- **코드 읽기/이해 순서:** P2 발행기 → InAppConsumer → OCI conversion 로그 → broker-samples.jsonl
- **검증 명령·조건:** 기존 300/1000 EPS 발행 Confirm 성공. 300 EPS 12000건 및 1000 EPS까지 총 52000건의 인앱 DLQ 관측. 잘못된 1000 EPS는 재시작 전에 측정 종료.
- **실행 결과·관측·해석:** 헤더 누락 조건 수치는 실패/진단 증거로 보존하고 SLO 판정에서 제외. 부하 재실행 전에 전용 큐 상태 확인.
- **증거(로그·run_id·커밋·메트릭):** results/p6/bulk-300-invalid-metadata.json, bulk-1000-invalid-injector.json, bulk-invalid-queue.json
- **남은 위험·다음 단계:** 별도 P3/P4 회귀를 실행하면서 초기 큐 배출을 기다리고 수정된 메타데이터로 OCI 병렬 부하를 재실행

### [2026-12-05 18:02:24 KST] 최종 JAR의 P3/P4 핵심 장애 회귀

- **문제·요구사항 및 판단 이유:** OCI 초기 합성 큐 배출과 독립된 환경에서 외부 HTTP 장애와 프로세스 종료를 같은 경계로 주입
- **실제 변경 파일·코드·설정:** 전용 로컬 JVM/MySQL 및 독립 Fake HTTP, 전용 OCI RabbitMQ 사용
- **어떻게 동작하는가(실행 흐름·트랜잭션):** JDI에서 실제 SIGKILL, Rabbit Confirm 유실, DB 트리거, 제공자 응답 유실, 429/503 및 Broker DLQ 대사
- **코드 읽기/이해 순서:** scripts/p6/verify-faults.py 및 results/p6/faults/*.json
- **검증 명령·조건:** verify-faults.py <전용 디렉터리> all의 P3/P4 부분
- **실행 결과·관측·해석:** COMMIT 뒤 종료 및 Confirm 유실 회복, Outbox INSERT 실패 HTTP 500과 롤백, 처리 상태 갱신 실패의 Lease 회복. 외부 호출 전후 및 ACK 전 종료 복구, 429 재시도, 503 소진 후 UNKNOWN과 실제 DLQ, 응답 유실 후 같은 ID로 수락 1회.
- **증거(로그·run_id·커밋·메트릭):** results/p6/faults/
- **남은 위험·다음 단계:** P5 기능 회귀 완료 후 수정된 OCI 부하와 피크로 복귀

### [2026-12-05 18:03:12 KST] P5 채널·인앱·구독·판매 오픈 최종 JAR 회귀

- **문제·요구사항 및 판단 이유:** 기존 기능이 동일한 최종 코드에서 다시 통과하는지 확인
- **실제 변경 파일·코드·설정:** P5-T01~T08 재검증 증거 추가
- **어떻게 동작하는가(실행 흐름·트랜잭션):** MySQL에서 상태와 알림 일치 확인. Email HTTP 503 시 SMS 독립 수락, 원래 시각 변경 및 SIGKILL 경계 재현.
- **코드 읽기/이해 순서:** results/p6/faults/p5-*.json
- **검증 명령·조건:** verify-faults.py all, 로컬 최종 JVM/MySQL·독립 Fake HTTP 및 전용 OCI RabbitMQ
- **실행 결과·관측·해석:** 채널별 정상 6건, Email 장애와 네 가지 SMS 오류, 재전달, 인앱 권한 및 좌석 반환, 판매 버전과 강제 종료 회복 모두 통과. 운영 실발송 T09 미실행 유지.
- **증거(로그·run_id·커밋·메트릭):** results/p6/faults/{p5-channels,p5-inbox-api,p5-seat-release,p5-sale-opening}.json
- **남은 위험·다음 단계:** 유형 헤더를 고친 OCI 병렬·팬아웃·피크

### [2026-12-05 18:05:59 KST] 수정된 합성 발행 스모크와 피크 계정 준비 완료

- **문제·요구사항 및 판단 이유:** 병렬 부하가 정상 메시지 처리 경계와 일치하고 피크 사용자 표본이 중복되지 않는지 확인
- **실제 변경 파일·코드·설정:** 헤더 수정 후 합성 메시지 2건 스모크, 이전 격리 큐 정리, 사전 발급 3,000 테스트 회원 토큰
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 전용 인앱 DLQ의 헤더 누락 합성 메시지 52,000건을 증거 보존 후 제거. 최종 앱 변경 없이 합성 발행기만 보정. 초기 토큰의 만료 및 고유 회원을 피크 실행 전에 재검사.
- **코드 읽기/이해 순서:** results/p6/typed-publish-smoke.json, invalid-dlq-cleanup.txt, peak-auth.json
- **검증 명령·조건:** 수정 후 RabbitMQ에서 합성 Email 2건 대사. Test auth REST 3,000건을 별도 준비 창에 수행.
- **실행 결과·관측·해석:** Email 수락 2/2, 인앱과 모든 DLQ Ready 0. 시험 계정 3000/3000, 실패 0, 준비 144.34초.
- **증거(로그·run_id·커밋·메트릭):** results/p6/{typed-publish-smoke.json,invalid-dlq-cleanup.txt,peak-auth.json}
- **남은 위험·다음 단계:** 정상 토픽으로 OCI 300/1000 EPS 부하 재측정

### [2026-12-05 18:07:29 KST] 수정된 300 EPS 병렬에서 예매·확정 Email SLO 미달 확인

- **문제·요구사항 및 판단 이유:** 타입 헤더 누락과 초기 DLQ의 영향을 제거한 뒤 현행 기준으로 재판정
- **실제 변경 파일·코드·설정:** 정상 타입 헤더로 동일 40초 주입, 처음과 끝의 DLQ 상태 및 원시 부하 보존
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 기존 공유 Email 큐에서 확정 Email과 합성 작업이 대기. 예매 및 SMS는 각각 독립 SLO로 판정.
- **코드 읽기/이해 순서:** results/p6/bulk-300.json → SLO 목표 k6/config/slo.json
- **검증 명령·조건:** 8 Journey/s × 40초, 합성 12,000건, 주입과 예매 99.89% 겹침
- **실행 결과·관측·해석:** 좌석 선점 p95 120.990ms로 100ms 초과, 확정 Email p95/p99 63.304/65.761초로 10/60초 초과. SMS p95 0.438초, 대량 Email p95 63.612초로 각각 목표 통과. 확정 236건·합성 12,000건 전수 일치, 대사 위반 및 DLQ 0. Email Ready 최대 샘플 8,933.
- **증거(로그·run_id·커밋·메트릭):** results/p6/bulk-300.json
- **남은 위험·다음 단계:** 1,000 EPS, 팬아웃, 피크, OCI 발행 장애 확인 이후 종료 여부 결정

### [2026-12-05 18:12:55 KST] 수정된 1,000 EPS 병렬에서도 Email·선점 SLO 미달

- **문제·요구사항 및 판단 이유:** 40,000개 합성 Email 대량 처리와 새 예매 이벤트가 동시에 들어오는 조건 평가
- **실제 변경 파일·코드·설정:** 1,000 EPS 결과 및 원시 주입·대사 증거 추가
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 8 Journey/s와 같은 40초에 동일 테스트 헤더로 합성 Email 발행. Email와 SMS, 인앱 처리 및 좌석·결제를 eventId로 대사.
- **코드 읽기/이해 순서:** results/p6/bulk-1000.json → normal-1.json → P2 summary.md
- **검증 명령·조건:** 40,000건 발행 Confirm, 예매 측정과 주입 99.80% 이상 겹침, Fake 테스트 Gateway DB 기록으로 수락 확인
- **실행 결과·관측·해석:** 좌석 선점 p95 136.018ms. 확정 Email p95/p99 261.815/274.453초, SMS p95 0.561초. 대량 Email 40,000/40,000, 확정 Email/SMS/인앱 각 237건, 정합성·종료 DLQ 0. Email Ready 최대 샘플 37,913. 예매 작업 종료 후 전수 터미널 확인 276.152초.
- **증거(로그·run_id·커밋·메트릭):** results/p6/bulk-1000.json
- **남은 위험·다음 단계:** 인앱 1만 명과 예매 동시 검증 후 3,000 VU 피크 실행

### [2026-12-05 18:15:34 KST] 예매·인앱 팬아웃 통과 및 피크 전송 재구성

- **문제·요구사항 및 판단 이유:** 동일 스택에서 진행한 1만 명 팬아웃과 피크의 테스트 자신 문제를 구분
- **실제 변경 파일·코드·설정:** P6 피크에 한해 로컬 SSH 접속을 12개로 나누고 VU별로 배정. 동일 OCI Nginx 및 Redis, 동일 3,000 VU와 목표값 유지.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 원래 단일 SSH 연결은 약 1,036번 채널에서 poll Invalid argument로 종료. 첫 피크는 앱 판정 대상에서 제외. 수정 시 250 VU/터널 예상.
- **코드 읽기/이해 순서:** results/p6/fanout.json, peak-transport-failure.json, k6/pilot.js
- **검증 명령·조건:** 동시 팬아웃: 워크로드 5.49초에 반환 완료, 1만 적격 인앱 건, 5.955초에 최종 적재.
- **실행 결과·관측·해석:** 팬아웃 병렬 예매 SLO·Email·SMS SLO 모두 통과, 319 Journey/236 확정 및 대사 0건 위반. 첫 피크 0개 예매 Journey로 앱 판정 제외.
- **증거(로그·run_id·커밋·메트릭):** results/p6/fanout.json, peak-transport-failure.json
- **남은 위험·다음 단계:** 준비한 3000 회원 토큰으로 12개 터널 피크 재실행

### [2026-12-05 18:22:07 KST] 3,000 VU 최종 피크 및 OCI COMMIT 직후 복구 결과

- **문제·요구사항 및 판단 이유:** 실제 피크 예매의 보호·지연 SLO와 최종 OCI 경로의 발행 내구성을 분리 검증
- **실제 변경 파일·코드·설정:** 최종 피크 및 Nginx 집계, OCI F04, 차트와 요약 결과·README·Gate 판정
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 12개 SSH 세션으로 같은 Nginx에 분산, active/admission Redis 샘플 및 API 계약·감사 대사. 피크 종료 후 별도 회차에서 JDI와 SIGKILL.
- **코드 읽기/이해 순서:** results/p6/peak.json, peak-nginx-timings.json, oci-crash.json 및 decision.md
- **검증 명령·조건:** 3,000 VU·1,500석. Nginx 및 Redis 관측, 최종 JAR의 실제 OCI SIGKILL/재기동
- **실행 결과·관측·해석:** 2969 Journey 완료, 31 입장 요청 실패, 대기 p95 153.974초, 좌석 선점 p95 9633.994ms, 결제 확인 p95 10676.850ms. 929 확정·1500석·Email/SMS/인앱 각 929건, 정합성 위반 0. 활성 200·최근 입장 25 샘플 한도 및 무 Permit 403. OCI 종료 후 59.692초에 2차 발행으로 복구. 병렬과 피크 SLO 미달로 개발 종료 보류.
- **증거(로그·run_id·커밋·메트릭):** results/p6/{peak.json,peak-nginx-timings.json,oci-crash.json,decision.md}
- **남은 위험·다음 단계:** 원시 증거의 무결성과 환경 정리 확인

### [2026-12-05 18:24:51 KST] 최종 증거 무결성 및 전용 환경 정리 확인

- **문제·요구사항 및 판단 이유:** 프로젝트 종료 보류 판정을 원시 실행 자료와 함께 보존
- **실제 변경 파일·코드·설정:** 결과 152개 엔트리, 주요 JSON 및 자료를 19,946,073바이트 gzip으로 압축
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 원본 k6 포인트·RabbitMQ/Permit·채널 수락 대사·OCI SIGKILL 증거를 포함. 실험 토큰과 환경 비밀 파일 제외.
- **코드 읽기/이해 순서:** results/p6/decision.md, metrics.csv 및 p6-slo.png
- **검증 명령·조건:** SHA-256, gzip -t 및 압축 내 결정·시나리오 JSON 대사. phase_docs.py check P6, node --check, git diff --check.
- **실행 결과·관측·해석:** 무결성 점검 통과. OCI 전용 큐 Ready·Unacked·DLQ 0을 확인한 뒤 전용 컨테이너와 터널 종료. 로컬 임시 상태 removed. OCI 테스트 볼륨은 보존.
- **증거(로그·run_id·커밋·메트릭):** results/p6/{p6-final-evidence.tar.gz,p6-final-evidence.sha256,oci-end-state.txt}
- **남은 위험·다음 단계:** 종료 보류. 정상·팬아웃은 통과, 병렬 확정 Email과 피크 예매·대기열에서 통과 기준 미달.

### [START] 2026-12-06 01:44:11 KST

- 계획 읽기: [P6.md](P6.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-06 01:44:11 KST] P2 큐 분리와 기존 피크 환경의 복원 착수

- **문제·요구사항 및 판단 이유:** P6에서 확정 Email이 대량 작업과 공유 큐를 썼고 3,000 VU가 이전 환경과 달랐음
- **실제 변경 파일·코드·설정:** 구현 전 설계. 기존 예약 확정 Routing Key 및 신뢰성 정책을 사용하고 대량 Email에 전용 Binding과 독립 Listener를 둔다.
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 성공했던 P2의 분리된 큐를 최종 코드·배포·P6 합성 발행 경로에 일치시킨다. 기존 피크 기록의 자원·X/Y·부하 경로를 복원해 재측정한다.
- **코드 읽기/이해 순서:** results/p2/isolation-pilot.md → NotificationRabbitConfig → EmailConsumer → P6 발행기 → 기존 대기열 실행 기록
- **검증 명령·조건:** 현재 소스와 P2 실험을 확인. 실제 반영 및 후속 측정 미실행.
- **실행 결과·관측·해석:** P6 최종 앱에는 notification.bulk Binding·전용 Listener가 없고 P6 발행기는 기본 reservation.confirmed를 사용했다.
- **증거(로그·run_id·커밋·메트릭):** P2 isolation-pilot.md 및 P6 기존 bulk-300/1000.json
- **남은 위험·다음 단계:** 최소 큐 변경 및 기존 피크 설정 실측

### [2026-12-06 01:50:03 KST] 확정 Email 및 대량 Email 전용 큐와 리스너 배포

- **문제·요구사항 및 판단 이유:** P6의 합성 주입과 예매 확정이 동일 Email 큐에 적체
- **실제 변경 파일·코드·설정:** NotificationRabbitConfig, EmailConsumer, application.yml, docker-compose.yml 및 P6 발행 경로
- **어떻게 동작하는가(실행 흐름·트랜잭션):** notification.bulk 전용 바인딩과 리스너 2개, reservation.confirmed 전용 Email 리스너 1개
- **코드 읽기/이해 순서:** 브로커 바인딩 → 리스너 → P6 verify-load.py 합성 발행 → NotificationEmailRoutingTest
- **검증 명령·조건:** ./gradlew test bootJar --offline, docker compose config --quiet, OCI 격리 RabbitMQ list_bindings/list_queues 및 JAR SHA-256 대조
- **실행 결과·관측·해석:** Gradle 15건 통과, 외부 조건부 테스트 5건 skip. 브로커에서 확정·대량 분리와 Consumer 1·2개 관측, 앱 헬스 UP
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/
- **남은 위험·다음 단계:** 300 및 1,000건/s 기존 P6 병렬 조건 대사

### [2026-12-06 01:53:04 KST] 부하 중 Email 리스너 상한 확인 및 교정

- **문제·요구사항 및 판단 이유:** 숫자 하나로 설정한 concurrency가 공용 컨테이너의 최대값 3을 상속함
- **실제 변경 파일·코드·설정:** EmailConsumer 리스너 min-max를 각각 1-1과 2-2로 고정할 수 있게 변경
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 실제 RabbitMQ에서 300/s 부하 중 확정 2, 대량 3개까지 관측해 초기값과 최대값 모두 지정
- **코드 읽기/이해 순서:** EmailConsumer.java 및 RabbitMQ list_consumers 출력
- **검증 명령·조건:** 동적 확장 빌드 300/s 정상 종료, 로컬 최종 Gradle test와 bootJar 성공
- **실행 결과·관측·해석:** 확정 Email p95 0.420초 및 237/237, 선점 p95 120.476ms, 합성 12,000/12,000. 의도한 리스너 수의 결과는 후속 측정
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/bulk-300-initial-sizing.json
- **남은 위험·다음 단계:** 최종 JAR에서 배포 값 및 부하 시 소비자 수를 재검증

### [2026-12-06 01:57:48 KST] 3,000 VU Run37 입력 복원

- **문제·요구사항 및 판단 이유:** 최초 P6는 X=200·Y=25, Join 일제 시작과 1초 폴링, 앱·MySQL CPU 제한의 별도 조건
- **실제 변경 파일·코드·설정:** scripts/p6/peak-run37.json, verify-load.py와 재현 절차
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Run37의 X=200·Y=300, 30초 Join 분산, 2초 폴링을 원본에서 복사하고 Redis 검증도 실제 실행 설정의 X/Y를 사용
- **코드 읽기/이해 순서:** Run37 pilot-config.json → scripts/p6/peak-run37.json → verify-load.py → OCI 런타임 대조
- **검증 명령·조건:** python3 -m py_compile, k6 테스트 11건, docker compose config 및 diff check 통과
- **실행 결과·관측·해석:** Run37 서버 설정의 격리 배포를 준비. 현재 Mac은 과거 핫스팟 경로와 달라 12개 SSH 터널로 검증할 예정
- **증거(로그·run_id·커밋·메트릭):** scripts/p6/peak-run37.json, k6/results/20261202T182536.911340KST_musical-high_target-vu-3000_reselection_run-01/pilot-config.json
- **남은 위험·다음 단계:** Email 병렬 대사 다음에 피크 측정과 원본 Nginx 및 Redis 대조

### [2026-12-06 02:01:53 KST] 고정 리스너 정상 부하 및 300건/s 대사

- **문제·요구사항 및 판단 이유:** 초기값과 최대값을 고정한 JAR의 품질 측정
- **실제 변경 파일·코드·설정:** OCI 격리 앱을 해시 a93f797c… JAR로 교체하고 2/1.25 vCPU 제한 유지
- **어떻게 동작하는가(실행 흐름·트랜잭션):** RabbitMQ에서 300/s 중 확정 1개, 대량 2개 확인
- **코드 읽기/이해 순서:** normal-fixed.json, bulk-300-fixed.json, bulk-300-runtime.txt 및 bulk-300-resources.txt
- **검증 명령·조건:** 8 Journey/s × 40초, 합성 300 events/s × 40초, 원본 k6 지연과 DB 전수 대사
- **실행 결과·관측·해석:** 정상 SLO 통과. 300/s에서 확정 237건, 합성 12,000건 전수 수락, 무결성 위반 0. 확정 Email p95 0.411초. 좌석 조회와 선점 p95 132.366ms·130.003ms 미달
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/decision.md와 각 실행 JSON
- **남은 위험·다음 단계:** 고정 1,000/s와 복원 피크를 대사하고 300/s에 앱 CPU 제한 단독 비교

### [2026-12-06 02:08:07 KST] 고정 리스너 1,000건/s 전수 대사

- **문제·요구사항 및 판단 이유:** 대량 큐 분리 뒤 확정 Email과 예매, 대량 처리 지연을 각각 판정
- **실제 변경 파일·코드·설정:** 동일 OCI 앱을 유지하며 40,000건 발행 및 전달 결과 기록
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 강제 상한은 확정 1개와 대량 2개, 실제 RabbitMQ 소비자 수 대조
- **코드 읽기/이해 순서:** bulk-1000-fixed.json 및 bulk-1000-server-http.json
- **검증 명령·조건:** 1,000 events/s × 40초, 예매 8 Journey/s × 40초, eventId 대사
- **실행 결과·관측·해석:** 확정 236/236 p95 0.372초, 선점 p95 90.641ms, 전체 예매 SLO 통과. 대량 40,000/40,000 수락, p95 308.792초로 300초 목표 미달. 무결성 위반 0
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/bulk-1000-fixed.json
- **남은 위험·다음 단계:** 피크 및 300/s 앱 CPU 대조, 대량 소비자 3개 고정의 1,000건/s 결과를 별도 비교

### [2026-12-06 02:15:15 KST] Run37 서버 설정으로 3,000 VU 재검증

- **문제·요구사항 및 판단 이유:** 피크 최초 실행과 과거 Run37 환경 설정 차이를 복원
- **실제 변경 파일·코드·설정:** 격리 OCI 앱·MySQL CPU 제한 제거, X/Y 200/300, Worker 256×2, Join 1,000 및 좌석 조회 300 설정과 Run37 k6 프로필 적용
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 12개 SSH 터널, 원본 Nginx·Redis·Hikari·DB 데이터 대사 교차 확인
- **코드 읽기/이해 순서:** peak-x200.json, peak-x200-nginx.json, peak-resources.txt와 peak-x200-unknown.tsv
- **검증 명령·조건:** 3,000 VU, 1,500석, 종료까지 Hikari·브로커·DB 대사와 SLO 판정
- **실행 결과·관측·해석:** 입장·Journey 3,000/3,000, Join 및 대기 p95 통과. Status·예매·확정 Email SLO 미달. 503 239건, Hikari timeout 최대 표본 246건. 좌석 이중판매 0, 알림 2건 UNKNOWN 및 k6/DB 판매 좌석 불일치
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/decision.md 및 피크 JSON
- **남은 위험·다음 단계:** 충족하지 못한 피크 지표에 활동 Permit 100 단독 대조. 핫스팟 공개 전달 경로 재현은 미확인

### [2026-12-06 02:17:49 KST] 300건/s에서 앱 CPU 제한만 해제

- **문제·요구사항 및 판단 이유:** 동일 조건의 앱 CPU throttling 관측을 바탕으로 잔여 예매 지연 확인
- **실제 변경 파일·코드·설정:** 같은 JAR와 리스너 1/2, MySQL 1.25 vCPU 유지. 앱 CPU 제한 2에서 무제한으로 변경하고 JVM ActiveProcessorCount=2 유지
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 정상 1회로 워밍업한 후 300/s를 40초 재주입
- **코드 읽기/이해 순서:** oci-mixed-uncapped.txt, bulk-300-app-uncapped.json
- **검증 명령·조건:** 좌석 조회·선점 표본과 확정/합성 Email을 같은 방식으로 대사
- **실행 결과·관측·해석:** 조회 p95 132.366→89.264ms, 선점 130.003→106.990ms. 선점 SLO 100ms 미달 지속. Email p95 0.390초, 합성 12,000/12,000, 정합성 통과
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/bulk-300-app-uncapped.json
- **남은 위험·다음 단계:** 1,000/s에 대량 리스너 3개 대조 및 피크 X=100 비교

### [2026-12-06 02:24:07 KST] 1,000건/s 대량 리스너 3개 고정 대조

- **문제·요구사항 및 판단 이유:** 리스너 2개의 대량 Email p95가 300초 목표를 8.792초 초과
- **실제 변경 파일·코드·설정:** 동일 JAR, 확정 리스너 1개, 앱 2/MySQL 1.25 vCPU 유지, 대량 리스너만 2개에서 3개로 변경
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 동일 40초 합성 발행과 예매 부하로 거래 처리 요구와 배출 속도를 동시에 측정
- **코드 읽기/이해 순서:** bulk-1000-three.json, bulk-1000-three-runtime.txt
- **검증 명령·조건:** 기존 대량 2개와 대사 및 k6 SLO 비교
- **실행 결과·관측·해석:** 대량 p95 308.792→246.201초, 40,000/40,000 및 무결성 통과. 선점 p95 90.641→116.222ms 미달. 확정 Email p95 0.438초. 기본 2개 유지
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/bulk-1000-three.json
- **남은 위험·다음 단계:** 피크 X=100 대조 완주 및 P6 종료 판정

### [2026-12-06 02:28:58 KST] 피크 Permit 100 대조와 알림 지연 경계 확인

- **문제·요구사항 및 판단 이유:** X=200은 Hikari 타임아웃 이후 HTTP 503 239건과 알림 UNKNOWN 2건 발생
- **실제 변경 파일·코드·설정:** 동일 Run37 부하와 Y=300에서 Permit X를 100으로 변경. 테스트 계정 재사용 및 새 좌석 fixture
- **어떻게 동작하는가(실행 흐름·트랜잭션):** API·Nginx·Hikari와 Outbox 발생→발행 완료→Delivery 최초 INSERT→수락 커밋 DB 시각으로 교차 확인
- **코드 읽기/이해 순서:** peak-x100.json, peak-x100-nginx.json, peak-delivery-stages.json
- **검증 명령·조건:** 3,000 VU, 1,500석, k6 8,745개 API 계약 응답 및 906개 결제·세 채널 전수 대사
- **실행 결과·관측·해석:** 503, 중복·누락 및 좌석 위반 0건. 선점 p95 2.917초, Status p95 2.511초, 확정 Email p95 95.294초로 미달. Outbox 발행 완료 p95 54.346초 및 발행 완료부터 첫 Email 저장 p95 60.079초
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/decision.md 및 실행별 JSON
- **남은 위험·다음 단계:** 프로젝트 종료 보류. 피크 직접 핫스팟 경로 미실행 및 운영 Provider T09 미검증을 유지

### [2026-12-06 02:30:13 KST] 후속 검증 Gate와 증거 검증 완료

- **문제·요구사항 및 판단 이유:** 재검증 결과를 재현 가능하게 남기고 P6 종료 여부 확인
- **실제 변경 파일·코드·설정:** 최종 판정과 README 갱신, 계정·토큰을 제외한 원시 증거 압축, OCI P6 컨테이너 중지
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 원시 k6·RabbitMQ·Nginx·DB로 실행별 JSON 재대사, 최초 증거는 별도 보존
- **코드 읽기/이해 순서:** results/p6/follow-up/decision.md와 p6-follow-up-evidence.sha256
- **검증 명령·조건:** Gradle 15건 통과·조건부 5건 skip, k6 도구 테스트 11건, phase_docs.py check P6, SHA-256, gzip 검사, diff check
- **실행 결과·관측·해석:** phase_docs.py CHECK PASSED로 기록과 Gate 검토를 확인. 원시 증거 184개 파일 및 실행 결과 6개 일치. 성능 SLO Gate는 미달로 종료 보류
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/p6-follow-up-evidence.tar.gz와 SHA-256, oci-end-state.txt
- **남은 위험·다음 단계:** 후속 판정에 병렬·피크 미달 및 핫스팟·운영 Provider 미확인 기록

### [START] 2026-12-06 11:35:17 KST

- 계획 읽기: [P6.md](P6.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-06 11:35:17 KST] X=100 피크에서 Relay 및 Consumer 지연 구간 계측 착수

- **문제·요구사항 및 판단 이유:** 이벤트 생성에서 발행 완료 p95 54.346초, 발행 완료에서 Email Delivery 첫 저장 p95 60.079초의 원인을 분리
- **실제 변경 파일·코드·설정:** 계획. X=100, Y=300 및 확정·대량 Email 리스너 1개·2개 고정
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 동일 운용 경계에서 Claim, 발행, Confirm, 완료 갱신, 수신 및 첫 저장 측정
- **코드 읽기/이해 순서:** NotificationOutboxRelay, NotificationPublisher, EmailConsumer, DeliveryTransactions
- **검증 명령·조건:** 착수
- **실행 결과·관측·해석:** 기존 X=100 결과를 기준으로 계측 전에 구현 및 실행 환경을 확인
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/peak-delivery-stages.json
- **남은 위험·다음 단계:** 동작 보존 계측 배포와 기준선 재실행

### [2026-12-06 11:40:20 KST] Outbox Relay와 Consumer 구간 계측을 적용

- **문제·요구사항 및 판단 이유:** 발행 완료 기준 DB 집계로 Claim·Confirm·완료 트랜잭션을 구분하기 어려웠음
- **실제 변경 파일·코드·설정:** Relay 폴링·Claim·완료, Publisher 제출·Confirm, Consumer 진입·연락처 조회·수신 트랜잭션·INSERT 및 Hikari acquire 히스토그램 추가
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 업무 처리 방식과 Queue/리스너 수 유지. 워밍업 이후 부하 전·종료·배출 후 Prometheus 스냅샷의 차이를 계산
- **코드 읽기/이해 순서:** NotificationOutboxRelay, NotificationPublisher, NotificationDeliveryService, DeliveryTransactions, summarize-stages.py
- **검증 명령·조건:** Gradle test 및 bootJar, OCI JAR 해시 대조, Fake Gateway 스모크와 히스토그램 확인
- **실행 결과·관측·해석:** Relay는 기존에도 배치 발행 후 비동기 Confirm을 처리함. 계측 스모크에서 EMAIL/SMS 각각 61개 INSERT, 61개 ACK가 계측됐고 X=100 기준선 실행 중
- **증거(로그·run_id·커밋·메트릭):** results/p6/relay/baseline-smoke-stages.json 및 oci-baseline.txt
- **남은 위험·다음 단계:** 3,000 VU 계측값으로 적용할 개선 하나 선정

### [2026-12-06 11:42:48 KST] Outbox 완료 상태 배치 쓰기 대조를 계획

- **문제·요구사항 및 판단 이유:** X=100 중간 표본에서 완료 135건 평균 107.254ms, 실제 Confirm join 136건 평균 0.181ms
- **실제 변경 파일·코드·설정:** 예정. Confirm 결과의 완료 상태 쓰기만 배치 단위 트랜잭션으로 처리
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Lease Token 비교와 ACK/Return/NACK/Timeout 정책 유지. 배치 실패 시 기존 건별 트랜잭션으로 복귀
- **코드 읽기/이해 순서:** NotificationOutboxRelay, OutboxTransactions, NotificationOutboxRepository
- **검증 명령·조건:** 중간 Prometheus 표본에서 Claim 실제 작업 평균 407.139ms 및 Hikari 획득 평균 109.850ms 관측
- **실행 결과·관측·해석:** 완료 쓰기가 Relay 스레드의 큰 비중을 차지해 가장 좁은 개선 후보로 선정
- **증거(로그·run_id·커밋·메트릭):** X=100 실행의 stages-before 및 peak-live Prometheus 표본
- **남은 위험·다음 단계:** 갱신 실패 및 Lease 회수 테스트 뒤 동일 X=100과 병렬 SLO 비교

### [2026-12-06 11:51:26 KST] Confirm 결과의 Outbox 완료 쓰기를 배치로 처리

- **문제·요구사항 및 판단 이유:** 두 X=100 기준선에서 건별 완료 쓰기 누적 56.84초 및 63.20초, Relay의 Confirm 블록은 0.05초 이하
- **실제 변경 파일·코드·설정:** OutboxTransactions.finishBatch, 이벤트 ID 일괄 잠금, Lease별 결과 검증, 배치 오류 시 기존 건별 경로
- **어떻게 동작하는가(실행 흐름·트랜잭션):** Confirm을 DB 트랜잭션 밖에서 완료한 뒤 묶어서 쓰고, 실패 시 해당 배치를 롤백하고 이전 건별 트랜잭션으로 처리
- **코드 읽기/이해 순서:** NotificationOutboxRelay, OutboxTransactions, NotificationOutboxRepository 및 배치 회귀 테스트
- **검증 명령·조건:** ./gradlew test bootJar --offline, Lease stale 및 RETURNED 테스트, 배치 쓰기 예외 회귀
- **실행 결과·관측·해석:** Gradle 통과 및 OCI JAR 해시 일치. 동일 계정·X=100·큐 1/2의 피크와 OCI 병렬 부하를 대조 중
- **증거(로그·run_id·커밋·메트릭):** results/p6/relay/control-peak-stages.json, oci-batch.txt
- **남은 위험·다음 단계:** 대조 피크와 병렬 SLO 및 실제 MySQL 배치 쓰기 실패 복구 대사

### [2026-12-06 11:54:51 KST] X=100 피크에서 배치 완료 쓰기와 병목 이동을 확인

- **문제·요구사항 및 판단 이유:** 실제 피크에서 건별 저장과 배치 저장을 같은 워크로드로 비교
- **실제 변경 파일·코드·설정:** JAR만 교체하고 X=100·Y=300·리스너 1/2 유지
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 부하와 배출 구간 분리, Outbox와 Delivery의 DB 시각을 식별자로 대사
- **코드 읽기/이해 순서:** control-peak.json, batch-peak.json, peak-delivery-stages.json
- **검증 명령·조건:** 각 3,000 VU·1,500석, 동일 계정 및 새로운 fixture. 시스템 오류와 데이터 대사 검증
- **실행 결과·관측·해석:** 완료 쓰기 63.200→28.416초, 이벤트에서 발행 완료 p95 52.919→24.244초. 첫 Email 처리 전 p95 51.112→77.326초와 전체 p95 85.046→95.757초로 늘었음. 두 실행 3,000명 완료, 1,500석 및 정합성 통과
- **증거(로그·run_id·커밋·메트릭):** results/p6/relay/decision.md와 피크 JSON 및 Prometheus 집계
- **남은 위험·다음 단계:** 병렬과 배치 실패 대조를 끝내고 기본은 건별 저장, 계측을 유지

### [2026-12-06 11:56:00 KST] 배치 대조의 정상 및 300건/s SLO

- **문제·요구사항 및 판단 이유:** 피크와 별도로 이전 P6의 2/1.25 vCPU 병렬 환경에서 후보를 대사
- **실제 변경 파일·코드·설정:** 앱 2 vCPU, MySQL 1.25 vCPU, 리스너 1/2 고정으로 정상·300·1,000건/s 실행
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 예매 8 Journey/s 및 합성 발행 40초, Fake Gateway와 DB 커밋 대사
- **코드 읽기/이해 순서:** batch-normal-1.json, batch-bulk-300.json
- **검증 명령·조건:** 정상 및 300건/s 계측과 정합성 검증
- **실행 결과·관측·해석:** 두 조건에서 예매와 확정 Email SLO 통과. 300건/s 선점 p95 86.133ms, 확정 Email p95 0.355초, 대량 12,000건 전부 수락
- **증거(로그·run_id·커밋·메트릭):** results/p6/relay/batch-normal-1.json 및 batch-bulk-300.json
- **남은 위험·다음 단계:** 1,000건/s 배출 및 배치 오류 경로 검증

### [2026-12-06 12:04:52 KST] 병렬 SLO 및 실제 배치 오류 복구 대조 완료

- **문제·요구사항 및 판단 이유:** 단일 후보의 적용 여부를 응답시간과 복구 보장으로 함께 판정
- **실제 변경 파일·코드·설정:** 계측과 부하 스냅샷 유지, 배치 후보 변경을 되돌리고 검증 코드까지 재현 패치에 보존. 검증용 OCI 중지
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 동일 리스너·변경 없이 정상 및 300/1,000건/s를 대사. 격리 MySQL의 특정 행 완료 쓰기 실패로 배치 롤백 및 건별 복귀 확인
- **코드 읽기/이해 순서:** results/p6/relay/decision.md, batch-bulk-1000.json, relay-batch-fallback.json
- **검증 명령·조건:** 1,000건/s 최종 예매 SLO, 합성 40,000건 수락, 실제 배치 오류 및 Gradle 계측-only 15건 통과·조건부 5건 skip, k6 파일 검증 11건
- **실행 결과·관측·해석:** 1,000건/s 선점 p95 90.232ms, 확정 Email p95 0.351초 통과. 대량 p95 309.721초 미달. 배치 실패 시 정상 1회, 보류 2회 시도로 성공하며 각각 Gateway 수락 1건. 건별 완료 저장 유지 및 P6 종료 보류
- **증거(로그·run_id·커밋·메트릭):** results/p6/relay의 JSON과 압축 증거
- **남은 위험·다음 단계:** 피크 및 1,000건/s SLO 미달을 판정에 기록

### [START] 2026-12-06 14:09:13 KST

- 계획 읽기: [P6.md](P6.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-06 14:09:14 KST] 연결 풀 격리와 확정 Email 리스너의 마지막 비교 착수

- **문제·요구사항 및 판단 이유:** X=100 피크에서 공용 Hikari 획득 대기와 확정 Email Ready의 가설을 검증
- **실제 변경 파일·코드·설정:** 계획. 단일 풀 30·확정 1, 예매 24/알림 6·확정 1, 같은 분리 풀·확정 2를 비교
- **어떻게 동작하는가(실행 흐름·트랜잭션):** JVM·MySQL·전체 풀 30·Bulk 리스너 2·X=100/Y=300 고정, 동일 RabbitMQ 및 Fake Gateway
- **코드 읽기/이해 순서:** 예매 Outbox 쓰기와 Relay/Consumer 트랜잭션 진입점, P6 k6 및 RabbitMQ Prometheus
- **검증 명령·조건:** 착수, 실험 프리셋과 원시 증거 보존
- **실행 결과·관측·해석:** 기존 P6 지연 기준은 유지하고 미달 목표와 수용 범위를 기록한 뒤 개발 종료
- **증거(로그·run_id·커밋·메트릭):** results/p6/relay/decision.md
- **남은 위험·다음 단계:** 격리 환경을 기동하고 선택적 DataSource 경계를 검증

### [2026-12-06 14:15:59 KST] 24/6 풀 실험과 RabbitMQ 처리율 계측 준비

- **문제·요구사항 및 판단 이유:** 전체 MySQL 앱 연결 수를 유지하면서 백그라운드 알림의 자원 경합 확인
- **실제 변경 파일·코드·설정:** 실험 프로필의 Hikari 예매 24·알림 6, 작업 진입점별 라우팅, RabbitMQ 공식 브로커 지표 및 관리 API ACK 표본
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 작업 종료 시 스레드 라우팅 초기화. 예매·Outbox 쓰기의 기존 원자성과 DB 스키마 유지
- **코드 읽기/이해 순서:** NotificationPoolExperiment, NotificationDbScope 및 Relay·Delivery 호출 경계
- **검증 명령·조건:** ./gradlew test bootJar --offline, 같은 H2 DB 조회와 예외 뒤 경로 복원, OCI JAR 전송 해시 대조
- **실행 결과·관측·해석:** 실험 빌드 및 회귀 통과. 공용 30과 분리 24/6을 순차 대조 중
- **증거(로그·run_id·커밋·메트릭):** results/p6/closure/oci-shared.txt, oci-split-jar.txt, shared-resources.jsonl
- **남은 위험·다음 단계:** 단일 풀/확정 1 → 분리 풀/확정 1 → 분리 풀/확정 2의 X=100 결과 판정

### [2026-12-06 14:17:28 KST] 공용 30 연결의 X=100 피크 기준선 완료

- **문제·요구사항 및 판단 이유:** P6 최종 대조의 현재 OCI 기준을 같은 시드로 재측정
- **실제 변경 파일·코드·설정:** 공용 Hikari 30, 확정 Consumer 1개 설정 유지
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 예약 및 채널별 식별자 대사와 관리 API ACK, 연결 풀 표본
- **코드 읽기/이해 순서:** results/p6/closure/shared-peak.json와 shared-resources.jsonl
- **검증 명령·조건:** 3,000 VU, 1,500석, SSH 터널 12개
- **실행 결과·관측·해석:** 3,000명 종결과 정합성 통과. 선점 p95 2.383초, 확정 Email p95 78.380초. 분리 배포에서 Hikari 상한 24/6을 확인
- **증거(로그·run_id·커밋·메트릭):** results/p6/closure/shared-peak.json 및 oci-split-one.txt
- **남은 위험·다음 단계:** 분리 풀 1개와 2개 결과를 비교하고 개발 종료 판정

### [2026-12-06 14:19:49 KST] 예매 24/알림 6·확정 Consumer 1개 대조 완료

- **문제·요구사항 및 판단 이유:** 전체 연결 한도 30을 고정한 풀 격리의 피크 효과 비교
- **실제 변경 파일·코드·설정:** 단일 풀에서 같은 MySQL을 사용하는 예매·알림 풀로 분리
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 계정·부하 설정·Consumer 수 유지 및 기존 Outbox/채널 데이터 대사
- **코드 읽기/이해 순서:** results/p6/closure/split-one-peak.json, split-one-peak-stages.json
- **검증 명령·조건:** OCI 실측 풀 상한 24/6, 3,000 VU, P6 SLO 도구
- **실행 결과·관측·해석:** 3,000명 종료 및 정합성 통과. 선점 p95 2.383→2.749초, 확정 Email p95 78.380→77.641초. 피크 SLO 미달
- **증거(로그·run_id·커밋·메트릭):** results/p6/closure/split-one-peak.json와 oci-split-one.txt
- **남은 위험·다음 단계:** 같은 풀에서 확정 Consumer만 2개로 늘린 마지막 대조

### [2026-12-06 14:26:10 KST] 마지막 Consumer 2개 대조 및 개발 종료

- **문제·요구사항 및 판단 이유:** 설정 탐색을 마치고 동일 하드웨어에서 확인한 수용 범위와 미달 기록
- **실제 변경 파일·코드·설정:** 실험용 DataSource 코드는 재현 패치로 보존. 공용 풀 30과 확정 Email Consumer 1개 및 브로커·Relay 계측 유지
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 동일 분리 풀에서 확정 Consumer만 변경. ACK율·Ready/Unacked·Capacity·풀 획득 및 DB와 이벤트 대사
- **코드 읽기/이해 순서:** results/p6/closure/decision.md, comparison.json, split-two-peak.json
- **검증 명령·조건:** 세 피크 각 3,000명·1,500석·오류/위반 0. Gradle test 및 bootJar·k6 테스트 11개·Compose 프리플라이트 통과, OCI 격리 서비스 정리
- **실행 결과·관측·해석:** 확정 Consumer를 2개로 바꾸면 Email p95 77.641→65.134초와 Ready 최대 427→98, 입장 대기 p95 91.272→135.909초. 미달 SLO를 보존하고 개발을 종료
- **증거(로그·run_id·커밋·메트릭):** results/p6/closure 최종 판정 및 원시 파일
- **남은 위험·다음 단계:** 종료 상태. 피크 지연과 실배송 검증의 범위를 문서에 기록

### [START] 2026-12-06 20:27:21 KST

- 계획 읽기: [P6.md](P6.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-06 20:45:06 KST] 피크 사전검증 하네스 구현 및 OCI 읽기 전용 검증

- **문제·요구사항 및 판단 이유:** P6 피크 부하를 실행하기 전에 전달 설정과 실제 격리 배포 상태가 일치하는지 확인하고, 차이가 있으면 계정·연락처·좌석 fixture 생성 전에 중단하도록 한다.
- **실제 변경 파일·코드·설정:** notification/scripts/p6/preflight.py, peak-run37.preflight.json, peak-x100.preflight.json, peak-run37-direct.preflight.json, test_preflight.py, verify-load.py, P6 실행 README, k6 README, results/p6/follow-up/preflight-20261206-blocked.json
- **어떻게 동작하는가(실행 흐름·트랜잭션):** verify-load.py가 pilot-config.json을 저장한 직후, prepare_accounts·mint_contacts·fixture보다 먼저 preflight를 호출한다. 시나리오 핵심 JSON 설정, P6 컨테이너의 상태·이미지·NanoCPU·purpose label·전용 네트워크, 허용된 런타임 환경변수, Queue health, RabbitMQ의 확정/대량 Email Binding·Consumer·Ready/Unacked, Nginx Join/좌석 rate limit·gzip, 실제 요청 경로 health를 읽기 전용으로 대조한다. SSH 경로는 측정에서 쓸 12개 loopback 터널을 열어 health를 확인하고 종료한다. 불일치하면 peak/preflight.json을 남기고 실행을 막는다.
- **코드 읽기/이해 순서:** scripts/p6/peak-run37.preflight.json에서 X=200/Y=300 시나리오와 런타임 기준을 확인하고, scripts/p6/preflight.py의 evaluate 및 collect_snapshot을 읽은 뒤 verify-load.py의 run에서 gate 호출 위치를 확인한다. X=100 및 direct 경로는 각 manifest에서 명시적으로 기준을 상속·변경한다.
- **검증 명령·조건:** PYTHONDONTWRITEBYTECODE=1 python3 docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/test_preflight.py; python3 -m json.tool로 3개 manifest 파싱; ast.parse로 preflight.py·verify-load.py·test_preflight.py 문법 확인; git diff --check; 실제 OCI에서 preflight.py를 실행해 Docker/RabbitMQ/Nginx/Health를 읽기 전용 조회.
- **실행 결과·관측·해석:** 오프라인 결정론적 테스트 9개 통과, manifest JSON·Python 문법·diff check 통과. 실제 OCI 사전검사는 BLOCK 19건으로 종료했다. 기준 JSON SHA-256은 전달 JSON과 같았지만, P6 app·MySQL·RabbitMQ·Redis·Queue 2개·Nginx 후보 컨테이너가 모두 exited 상태여서 구성 및 부하 경로를 확인할 수 없었다. preflight는 부하를 발생시키지 않았고 계정·DB seed·fixture 작업도 시작하지 않았다.
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/preflight-20261206-blocked.json; 실행 명령은 scripts/p6/README.md의 후속 피크 재검증 절 참조
- **남은 위험·다음 단계:** 격리 P6 컨테이너를 의도한 Run37 또는 X=100 manifest 조건으로 기동한 뒤 preflight를 다시 실행한다. PASS일 때만 peak 부하를 진행한다. 이번 실행은 서비스가 중지된 환경의 차단 확인이며 피크 성능 검증은 미실행.

### [2026-12-06 20:49:32 KST] 건강한 운영 스택과 P6 격리 스택 구분 재확인

- **문제·요구사항 및 판단 이유:** 사용자가 OCI 서비스가 healthy라고 알려 재확인했다. 첫 preflight의 BLOCK이 단순 지연인지, 현재 활성 컨테이너가 P6 대상인지 구분한다.
- **실제 변경 파일·코드·설정:** results/p6/follow-up/preflight-20261206-recheck.json 추가
- **어떻게 동작하는가(실행 흐름·트랜잭션):** P6 preflight를 다시 읽기 전용 실행하고, 별도로 docker ps에서 실행 중 컨테이너의 이름·이미지·상태만 조회했다. 앱 환경변수, 로그, DB 데이터는 조회하지 않았다.
- **코드 읽기/이해 순서:** preflight 재검증 JSON의 컨테이너 역할별 상태를 본 뒤 `docker ps` 목록을 P6 실행 안내 및 기존 OCI 배포 기록과 비교한다.
- **검증 명령·조건:** 실제 OCI read-only preflight 및 ssh imticket docker ps --format ...
- **실행 결과·관측·해석:** P6 preflight는 다시 BLOCK 19건이었다. 기대한 P6 컨테이너 후보는 전부 exited였다. 현재 healthy인 것은 imticket-v2 운영 앱·MySQL·Nginx·Queue·Redis와 P0 RabbitMQ/Mailpit이며, P6 별도 네트워크의 app-peak-restored·mysql·rabbitmq·redis·Queue·Nginx는 실행 중이 아니다. 워크로드 JSON 해시는 기준과 일치했다. 부하와 DB 쓰기는 실행하지 않았다.
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/preflight-20261206-recheck.json; P6_Exec.md의 [2026-12-06] 재확인 항목
- **남은 위험·다음 단계:** OCI에서 기존 imticket-p6 전용 Run37 컨테이너만 정해진 의존 순서로 시작한다. health를 확인한 뒤 standalone preflight를 실행하고 PASS일 때만 사용자가 의도한 피크 부하를 시작한다. 운영 imticket-v2 Compose는 건드리지 않는다.

### [2026-12-06 20:53:04 KST] P6 Run37 preflight 재검증 통과 및 RabbitMQ CLI 출력 형식 수정

- **문제·요구사항 및 판단 이유:** P6 전용 컨테이너가 기동됐다고 사용자가 알려 재검증했다. 환경은 준비됐지만 rabbitmqctl이 테이블 앞에 vhost 안내 문장을 출력해 기존 사전검사가 잘못 차단했다.
- **실제 변경 파일·코드·설정:** notification/scripts/p6/preflight.py 및 test_preflight.py, results/p6/follow-up/preflight-20261206-readycheck.json, preflight-20261206-parserfix.json
- **어떻게 동작하는가(실행 흐름·트랜잭션):** RabbitMQ binding 수집에서 탭이 없는 vhost 안내행은 건너뛰고 실제 tabular binding 행만 파싱하도록 수정했다. 앱·MySQL·RabbitMQ·Redis·Queue 2개·Nginx의 상태와 허용 필드, Queue health, 이메일 큐 consumer/적체, Nginx 조건, 12개 터널 health는 기존 읽기 전용 검증 경로로 확인했다.
- **코드 읽기/이해 순서:** preflight.py의 parse_binding_output, collect_snapshot 및 evaluate 순서로 본다. 테스트는 rabbitmqctl 안내행과 default exchange의 빈 source 필드를 포함한다.
- **검증 명령·조건:** PYTHONDONTWRITEBYTECODE=1 python3 docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/test_preflight.py; Python ast.parse 및 git diff --check; P6 OCI preflight 실행.
- **실행 결과·관측·해석:** 오프라인 테스트 10개 통과. 실제 P6 상태는 PASS, findingCount=0이다. 앱·MySQL·RabbitMQ·Redis·두 Queue·Nginx의 기준 상태, Queue health, 확정 Email 1개·대량 Email 2개 consumer, 주요 큐 Ready/Unacked 0, Nginx rate limit/gzip 및 sharded SSH 경로를 확인했다. DLQ ready 메시지는 1건씩 남아 있으나 preflight 기준 대상인 주 큐 적체와는 분리되어 있다. 부하와 DB 쓰기는 아직 시작하지 않았다.
- **증거(로그·run_id·커밋·메트릭):** results/p6/follow-up/preflight-20261206-parserfix.json; test_preflight.py 10 tests OK
- **남은 위험·다음 단계:** 동일 Run37 manifest/config으로 verify-load.py peak를 실행해 격리 P6 DB에서 Journey, SLO, 큐 drain 및 정합성 결과를 수집한다.

### [2026-12-06 20:57:03 KST] 계정 준비 전 관리 터널 preflight 보강 및 부분 실행 재개 안전성

- **문제·요구사항 및 판단 이유:** Run37 실행에서 데이터 준비가 preflight 뒤 시작됐지만 로컬 앱 API 터널 38080이 없어 첫 계정 요청이 ConnectionRefused로 중단됐다. 기존 README에 관리 터널 의존성이 있었으나 preflight가 확인하지 못했다.
- **실제 변경 파일·코드·설정:** notification/scripts/p6/preflight.py, peak-run37.preflight.json, test_preflight.py, verify-load.py의 시나리오 출력 재개 가드, P6 실행 README
- **어떻게 동작하는가(실행 흐름·트랜잭션):** preflight가 이제 localhost:38080 Actuator와 localhost:35692 RabbitMQ 상세 메트릭 tunnel을 확인하고 누락 시 계정/API 준비 전에 BLOCK한다. 실패로 만들어진 시나리오 폴더가 pilot-config.json 및 preflight.json만 포함할 때만 재개를 허용하며 fixture·baseline 등 실행 산출물이 있으면 새 scratch 경로를 요구한다. 기존 3000계정 로컬 credential pool은 mode 0600이며 현재 작업 경로에서 재사용할 수 있다.
- **코드 읽기/이해 순서:** manifest localDependencies → preflight.py probe_management/evaluate → verify-load.py run의 출력 디렉터리 가드 및 peak 준비 순서 → README 관리 터널 명령
- **검증 명령·조건:** PYTHONDONTWRITEBYTECODE=1 python3 docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/test_preflight.py (11 tests); Python ast.parse, JSON 파싱 및 git diff --check. 초기 새 인자 테스트 1건 실패는 X=100 평가 호출에 management 결과를 추가해 수정한 뒤 전체 통과.
- **실행 결과·관측·해석:** 첫 runner 시도는 peak preflight PASS 이후 `127.0.0.1:38080` 연결 거부로 첫 `/api/auth/register`에서 종료했다. 12개 터널 부하 실행·fixture 생성·연락처 SQL은 시작되지 않았다. 사전 저장된 로컬 credential pool만 생성됐고, 이 파일의 인증정보는 문서나 저장소에 복사하지 않았다. 관리 tunnel 검사와 출력 재개 가드를 추가했다.
- **증거(로그·run_id·커밋·메트릭):** 현재 scratch: /tmp/imticket-p6-run.H6bYUozF (peak/preflight.json 및 mode 0600 peak-accounts.local.json); 다음 실행도 이 경로를 재사용해 중복 등록 위험을 줄인다.
- **남은 위험·다음 단계:** P6 README의 SSH 관리 포트 38080·35692 tunnel을 열고 최신 preflight PASS를 확인한 다음, 같은 scratch 경로와 Run37 설정으로 peak를 재개한다.

### [2026-12-06 21:12:02 KST] OCI Run37 피크 재검증 결과 기록

- **문제·요구사항 및 판단 이유:** 사용자가 별도로 기동한 P6 OCI 격리 스택에서 Run37 피크 부하를 실행하고 기존 P6 SLO와 정합성을 확인
- **실제 변경 파일·코드·설정:** docs/notification/results/p6/follow-up/run37-20261206/에 실행 요약, 원본 집계, 사전검사, broker 표본 및 압축 raw k6 points 추가; P6_Exec.md 누적 기록
- **어떻게 동작하는가(실행 흐름·트랜잭션):** X=200/Y=300 대기열, 3000 VU, 1500석, SSH shard 12개 조건으로 부하 실행; 예약·결제·Outbox·Email·SMS·In-App을 DB와 Test Gateway 결과로 대사하고 큐 drain을 표본 확인
- **코드 읽기/이해 순서:** P6 계획 → results/p6/follow-up/run37-20261206/README.md → run37-summary.json → decision.json 및 p2-audit.json → broker-samples.jsonl
- **검증 명령·조건:** 사전검사 PASS findingCount=0; P6_PEAK_CONFIG=docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/peak-run37.json P6_PREFLIGHT_MANIFEST=docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/peak-run37.preflight.json python3 docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/verify-load.py /tmp/imticket-p6-run.H6bYUozF peak; verify-load 종료 코드 0, k6 종료 코드 99; gzip -t 및 SHA256SUMS 대조 통과
- **실행 결과·관측·해석:** 3000/3000 여정 terminal, Dropped iteration 0; 정확 응답 9040/9926(91.074%, 목표 99.9%), HTTP 503 886. Join p95 739.785ms, Status p95 957.227ms/p99 6010.850ms, 대기 p95 104.398초. 좌석 조회·선점·결제 확인 p95/p99 모두 피크 SLO 미달. Email 701/702, p95 122.160초; SMS 695/702, p95 108.656초. PUBLISHED→UNKNOWN 8건(Email 1, SMS 7), 전체 integrity audit false; 결제 누락 및 좌석 위반은 각각 0. 주 큐 Ready/Unacked는 drain 후 0이나 DLQ는 Email 1→2, SMS 1→7. root cause는 자원 시계열 부재로 미확정이며 단일 실행이라 이전 X=100 결과와 개선율 비교 불가
- **증거(로그·run_id·커밋·메트릭):** docs/notification/results/p6/follow-up/run37-20261206/README.md, run37-summary.json, decision.json, p2-audit.json, k6-points.json.gz, SHA256SUMS
- **남은 위험·다음 단계:** 추가 최적화를 진행하지 말고 이 결과를 X=200/Y=300의 추가 단일 관측으로 보존. 원인 규명이 필요하다고 결정되면 같은 전달·부하 조건에서 부하 발생기, CPU/GC, Hikari, MySQL wait 시계열을 동시에 수집하는 통제 재실험을 설계; 본 실행만으로 원인이나 X=100 대비 효과를 단정하지 않음

### [2026-12-06 21:13:05 KST] Run37 원본 압축 검증 및 로컬 민감 산출물 정리

- **문제·요구사항 및 판단 이유:** 원본 k6 points는 수백 MB이고 실행 scratch에는 토큰과 테스트 계정 자료가 포함되어 있어 검증 가능한 압축 증거만 보존하고 로컬 비밀 산출물을 제거
- **실제 변경 파일·코드·설정:** results/p6/follow-up/run37-20261206/k6-points.json.gz 및 SHA256SUMS 유지; /tmp/imticket-p6-run.H6bYUozF scratch 전체 삭제
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 압축 파일을 gzip -t로 확인하고 압축 해제 스트림의 SHA-256을 원본 SHA와 비교한 뒤 민감한 계정·토큰 파일, 원본 raw와 임시 로그가 있던 scratch를 제거
- **코드 읽기/이해 순서:** run37-20261206/README.md → SHA256SUMS → run37-summary.json
- **검증 명령·조건:** gzip -t 통과; 압축 해제 SHA-256 af9902cb8065d8e2fd79c1116cc4474246503935a2552a1b2b6a162438535948이 원본 해시와 일치; 파일별 SHA256SUMS 대조 통과
- **실행 결과·관측·해석:** 446086419바이트 raw points를 18042169바이트 gzip으로 보존. 로컬 scratch와 테스트 계정·토큰·중복 비압축 raw 파일을 삭제했고 요약·판정·broker 표본·압축 raw 증거는 저장소 결과 폴더에 유지
- **증거(로그·run_id·커밋·메트릭):** docs/notification/results/p6/follow-up/run37-20261206/k6-points.json.gz, SHA256SUMS, README.md
- **남은 위험·다음 단계:** 재실행이 필요하면 새 전용 scratch를 만들고 3000 계정 준비와 P6 preflight부터 다시 수행; 기존 로컬 토큰 파일을 재사용한다고 가정하지 않음

### [START] 2026-12-16 17:03:58 KST

- 계획 읽기: [P6.md](P6.md)
- 시작 상태: 진행 중
- 원칙: 구현 내용과 수치는 실제 실행 후 `record`로 누적

### [2026-12-16 17:15:04 KST] DTO·enum 구조 정리와 메트릭 책임 분리

- **문제·요구사항 및 판단 이유:** 도메인 타입과 API 계약을 별도 패키지에서 찾을 수 있게 하고 서비스의 계측 책임을 줄인다.
- **실제 변경 파일·코드·설정:** src/main/java의 constant, dto, repository/projection, metrics 및 분리된 서비스·컨트롤러·스케줄러; src/test/java의 testsupport fixture와 테스트 설정 파일
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 내부 enum·record·헬퍼를 전용 파일로 이동하고, 예약·알림·좌석 캐시 메트릭 호출을 기능별 metrics 컴포넌트로 이동했다. 기존 지표 이름과 태그를 유지했다.
- **코드 읽기/이해 순서:** constant 패키지 → DTO·projection → 기능별 metrics → 해당 service/controller/worker 순으로 확인한다.
- **검증 명령·조건:** 중첩 타입과 MeterRegistry 호출 정적 검색, 프로젝트 import 경로 확인, git diff --check. Gradle 테스트는 미실행.
- **실행 결과·관측·해석:** 중첩 타입 선언이 운영·테스트 소스에서 검색되지 않았고, 운영 코드의 MeterRegistry 호출은 metrics 패키지에만 남았다. 프로젝트 import 정적 경로 확인과 diff 공백 검사는 문제 없이 끝났다. 테스트는 미실행.
- **증거(로그·run_id·커밋·메트릭):** 정적 검색 결과: nested class/enum/record 0건, metrics 패키지 바깥의 MeterRegistry API 0건. git diff --check 출력 없음.
- **남은 위험·다음 단계:** 기능 회귀 테스트는 사용자 요청에 따라 실행하지 않았다. P6 종료 판정과 기존 성능 기록은 변경하지 않았다.

### [2026-12-16 17:15:16 KST] P6 실행 기록 검사 결과

- **문제·요구사항 및 판단 이유:** 이번 구조 변경의 실제 확인 범위와 기존 P6 종료 기록을 기록 문서 규칙에 따라 확인한다.
- **실제 변경 파일·코드·설정:** docs/imticket_notification_Phases_P0-P6_v2/docs/notification/P6_Exec.md
- **어떻게 동작하는가(실행 흐름·트랜잭션):** phase_docs.py check P6가 시작 항목과 변경 기록 및 Gate 검토 여부를 확인했다.
- **코드 읽기/이해 순서:** P6_Exec.md의 신규 DTO·enum 및 metrics 항목과 기존 Phase 판정을 함께 읽는다.
- **검증 명령·조건:** python3 docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/phase_docs.py check P6
- **실행 결과·관측·해석:** CHECK PASSED: record exists and gate was reviewed. 도구 출력은 Gate 검토 여부이며 테스트 통과를 의미하지 않는다. 기능 테스트는 미실행이다.
- **증거(로그·run_id·커밋·메트릭):** P6: plan=yes started=True records=44 gate_review_needed=False
- **남은 위험·다음 단계:** P6의 기존 개발 종료 및 미달 SLO 판정은 유지한다.

### [2026-12-16 17:25:42 KST] 예약 phase metric 호출 컴파일 오류 수정

- **문제·요구사항 및 판단 이유:** PR CI가 ReservationCreationService에 남은 예전 계측 메서드 호출로 compileJava에서 실패했다.
- **실제 변경 파일·코드·설정:** src/main/java/org/example/ticket/reservation/service/ReservationCreationService.java; P6_Exec.md
- **어떻게 동작하는가(실행 흐름·트랜잭션):** member_reference 구간 호출을 ReservationMetrics.measurePhase로 연결해 서비스에서 이동된 메트릭 API를 사용하도록 했다.
- **코드 읽기/이해 순서:** ReservationCreationService.create의 phase 계측 호출과 reservation/metrics/ReservationMetrics.measurePhase를 확인한다.
- **검증 명령·조건:** GitHub Actions PR #3 run 49752838293 로그에서 compileJava 실패를 확인했다. 수정 후 정적 검색을 수행하며 로컬 테스트는 미실행.
- **실행 결과·관측·해석:** 실패 원인은 ReservationCreationService.java:79의 measurePhase 심볼 누락이다. metrics.measurePhase로 수정했고, CI 재실행은 수정 브랜치 push 후 확인한다.
- **증거(로그·run_id·커밋·메트릭):** PR #3 commit d28c115a0ad155702bd95c607ce4edf946903a07, workflow run 49752838293
- **남은 위험·다음 단계:** 수정 커밋을 push한 뒤 CI를 확인하고 병합 여부를 결정한다.

### [2026-12-16 17:26:00 KST] P6 기록 검사 결과: CI 컴파일 수정

- **문제·요구사항 및 판단 이유:** CI 실패 원인 및 수정 항목을 기록한 뒤 P6 실행 문서의 Gate 검토 상태를 확인했다.
- **실제 변경 파일·코드·설정:** docs/imticket_notification_Phases_P0-P6_v2/docs/notification/P6_Exec.md
- **어떻게 동작하는가(실행 흐름·트랜잭션):** phase_docs.py check P6가 시작 기록, 실행 기록, Gate 검토 여부를 확인했다.
- **코드 읽기/이해 순서:** P6_Exec.md의 신규 수정 기록과 기존 종료 판정을 함께 확인한다.
- **검증 명령·조건:** python3 docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/phase_docs.py check P6
- **실행 결과·관측·해석:** CHECK PASSED: 기록이 있고 Gate 검토가 완료됐다. 이 검사는 CI 통과를 뜻하지 않으며 수정 브랜치 CI는 재실행 대기 중이다.
- **증거(로그·run_id·커밋·메트릭):** P6: plan=yes started=True records=46 gate_review_needed=False
- **남은 위험·다음 단계:** 수정 커밋 push 후 PR #3 CI 완료를 확인한다.

### [2026-12-16 17:27:41 KST] Outbox 테스트의 외부 enum 참조 수정

- **문제·요구사항 및 판단 이유:** PR CI의 compileTestJava에서 제거된 OutboxTransactions.Outcome 참조가 세 곳 발견됐다.
- **실제 변경 파일·코드·설정:** src/test/java/org/example/ticket/notification/outbox/OutboxTransactionsTest.java; P6_Exec.md
- **어떻게 동작하는가(실행 흐름·트랜잭션):** 테스트의 ACK와 TIMEOUT 값을 분리된 NotificationPublishOutcome enum으로 변경했다.
- **코드 읽기/이해 순서:** OutboxTransactionsTest.finish 호출과 notification/constant/NotificationPublishOutcome을 확인한다.
- **검증 명령·조건:** GitHub Actions PR #3 run 49753241757 로그에서 세 심볼 오류를 확인했다. 수정 후 정적 검색을 수행하고 로컬 테스트는 미실행.
- **실행 결과·관측·해석:** 세 호출을 NotificationPublishOutcome.ACK/TIMEOUT으로 수정했다. CI 재실행은 커밋 push 후 확인한다.
- **증거(로그·run_id·커밋·메트릭):** PR #3 commit 7023a3b328005f8ed8b698d89a4ec7401d8ad638, workflow run 49753241757
- **남은 위험·다음 단계:** 수정 커밋을 push해 compileTestJava와 전체 CI를 다시 확인한다.

### [2026-12-16 17:27:59 KST] P6 기록 검사 결과: 외부 enum 참조 수정

- **문제·요구사항 및 판단 이유:** 컴파일 실패 수정 내역을 남긴 뒤 P6 실행 문서의 Gate 검토 상태를 확인했다.
- **실제 변경 파일·코드·설정:** docs/imticket_notification_Phases_P0-P6_v2/docs/notification/P6_Exec.md
- **어떻게 동작하는가(실행 흐름·트랜잭션):** phase_docs.py check P6가 시작 기록, 누적 기록, Gate 검토 여부를 확인했다.
- **코드 읽기/이해 순서:** P6_Exec.md의 신규 실패·수정 기록과 기존 종료 판정을 확인한다.
- **검증 명령·조건:** python3 docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/phase_docs.py check P6
- **실행 결과·관측·해석:** CHECK PASSED: 기록과 Gate 검토가 확인됐다. 이 검사는 테스트 통과를 뜻하지 않으며 CI는 수정 push 후 재실행한다.
- **증거(로그·run_id·커밋·메트릭):** P6: plan=yes started=True records=48 gate_review_needed=False
- **남은 위험·다음 단계:** PR #3 CI를 다시 확인한다.


## Phase 판정

- 상태: 개발·실험 종료. 공용 Hikari 30과 확정 Email Consumer 1개, 건별 완료 저장 및 구간 계측 유지. 연결 풀 분리와 확정 Consumer 2개의 대조를 마쳤고 피크 지연과 1,000건/s 대량 Email p95는 미달로 기록했다.
- 추가 Run37 재검증: 2026-12-06 X=200/Y=300, 12개 SSH shard 단일 실행은 사전검사 통과 후 booking/admission/Email/SMS SLO 및 전체 정합성 audit에 미달했다. X=100 종료 검증과 조건이 달라 개선율 비교로 사용하지 않는다. [Run37 결과](results/p6/follow-up/run37-20261206/README.md)
- 검증 완료: 정상·팬아웃 SLO, P3/P4/P5 장애 및 기존 기능 회귀. 최종 3회는 X=100에서 모두 3,000명 입장 및 종결, 1,500석 판매, 시스템 오류와 정합성 위반 0건을 확인했다.
- 미확인: P1 및 P2 동일 조건의 처리 성능, 기존 P4 DB의 OCI 내 이행 재실행, 피크의 기존 핫스팟 공개 전달 경로 재현, 운영 Email/SMS 실발송 및 메일함 도달(P5 T09).
- 미달 Gate와 수용 범위는 최종 판정에 기록했다. [최종 수용 범위](results/p6/closure/decision.md) · [최초 판정](results/p6/decision.md) · [큐 분리 및 피크 검증](results/p6/follow-up/decision.md) · [Relay 계측 및 대조](results/p6/relay/decision.md)
- `phase_docs.py check P6`는 `CHECK PASSED`다. 압축본 SHA-256과 내부 결과를 대조했다. [종료 증거 SHA-256](results/p6/closure/p6-closure-evidence.sha256)
