# Phase 0 Exec · 코드 조사와 실험 설계 기록

- 기준 코드 `38d8867` (`main`). 작업 트리에 기존 로컬 변경이 있는 상태에서 조사했다. 새 실험의 실행 증거는 이 기준과 구분한다.
- 환경: 로컬 저장소의 소스·설정·기존 산출물 정적 열람. 라이브 서버 설정, OCI, Docker, SQL 및 부하 테스트는 이번 조사에서 실행하지 않았다.
- 이 문서는 의미 있는 조사·결정·검증 단위로 기록을 추가한다. 실행 결과가 뒤집혀도 원기록을 보존한다.

## 01. 범위와 기록 규칙 확인

- `git status --short`, `git log -5 --oneline`, `rg --files --hidden -g AGENTS.md`로 기준 코드, 작업 트리, 규칙을 확인했다.
- Notification 전용 `AGENTS.md`의 자동 기록 도구는 알림 Phase 경로에 쓰므로 좌석 프로젝트에는 별도 `docs/seat-cache/`를 사용한다. Plan/Exec 분리, 작업별 기록 추가, 증거·미실행 표기와 Gate 판정 방식은 적용한다.

## 02. 좌석·예매·결제 경로 추적

- `rg -n`과 `cat`으로 `seat`, `reservation`, `payment`, `notification/outbox`의 컨트롤러, 서비스, 도메인, Repository를 조사했다. `SeatController → SeatRepository`, `ReservationBookingService → ReservationCreationService`, `PaymentVerificationService → PaymentCompletionService`, `ReservationExpirationService → ReservationExpiryTransition` 순으로 읽었다.
- 지도는 회차 전체 projection 한 건을 요청한다. 예약과 결제의 안전성은 현재 DB 잠금과 트랜잭션에 의존한다. `reserved_seat` 유니크 키는 예약과 좌석의 쌍이다. 결제 승인 조회는 DB 완료 트랜잭션 바깥이며, 운영 소스에서 전용 자동 대사·환불 실행 경로는 찾지 못했다. 실제 SQL·실행계획과 이 경계에서의 장애 결과는 미확인이다.

## 03. 환경과 기존 계측 조사

- `application.yml`, `docker-compose.yml`, Nginx, Queue 서버, Prometheus/Grafana 구성, `k6/scripts`, SLO 및 기존 결과의 소스와 기록을 열람했다.
- 기존 러너로 한 회차 검증을 시작할 수 있다. 다회차와 물리 I/O, 결제 대사를 위한 계측은 추가 설계가 필요하다. 이전 Run13은 좌석 수와 workload 판정이 이번 V0와 달라 진단 자료로 분류한다.
- MySQL 8.4, Redis, Spring, k6, PortOne, sysstat 문서를 확인했다. 출처와 적용 지점은 [공식 레퍼런스](references.md)에 정리한다.

## 04. 분석 결과와 후속 계획 작성

- [시스템 분석](system.md)에 조회 SQL의 논리 형태, 요청당 반환 행, 생명주기별 쓰기와 잠금, PG 재조회 및 배포 미확인 항목을 기록했다.
- [정합성과 설계](strategy.md)에 I01–I08 및 V0–V4 후보를 기록했다. V3/V4에서 성공한 예약의 DB 권한 경계와 투영을 분리한다는 검토 결정을 남겼다. 새 DB 권한 기록이 필요하면 해당 비용도 측정한다.
- [V0 Plan](P1_V0_Plan.md)에 단일 회차 CLI 재사용과 다회차 영향 범위, 수집기와 원자료 계획을 기록했다. 기존 러너의 1,000/1,500석 검증은 확인했으며 3,000석과 다회차 지원은 Phase 1 과제로 남겼다.
- [장애·복구 계획](recovery.md)에 F01–F13 및 R1–R4, PG 승인 유실과 복구 시점 판정 절차를 정의했다. [프로젝트 인덱스](README.md)에 Phase별 흐름과 Gate를 연결했다.

## 05. 교차 확인과 Phase 0 판정

- `rg -n 'existsByPerformanceTimeIdAndIdInAndStatus|releasedPage' src/main/java`로 반환 알림에서도 MySQL AVAILABLE 상태를 읽는 것을 확인했다. 지연 투영이 반환 알림을 건너뛰게 할 수 있어 I08과 코드 분석에 추가했다.
- [V0 Plan](P1_V0_Plan.md)의 두 k6 runner 명령을 `--plan`으로 실행해 각각 종료 코드 0을 확인했다. 이 경로는 구성과 조회 계획만 출력한다. 서버 접속, fixture 변경, 부하 테스트는 미실행이다.
- Python으로 문서 8개와 로컬 링크 66개, V0–V4·I01–I08·F01–F13·R1–R4 범위와 공백을 점검했다. `git status --short --untracked-files=all`에서 이번 추가 파일은 `docs/seat-cache/` 아래에 있다.
- **Phase 0 문서 작성 완료, 검토 대기.** 캐시 구현·업무 코드 변경은 미실행이다. DB 실제 SQL과 실행계획, OCI 런타임·디스크 귀속, 3,000석·다회차 부하, PG 대사와 장애 복구 수치는 미확인이다. 검토 후 Phase 1 Exec에 V0 사전 점검을 시작한다.
