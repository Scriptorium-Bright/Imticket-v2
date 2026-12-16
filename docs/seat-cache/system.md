# 현재 시스템 · 좌석 조회와 예매 생명주기

기준 코드 `38d8867`. 아래 경로는 구현에서 확인했다. SQL은 JPQL과 엔티티 매핑에서 읽은 논리 형태다. Hibernate가 전송한 SQL, 인덱스 선택, 실제 읽은 행 수는 V0에서 확보한다.

## 1. 요청 진입과 좌석 생성

1. [Nginx](../../nginx/default.conf.template)는 좌석 지도에 서버 전체가 공유하는 rate limit을 적용한다. Compose 기본값은 25 r/s, burst 200, 초과 응답은 429다. burst 안의 초과 요청에는 지연이 생길 수 있다. Join은 별도 제한을 받는다. `QUEUE_AUTH_DIRECTIVE` 활성 시 좌석 지도·선택·예매·결제 경로에서 Queue permit을 검사한다. [gzip 설정](../../nginx/nginx.conf)도 응답 크기와 CPU에 영향을 준다.
2. [Queue 서버](../../queue-service/server.py) 두 인스턴스는 회차별 `imticket:queue:{id}`의 waiting/active/admitted ZSET과 sequence를 공유한다. Lua가 join·입장·lease 갱신·leave를 처리하며 status poll도 쓰기를 일으킨다. Compose 기본 게이트는 비활성이고 활성 시 X=200, Y=25/s, lease=120초가 기본이다. 기존 실험 override와 다를 수 있다. Redis 7.4 이미지와 queue 전용 볼륨에서 AOF를 켠다. 좌석 재고는 이 Redis에 저장하지 않는다. [Compose](../../docker-compose.yml) · [Spring 의존성](../../build.gradle)
3. [CatalogController](../../src/main/java/org/example/ticket/catalog/controller/CatalogController.java)의 `POST /api/catalog/halls`, `/api/catalog/performances`, `/api/catalog/performances/{id}/times`가 생성 진입점이다. [VenueService](../../src/main/java/org/example/ticket/venue/service/VenueService.java)가 홀과 좌석 템플릿을 저장한다. [PerformanceService](../../src/main/java/org/example/ticket/performance/service/PerformanceService.java)는 공연과 등급 가격표를 기록하고 회차 생성 TX에서 [SeatProvisioningService](../../src/main/java/org/example/ticket/seat/service/SeatProvisioningService.java)를 호출한다. 가격표와 정렬된 홀 템플릿을 읽고 템플릿당 `AVAILABLE` 좌석 1개를 `saveAll`로 저장한다. `saveAll` 호출만으로 JDBC 배치를 단정할 수 없다.

## 2. 조회 SQL과 반환 행 수

| 호출 → Repository | SQL 논리 형태 | 앱에 반환되는 행 |
| --- | --- | --- |
| `GET /api/seats/{performanceTimeId}` → `findSeatMap` | `SELECT id, seat_section, seat_row, seat_number, seat_grade, price, seat_status FROM seat WHERE performance_time_id = ? ORDER BY id` | 페이지·상태 필터 없이 회차 전체. 3,000석 fixture면 3,000행, 없는 회차면 0행 |
| `POST /api/seats/selection-summary` → `findSeatSelection` | 같은 projection에 `AND id IN (...)` 추가 | 중복 ID는 DB 조회 전에 거부. 모두 같은 회차면 요청 고유 ID 수만큼. 일부 누락 시 400. 상태가 응답에 있지만 이 경로는 AVAILABLE 여부를 강제하거나 선점하지 않는다 |
| `GET /api/reservations/{id}` → `findById`, `findSeatResponsesByReservationId` | 예약 단건 조회 후 `reserved_seat JOIN seat` projection | 예약 최대 1행. 소유권 확인 후 좌석 링크 수만큼. 연결된 좌석의 현재 상태를 표시 |
| 반환 알림 → `existsByPerformanceTimeIdAndIdInAndStatus` | 회차·반환 좌석 ID·AVAILABLE 조건의 존재 확인 | 소비자는 존재 여부를 받는다. 실제 SELECT 형태와 읽는 행은 V0에서 확인 |
| 선점/확정/만료 → `findByPerformanceTimeIdAndIdsForUpdate` / `findByIdsForUpdate` | 회차+ID 목록 또는 ID 목록으로 엔티티 조회, ID 정렬, `PESSIMISTIC_WRITE` | 일치하는 좌석 수. 회차가 조회 조건인 선점은 요청 수와 대조. 결제·만료는 기존 예약 링크에서 대상 추출 |

좌석 지도는 [SeatController](../../src/main/java/org/example/ticket/seat/controller/SeatController.java)에서 바로 [SeatRepository](../../src/main/java/org/example/ticket/seat/repository/SeatRepository.java)의 DTO projection을 호출한다. 선택 요약과 [예약 상세](../../src/main/java/org/example/ticket/reservation/service/ReservationQueryService.java)는 읽기 전용 서비스 TX로 처리한다. [Seat 매핑](../../src/main/java/org/example/ticket/seat/domain/Seat.java)은 PK, `(performance_time_id, seat_status)` 인덱스와 회차 내 위치 유니크 키를 선언한다. 반환 행, Performance Schema의 examined rows, InnoDB 논리 페이지 읽기, 장치 I/O는 서로 다른 단위다.

## 3. 트랜잭션과 쓰기

| 업무 | 잠금·검증과 TX 경계 | 커밋되는 쓰기 |
| --- | --- | --- |
| `POST /api/reservations/pre-reserve` claim | [BookingService](../../src/main/java/org/example/ticket/reservation/service/ReservationBookingService.java)에서 회원+키 유일성, 정규화 요청 hash, 30초 lease, attempt token. [IdempotencyService](../../src/main/java/org/example/ticket/reservation/service/ReservationIdempotencyService.java)의 `REQUIRES_NEW`에서 생성, 조회, 회수, 실패 기록. 성공 replay는 기존 예약 반환 | 신규 claim INSERT, 만료 claim 회수 UPDATE, 해당 token 소유자의 업무 실패 시 FAILED UPDATE. 비업무 예외·crash 후에는 PROCESSING이 남을 수 있다 |
| 선점/예약 생성 | [CreationService](../../src/main/java/org/example/ticket/reservation/service/ReservationCreationService.java)의 TX에서 claim 잠금·소유권 검사 → 좌석 잠금 쿼리 ID 오름차순 → 회차·수량·AVAILABLE 검사 | 선택한 k석의 LOCKED, 예약 `PENDING_PAYMENT` 1건, 좌석 연결 k건, claim SUCCEEDED. 기본은 dirty checking/cascade. 별도 플래그로 native 조건부 UPDATE 및 JDBC multi-row 링크 INSERT 가능. 선점 만료 기본 7분 |
| `POST /api/payments/prepare` | [PreparationService](../../src/main/java/org/example/ticket/payment/service/PaymentPreparationService.java) TX에서 회원+결제 키 및 hash 재사용, 예약 잠금·소유자·PENDING_PAYMENT 검사. 이 단계에서 시각 기준 만료를 직접 검사하는 분기는 없다 | 신규 주문 READY 및 시도 READY 각 1건. 예약당 주문, 회원+키, merchant order ID 유니크. 동시에 들어온 신규 요청에서 유니크 충돌 후 기존 응답 반환까지 보장하는 별도 분기는 보이지 않는다 |
| `POST /api/payments/{paymentOrderId}/verify` | [VerificationService](../../src/main/java/org/example/ticket/payment/service/PaymentVerificationService.java)는 주문 소유 확인 후 PG 조회. 이후 [CompletionService](../../src/main/java/org/example/ticket/payment/service/PaymentCompletionService.java) TX에서 예약 → 링크 조회 → 좌석 → 주문 잠금, 완료 상태 재실행 방어, 승인 식별자·금액·통화 비교 | 승인 시도 VERIFIED, 정상은 CONFIRMED·좌석 RESERVED·주문 APPLIED·확정 Outbox. 만료 후 승인은 REFUND_PENDING과 해당 Outbox. 아직 PENDING이면 만료·좌석 반환·만료 Outbox도 같은 TX에 포함. PAID_UNAPPLIED는 이 메서드 안에서 설정 후 최종 상태로 넘어간다 |
| 시간 경과/결제 확인 시 만료 | [Scheduler](../../src/main/java/org/example/ticket/reservation/service/ReservationExpirationScheduler.java)는 기본 30초 fixed delay, 최대 1,000건. [ExpirationService](../../src/main/java/org/example/ticket/reservation/service/ReservationExpirationService.java) TX에서 후보 조회 → 예약 잠금·재검사 → 링크 및 좌석 잠금 → [ExpiryTransition](../../src/main/java/org/example/ticket/reservation/service/ReservationExpiryTransition.java) | 예약 EXPIRED, LOCKED 좌석만 AVAILABLE, 예약 만료 이벤트 및 반환 좌석이 있을 때 좌석 반환 Outbox. 과거 링크는 남는다 |
| 알림 | [OutboxWriter](../../src/main/java/org/example/ticket/notification/outbox/OutboxWriter.java)는 `MANDATORY`로 업무 TX에 참여하고 알림 활성일 때 기록한다. [Relay](../../src/main/java/org/example/ticket/notification/outbox/NotificationOutboxRelay.java)가 별도 단계에서 RabbitMQ로 발행 | Outbox lease·발행/재시도 상태 및 downstream 처리. 이 쓰기도 실험 DB 부하에 포함 |

**읽을 때 확인할 점**

- `AVAILABLE → LOCKED → RESERVED`, 만료 시 `LOCKED → AVAILABLE`. `Seat.version`은 JPA 낙관적 버전이고 native 선점도 증가시킨다. 지금의 선점 동시성 제어는 비관적 락과 상태 검사다. 코드의 정렬 의도와 DB 실행계획상 실제 잠금 순서를 구분한다.
- [ReservedSeat](../../src/main/java/org/example/ticket/reservation/domain/ReservedSeat.java)의 유일 제약은 `(reservation_id, seat_id)`다. 서로 다른 예약이 같은 좌석을 참조하는 이력은 가능하다. 완료 경로는 좌석 상태나 현재 선점 token을 따로 비교하고 확정하지 않는다. 따라서 V3/V4에서 현재 선점 권한을 잃은 예약이 확정할 수 없도록 기존 직렬화와 동등한 조건을 설계해야 한다.
- 만료 배치는 스케줄에서 받은 `now`, 완료 서비스는 TX 안의 현재 시간으로 `expiredAt.isBefore(...)`를 비교한다. 승인 시각이 만료 전이더라도 DB 반영이 늦으면 현재 분기는 환불 대기로 갈 수 있다. 경계 순간, 만료 배치 지연, PG 응답 지연을 따로 재현한다.
- [InAppNotifications.releasedPage](../../src/main/java/org/example/ticket/notification/inbox/InAppNotifications.java)는 READ_COMMITTED TX에서 2분 이벤트 유효 시간과 반환 좌석 중 현재 AVAILABLE인 좌석의 존재 여부를 확인한다. V3/V4가 물리 좌석 상태를 지연 반영하면 consumer가 정상 반환을 건너뛰거나, 다시 선점된 좌석이 AVAILABLE로 남은 경우 잘못 알릴 수 있다. 두 경우 모두 알림 호환성을 검증한다.
- [PortOne 클라이언트](../../src/main/java/org/example/ticket/payment/gateway/PortOnePaymentGatewayClient.java)는 `GET /payments/{paymentId}`로 조회한다. merchant ID를 결제 조회 ID로 쓴다. 승인 직후 앱이 종료되면 DB에 READY 주문만 남을 수 있고 동일 주문으로 재조회 가능하다. 그 주문을 자동으로 찾아 대사하거나 실제 환불까지 수행하는 경로는 조사한 운영 소스에서 확인하지 못했다. Fake PG는 승인 이력을 가진 외부 시스템의 역할을 할 수 없으므로 F10에서는 별도 상태를 보존하는 테스트 PG가 필요하다.

## 4. DB 설정과 확인 범위

- [application.yml](../../src/main/resources/application.yml) 기본은 Hikari 최대 30, 최소 유휴 5, 커넥션 획득 제한 3초, 연결 초기화 SQL로 InnoDB 행 잠금 대기 3초. 두 timeout은 측정 경계가 다르다. JPA `ddl-auto=update`, `open-in-view=false`. Tomcat 최대 200, 최소 spare 10. bulk 최적화 두 플래그는 기본 false.
- Compose의 MySQL 8.4는 데이터 볼륨을 사용한다. 격리 수준, Buffer Pool, Redo 용량, fsync/binlog 정책을 명시한 설정은 확인하지 못했다. 예매·결제·만료 업무 TX는 격리 수준을 지정하지 않는다. MySQL의 문서상 기본 격리 수준은 REPEATABLE READ다. 배포 값은 앱 세션과 글로벌 설정을 별도로 조회한다. [격리 수준](https://dev.mysql.com/doc/refman/8.4/en/innodb-transaction-isolation-levels.html)
- V0 사전 수집 대상은 이미지 digest와 MySQL 버전, `transaction_isolation`, `innodb_lock_wait_timeout`, `innodb_buffer_pool_size`, `innodb_redo_log_capacity`, `Innodb_redo_log_capacity_resized`, `innodb_log_buffer_size`, `innodb_flush_log_at_trx_commit`, `sync_binlog`, `log_bin`, `innodb_flush_method`, 테이블 DDL/인덱스, Redis persistence·maxmemory 설정과 실제 장치 매핑이다. 현재 실행 값은 미확인. [InnoDB 시스템 변수](https://dev.mysql.com/doc/refman/8.4/en/innodb-parameters.html)
