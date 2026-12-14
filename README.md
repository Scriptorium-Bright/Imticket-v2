# Imticket-v2

티켓 예매 흐름을 다시 검증하기 위한 Spring Boot 기반 프로젝트입니다.

## 성능 실험

첫 좌석 조회에서 실패가 몰려 응답 쓰기와 연결 수용을 조사했습니다. 두 구간의 대기를 줄인 뒤에는 DB 연결 획득과 같은 Worker의 다음 작업 지연을 확인했습니다. 2026-10-19까지의 실험이며, 실험 종료 뒤 서버 설정을 복원했습니다.

| 문서 | 내용 |
|---|---|
| [실험 설계](docs/실험_설계.md) | 사용자 행동, 부하 조건, 측정·판정 기준 |
| [실험 결과](docs/실험_결과.md) | 첫 조회 실패부터 Gzip·backlog 비교와 남은 DB 연결 대기까지 |
| [재현 안내](docs/재현_안내.md) | 실행 명령, 결과 파일, 과거 원본의 위치와 복원 방법 |
| [대기열 포트폴리오](docs/대기열_포트폴리오.md) | 핵심 아키텍처 결정과 검증 성과를 정리한 채용용 3개 섹션 요약 |
| [대기열 기술 분석](docs/대기열_기술분석.md) | 상세 실험 과정, 설계 근거, 실패 분석과 원자료 링크 |
| [대기열·알림 코드 해부](docs/대기열_알림_코드_해부.md) | Queue부터 Notification P0~P6까지의 호출 흐름, 구현 이유, 검토 결과와 코드 읽기 순서 |
| [Performance Review Skill 검증 기록](docs/performance-review-baseline/README.md) | 성능 리뷰 Skill의 평가 방법, 실행 결과와 검증 한계 |

과거 계획·검토 문서와 개별 실행 보고서는 로컬 `performance-results/archives/열람본/`에 보관합니다.

개발 도구 제안은 [AI 코딩 결과 검증 하네스](docs/AI_코딩_검증_하네스.md)에 한 페이지 분량으로 정리했습니다.

## 기술 스택

- Java 21
- Spring Boot 3.4.4
- Spring Data JPA
- Spring Security
- MySQL 8.4
- RabbitMQ
- Nginx / Redis 대기열
- Spring Boot Actuator / Micrometer
- Prometheus / Grafana
- JDK Flight Recorder / async-profiler
- Docker / Docker Compose
- GitHub Actions

## 현재 구현 범위

- 아이디/비밀번호 기반 최소 회원 인증과 JWT 발급
- 공연장 좌석 템플릿, 공연, 회차, 좌석 생성
- 회차별 좌석 현황 DB 조회
- 선택 좌석 정보와 총액 확인
- MySQL 비관적 잠금 기반 좌석 선점
- 7분 결제 대기 예약과 만료 처리
- 멱등 키 기반 예약 중복 요청 처리
- 결제 주문 생성과 Fake/PortOne 결제 검증 adapter
- 결제 완료와 예약 만료가 경합할 때 예약/좌석/결제 상태 반영
- 본인 예약 상세 정보 조회
- Transactional Outbox와 RabbitMQ를 통한 예매 확정 Email·SMS 전달
- 본인 인앱 알림함, 반환 좌석 구독, 판매 오픈 예약 알림
- Redis 기반 입장 Permit 및 Nginx 예매 API 유입 제어
- Actuator 기반 애플리케이션 및 JVM 메트릭 수집
- Prometheus 수집과 Grafana baseline 대시보드
- 필요 시 JFR과 async-profiler로 CPU, allocation, lock 분석

대기열은 실행 설정에서 활성화합니다. 알림의 보장 범위와 검증 이력은 [알림 개발·실험 기록](docs/imticket_notification_Phases_P0-P6_v2/docs/notification/README.md)에 있습니다.

P6 정상 부하와 인앱 팬아웃은 SLO를 충족했습니다. 확정 Email과 대량 Email을 분리한 뒤 확정 Email 지연도 개선됐습니다. X=100 피크 세 실행에서 3,000명 전원 여정 종료와 1,500석 판매, 데이터 정합성을 확인했습니다. 피크 응답시간과 1,000건/s 대량 Email SLO는 미달 상태로 종료했습니다. 최근 Run37은 X=200/Y=300의 별도 조건에서 수행되어 실패 기록으로 남아 있으며 X=100 결과와 성능 개선율 비교에 사용하지 않았습니다. [최종 수용 범위](docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p6/closure/decision.md) · [Run37 결과](docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p6/follow-up/run37-20261206/README.md) · [Relay 계측 및 대조](docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p6/relay/decision.md) · [재현 명령](docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/README.md)

## 실행

```bash
cp .env.example .env
docker compose up --build
```

기존 P4 MySQL에 적용할 때는 P5부터 추가된 이벤트를 저장할 수 있도록 앱 기동 전에 [Outbox 이행 SQL](docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p5/upgrade-mysql.sql)을 적용합니다. 운영 연락처와 로컬 테스트 Gateway 설정은 [알림 API 및 운영 설정](docs/imticket_notification_Phases_P0-P6_v2/docs/notification/P5.md#10-api-및-운영-설정)에 정리했습니다.

실행 후 아래 주소에서 확인할 수 있습니다.

- 애플리케이션: `http://localhost:8080`
- Actuator health: `http://localhost:8080/actuator/health`
- Prometheus metrics: `http://localhost:8080/actuator/prometheus`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000` (기본 계정 `admin/admin`)
- MySQL: `localhost:3306`

Grafana의 `Imticket-v2 Baseline` 대시보드에서 HTTP 처리량과 p50/p95/p99, Hikari, Tomcat, JVM CPU/heap/allocation/GC/thread 지표를 함께 확인할 수 있습니다.

로컬에서 Gradle로 실행하려면 다음 명령을 사용합니다.

```bash
./gradlew test
./gradlew bootRun
```

## JVM 진단

JFR과 async-profiler는 기본적으로 실행하지 않습니다. Grafana에서 이상 징후를 확인한 뒤 필요한 구간에서만 기록합니다.

다음 명령으로 60초 동안 JFR을 기록할 수 있습니다.

```bash
./scripts/diagnostics/jfr-record.sh 60s
```

async-profiler:

```bash
./scripts/diagnostics/profile.sh cpu 30
./scripts/diagnostics/profile.sh wall 30
./scripts/diagnostics/profile.sh alloc 30
./scripts/diagnostics/profile.sh lock 30
```

결과 파일은 로컬 `profiles/`에 생성되며 Git 추적 대상에서 제외됩니다. Docker Desktop에서 Linux perf event 접근이 제한된 환경의 진단에는 `wall` 또는 JFR을 사용할 수 있습니다.

## 기본 API 흐름

1. `POST /api/auth/register` 또는 `POST /api/auth/login`
2. `POST /api/catalog/halls`
3. `POST /api/catalog/performances`
4. `POST /api/catalog/performances/{performanceId}/times`
5. `GET /api/seats/{performanceTimeId}`
6. `POST /api/seats/selection-summary`
7. `POST /api/reservations/pre-reserve`
8. `POST /api/payments/prepare`
9. 외부 결제
10. `POST /api/payments/{paymentOrderId}/verify`
11. `GET /api/reservations/{reservationId}`

선택 좌석 정보 조회는 조회 시점의 상태를 보여줍니다. 실제 선점은 `/api/reservations/pre-reserve`에서 좌석 상태를 다시 검증하고 잠금을 획득할 때 이루어집니다.

예약과 결제 요청은 `Idempotency-Key` 헤더를 사용합니다.

## CI

`develop`, `main` push 및 Pull Request에서 다음을 검증합니다.

- 테스트
- Spring Boot 실행 JAR 빌드
- Docker 이미지 빌드
