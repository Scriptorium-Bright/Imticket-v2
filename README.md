# Imticket-v2

Spring Boot 기반 공연 티켓 예매 시스템입니다. 좌석 조회와 선점, 결제, 예매 알림을 처리하고 Redis 대기열과 Nginx로 예매 유입을 조절합니다.

## 주요 기능

- 회원 가입·로그인과 JWT 인증
- 공연장, 공연, 회차, 좌석 관리
- 좌석 현황 조회와 선택 좌석 금액 확인
- MySQL 비관적 잠금을 이용한 좌석 선점, 7분 결제 대기, 예약 만료 처리
- 멱등 키 기반 예약·결제 요청 처리와 Fake·PortOne 결제 검증
- Transactional Outbox와 RabbitMQ를 이용한 Email·SMS 발송
- 인앱 알림, 반환 좌석 구독, 판매 오픈 알림
- Redis 입장 Permit, Nginx 요청 제한
- Actuator·Micrometer 메트릭, Prometheus·Grafana 대시보드

## 기술 스택

| 영역 | 기술 |
|---|---|
| 애플리케이션 | Java 21, Spring Boot 3.4.4, Spring Data JPA, Spring Security |
| 데이터·메시징 | MySQL 8.4, Redis, RabbitMQ |
| 트래픽·모니터링 | Nginx, Actuator, Micrometer, Prometheus, Grafana |
| 개발·진단 | Docker Compose, GitHub Actions, JFR, async-profiler |

## 문서

- [실험 결과](docs/실험_결과.md)
- [실험 재현 안내](docs/재현_안내.md)
- [Gzip 응답 전달 분석](docs/results/02_응답_전달과_Gzip.md)
- [대기열 설계와 부하 실험](docs/results/06_Nginx_및_Redis_대기열_비교.md)
- [좌석 캐시 아키텍처 비교](docs/cache-architecture/README.md)
- [대기열·알림 코드 읽기 순서](docs/대기열_알림_코드_해부.md)
- [알림 설계와 실행 기록](docs/imticket_notification_Phases_P0-P6_v2/docs/notification/README.md)

## 로컬 실행

```bash
cp .env.example .env
docker compose up --build
```

기존 P4 MySQL 데이터를 재사용할 때는 앱을 시작하기 전에 [Outbox 이행 SQL](docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p5/upgrade-mysql.sql)을 적용합니다.

| 서비스 | 주소 |
|---|---|
| 애플리케이션 | `http://localhost:8080` |
| Health | `http://localhost:8080/actuator/health` |
| Metrics | `http://localhost:8080/actuator/prometheus` |
| Prometheus | `http://localhost:9090` |
| Grafana | `http://localhost:3000` (`admin` / `admin`) |
| MySQL | `localhost:3306` |

Grafana의 `Imticket-v2 Baseline` 대시보드에서 HTTP 지연과 처리량, Hikari, Tomcat, JVM 지표를 확인할 수 있습니다.

Java 환경에서 실행하려면 다음 명령을 사용합니다.

```bash
./gradlew test
./gradlew bootRun
```

JFR과 async-profiler 진단 스크립트는 `scripts/diagnostics/`에 있습니다. 결과는 Git에서 제외되는 `profiles/`에 저장됩니다.

## 예매 API 흐름

1. `POST /api/auth/register` 또는 `POST /api/auth/login`
2. `POST /api/catalog/halls`
3. `POST /api/catalog/performances`
4. `POST /api/catalog/performances/{performanceId}/times`
5. `GET /api/seats/{performanceTimeId}`
6. `POST /api/seats/selection-summary`
7. `POST /api/reservations/pre-reserve`
8. `POST /api/payments/prepare`
9. `POST /api/payments/{paymentOrderId}/verify`
10. `GET /api/reservations/{reservationId}`

좌석 요약 API는 조회 시점의 상태와 금액을 반환합니다. 예약 생성 API는 좌석 상태를 다시 확인하고 잠금을 획득합니다. 예약과 결제 요청에는 `Idempotency-Key` 헤더를 사용합니다.

## CI

`main`, `develop` 브랜치의 push와 pull request에서 GitHub Actions가 테스트, 실행 JAR, Docker 이미지를 확인합니다.
