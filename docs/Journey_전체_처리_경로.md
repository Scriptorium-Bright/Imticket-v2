# 예매 Journey 전체 처리 경로

좌석 조회가 느리면 서버 안의 어느 클래스를 먼저 봐야 할까? 요청을 받은 Tomcat에서 시작해 Controller로 들어가고, DB를 읽은 결과가 다시 소켓으로 나가는 길을 따라간다. 공통 경로 뒤에는 같은 흐름이 선점·결제·예약 상세에서 어떻게 달라지는지 볼 수 있다.

첫 전체 Journey 여섯 회차에서는 사용자가 어느 API까지 진행했는지를 확인했다. 뒤의 조건 비교에서 요청별 시간을 추가해, 소켓·Hikari 대기와 같은 Worker의 다음 작업이 이어지는 장면을 조사했다. 아래 구조는 두 실행에 공통인 요청 경로이고, 실제 계측 시점과 표본 비율은 문서 끝에 구분해 적었다. [최종 계측 결과](results/04_세_병목_최종_확인.md) · [프레임워크 출력 클래스](../performance-results/archives/열람본/07_Gzip_내부_동작.md#31-클래스의-역할을-읽기-위한-구분) · [`writeLock.wait()`와 Worker 인계](../performance-results/archives/열람본/08_요청_배정과_쓰기_대기.md#클래스-흐름으로-본-대기와-전달-실패) · [최초 실측 근거](../performance-results/archives/열람본/12_최초_병목_분석.md)

## 공통 경로

```mermaid
flowchart TD
    A["Mac: http.request()"] --> B["TCP 연결·요청 전달"]
    B --> C["NioEndpoint.serverSocketAccept()"]
    C --> D["NioEndpoint.Poller: register / processKey"]
    D --> E["AbstractEndpoint.processSocket()"]
    E --> F["Executor.execute() / TaskQueue.offer()"]
    F --> G["Worker: SocketProcessorBase.run()"]
    G --> H["Coyote HTTP 처리 → Catalina Valve"]
    H --> I["진단 Filter → Spring Security Filter Chain"]
    I --> J["JwtAuthenticationFilter → JwtService.parse()"]
    J --> K["DispatcherServlet / HandlerMapping"]
    K --> L["HandlerInterceptor.preHandle()"]
    L --> M["RequestMappingHandlerAdapter → Controller"]
    M --> N["API별 Service / Repository / 트랜잭션"]
    N --> O["RequestResponseBodyMethodProcessor / Jackson"]
    O --> P["Servlet 출력 → Tomcat OutputBuffer / Gzip"]
    P --> Q["NioSocketWrapper / NioChannel / SocketChannel"]
    Q --> R["송신 TCP → 수신 TCP → k6 HTTP 반환"]
    R --> S["JSON·응답 계약 검증 → 다음 API"]
```

`TaskQueue.offer()`가 성공하면 실제 queue에 추가된 것이다. offer 종료부터 Worker 실행까지는 dequeue 뒤 스케줄링도 포함한다. 새 Worker가 곧바로 맡으면 성공한 offer 기록 없이 실행이 시작될 수 있다. queue 체류를 계산할 때는 확인한 offer와 실행 경계를 사용한다.

`HandlerInterceptor.preHandle()` 뒤에 인자 해석·검증과 Controller 호출이 이어진다. Controller가 반환한 뒤에는 JSON 응답 처리까지 지나 `postHandle()`에 닿을 수 있다.

Tomcat은 응답 헤더를 확정하고 압축 여부에 따라 출력 filter를 구성한다. JSON을 쓰는 동안 하위의 Gzip·청크 처리와 Socket Write가 호출될 수 있다. 각 메서드의 경과시간에는 중첩된 호출이 포함된다.

## 각 경로와 클래스가 맡는 일

그림은 요청이 지나는 순서를 보여준다. 아래 표는 이름만 나열하지 않고, 각 구간이 실제 예매 요청에서 무엇을 하는지와 지금 측정에서 확인한 범위를 함께 적었다.

| 구간 | 주요 클래스 | 여기서 하는 일 | 이번 예매에서 읽을 점 |
|---|---|---|---|
| 연결 받기 | `NioEndpoint.serverSocketAccept()` | Tomcat이 새 TCP 연결을 받아 소켓 작업 대상으로 등록한다. | 여기서는 아직 URL이나 예매 규칙을 처리하지 않는다. |
| 소켓 감시 | `NioEndpoint.Poller`, `processSocket()` | 연결의 읽기·쓰기 준비 상태를 감시하고 처리가 필요한 소켓을 넘긴다. | Poller는 I/O 준비를 알린다. 요청 Controller를 직접 실행하는 Worker와 역할이 다르다. |
| 작업 배정 | `Executor.execute()`, `TaskQueue.offer()`, `SocketProcessorBase.run()` | 연결의 HTTP 처리를 Tomcat Executor의 Worker가 실행하도록 전달한다. | 앞 작업이 끝나지 않은 Worker는 다른 요청을 맡을 수 없어, 뒤 요청이 queue에 남을 수 있다. |
| HTTP 해석 | Coyote `Http11Processor`, Catalina Valve | Coyote가 HTTP 요청을 해석하고 Catalina Container의 공통 처리 체인에 넘긴다. | 로그·진단 Valve는 서버가 요청을 받은 구간을 남긴다. 이 시각은 클라이언트의 SYN 시각과 같지 않다. |
| 인증 | Servlet Filter Chain, `JwtAuthenticationFilter`, `JwtService.parse()` | Security filter가 JWT를 검증하고 인증 정보를 요청에 연결한다. | 인증 실패는 좌석 조회나 선점 처리에 도달하기 전 응답이 될 수 있다. |
| API 선택 | `DispatcherServlet`, HandlerMapping, `HandlerInterceptor` | URL과 HTTP method에 맞는 Controller를 찾고 interceptor를 통과시킨다. | `/api/seats/{id}`는 좌석 조회 Controller로 연결된다. |
| 좌석 조회 | `SeatController.seatMap()`, `SeatRepository.findSeatMap()` | Repository가 회차의 좌석 데이터를 DTO projection으로 읽어 Controller에 돌려준다. | 1,500석을 읽는 조회는 일반 read query다. 선점 Lock은 이후 예약 생성 단계에서 건다. DB 조회 뒤에는 JSON 응답 처리가 이어진다. |
| 응답 변환 | `RequestMappingHandlerAdapter`, `RequestResponseBodyMethodProcessor`, Jackson `ObjectWriter`·`UTF8JsonGenerator` | Controller 반환 DTO를 API 계약에 맞는 JSON 바이트로 직렬화한다. | 출력 스트림에 쓰는 과정과 직렬화가 겹치므로, 이 경과시간을 순수 JSON 생성 CPU로 보지 않는다. |
| HTTP 본문 출력 | Catalina `CoyoteOutputStream`·`OutputBuffer`, Coyote `Http11OutputBuffer` | Servlet의 출력 요청을 HTTP 응답과 활성 출력 Filter로 넘긴다. | Gzip은 본문을 압축한다. Chunked 인코딩은 HTTP 전송 프레임을 구성하며 압축과 다른 기능이다. |
| 소켓 쓰기 | `SocketOutputBuffer`, `NioSocketWrapper`, `NioChannel`, JDK `SocketChannel` | 남은 응답 바이트를 TCP 소켓에 전달한다. 쓰기 공간이 없으면 다시 쓸 수 있을 때까지 준비 상태를 기다린다. | 동기식 Servlet 경로에서는 기다리는 요청의 Worker가 점유된 채로 남을 수 있다. |
| 클라이언트 판정 | k6 HTTP 응답·계약 검사 | 전체 본문을 읽고 좌석 개수·필드·중복 ID를 검사한 뒤 다음 API로 진행한다. | 서버의 200·쓰기 반환과 k6의 본문 검증 완료는 서로 다른 완료 조건이다. |

### 좌석 조회 응답은 어디에서 기다렸나

이번에 말하는 첫 병목의 **위치**는 `/api/seats/{performanceTimeId}` 응답을 반환하는 구간이다. 3,000 VU Baseline에서 좌석 조회 3,000건 가운데 다음 `selection-summary`는 19건뿐이었지만, 그 숫자만으로는 왜 멈췄는지 알 수 없었다. DB 없는 동일 크기의 응답도 수신되지 않는 비교를 거친 뒤, 실제 좌석 조회의 한 요청을 계측했다. 그 요청은 DB 연결 획득 0.025ms, JDBC 실행 4.410ms였고, 소켓 쓰기에서 8,373.347ms 기다렸다. 같은 Worker의 다음 작업도 소켓 대기와 약 7.48초 겹쳐 queue에 머물렀다. [실험 수치와 조건](results/04_세_병목_최종_확인.md#응답-쓰기-대기--worker-점유--다음-작업-지연)

처리 방식은 **객체를 JSON으로 만들면서 Servlet 출력에 동기적으로 쓰는 것**이다. Controller는 1,500개 DTO를 반환하고 Jackson의 `UTF8JsonGenerator`가 JSON 바이트를 내부 버퍼에 만든다. 버퍼를 내보낼 때 Servlet 출력 호출로 넘기며, Tomcat은 응답의 Gzip Filter를 통과시켜 본문을 압축한 뒤 소켓으로 전달한다. Spring/Jackson의 출력 호출 시간에는 하위 소켓 쓰기 대기가 포함될 수 있다.

Tomcat의 NIO 채널은 부분 쓰기나 0바이트 쓰기를 돌려줄 수 있다. 남은 바이트가 있으면 Coyote의 `NioSocketWrapper`가 쓰기 가능 상태(`OP_WRITE`)를 등록하고 Poller의 통지를 기다린 뒤 다시 시도한다. 이 과정에서 Java `wait()`는 모니터를 반납하지만 현재 요청의 Worker를 Tomcat 작업자 풀에 돌려주지는 않는다. 따라서 큰 응답을 쓰느라 기다리는 동안 그 Worker가 다음 요청을 처리하지 못하고, 작업 큐가 늘어날 수 있다.

Gzip은 JSON 내용은 유지하면서 Seat Map 본문을 158,337바이트에서 약 8.85KB로 줄였다. 네 Gzip 회차의 10% 소켓 표본에서는 긴 쓰기 대기가 관측되지 않았고, 압축을 끄자 수 초짜리 대기가 다시 나타났다. 이 결과와 같은 Worker의 기록은 **응답 출력 대기와 Worker 점유가 함께 발생했다**는 근거다. 여기서 확정하지 못한 것은 그 소켓 쓰기를 처음 제한한 물리 구간이다. OCI 공개 경로, 호스트 네트워크, 수신 측 속도 중 어디가 먼저 제약했는지는 분리 계측하지 않았다. 그러므로 “응답을 내보내는 서버 경로에서 대기했다”는 판단은 가능하지만, “인터넷의 특정 구간이 원인이다”라고 말할 근거는 없다.

## 여섯 API의 실제 차이

예매에서 먼저 실행하는 좌석 조회는 DTO를 읽는다. 선점은 그 후에 별도 트랜잭션으로 들어가 좌석에 Lock을 건다. 조회에서 실패하고 선점에 닿지 못한 요청을 해석할 때 이 순서가 중요하다.

| API | 주요 애플리케이션 호출 | 트랜잭션·자원 경계 |
|---|---|---|
| 좌석 조회 | `SeatController.seatMap()` → `SeatRepository.findSeatMap()` | 1,500석 DTO projection 조회. 해당 쿼리에 선점용 비관적 Lock은 없다. 별도 Seat Map Service를 거치지 않는다. |
| 선택 요약 | `SeatController.selectionSummary()` → `SeatSelectionService.summarize()` → `findSeatSelection()` | 읽기 전용 트랜잭션. Spring proxy의 트랜잭션 시작이 Service 본문보다 앞설 수 있다. 과거 JFR에서는 이때 물리 연결 획득 대기를 관측했다. |
| 선점 | `ReservationController.preReserve()` → `ReservationBookingService.preReserve()` → `ReservationIdempotencyService.createClaim()` → `ReservationCreationService.create()` | Booking Service에는 트랜잭션 annotation이 없다. 멱등 claim 생성은 `REQUIRES_NEW`, 예약 생성은 기본 `@Transactional` 경계에서 실행한다. 멱등 claim과 정렬된 좌석에 Lock을 건 뒤 상태를 검증하고 예약을 저장한다. 실패 소유권은 별도로 갱신한다. |
| 결제 준비 | `PaymentController.prepare()` → `PaymentPreparationService.prepare()` | 트랜잭션 안에서 멱등 주문 조회, 예약 Lock·소유권 검증, 주문·시도 저장. 이 Journey의 공급자는 `FAKE`다. |
| 결제 검증 | `PaymentController.verify()` → `PaymentVerificationService.verify()` → `FakePaymentGatewayClient.verify()` → `PaymentCompletionService.complete()` | Service에는 조회, Fake 공급자 검증, DB 확정이 각각 들어 있다. |
| 예약 상세 | `ReservationController.detail()` → `ReservationQueryService.find()` → 예약·좌석 조회 | 읽기 전용 트랜잭션과 DTO 구성. 클라이언트는 이 응답까지 검증한 뒤 예매 완료로 센다. |

요청 흐름을 사용자 관점에서 풀면 이렇다. 좌석 조회는 회차의 좌석과 상태를 읽고, 선택 요약은 고른 좌석과 금액을 다시 확인한다. 선점은 멱등 요청을 확인하고 좌석을 잠근 뒤 예약을 저장한다. 결제 준비는 주문을 만들고, 결제 검증은 이 실험에서 가짜 공급자 응답을 확인해 예약을 확정한다. 마지막 예약 상세가 확정 상태와 좌석을 반환해야 k6가 “예매 완료”로 센다. 그래서 예약이 DB에 생긴 것과 클라이언트가 예매 완료로 확인한 것은 다른 시점일 수 있다.

`DTO projection`은 좌석 엔티티 전체 대신 응답에 필요한 필드만 조회해 객체로 만드는 방식이다. `비관적 Lock`은 좌석 선점 시 다른 트랜잭션이 같은 좌석 상태를 동시에 바꾸지 못하게 잠그는 방식이다. 이 Lock은 선점 단계에 있고, 첫 Seat Map 조회에는 없다. `REQUIRES_NEW`는 바깥 작업과 별도의 트랜잭션을 시작한다. 이 구분을 모르면 좌석 조회 실패를 선점 Lock 경쟁으로 잘못 설명하기 쉽다.

단일 시도에서 선점이 HTTP 409 `SEAT_UNAVAILABLE`을 반환하면 k6는 좌석 충돌로 Journey를 끝낸다. 재선택은 같은 응답을 중간 충돌로 기록하고 좌석을 다시 조회한다. Timeout·network error·응답 계약 위반은 시스템 실패로 분류하며, 60초 guard는 다음 재시도/API 전에 작동하는 별도 종료다. 상세 수와 비율은 [전체 예매 고부하 결과](results/03_전체_예매_고부하.md#전체-journey의-첫-고부하-측정)에 정리했다.

소스: [SeatRepository](../src/main/java/org/example/ticket/seat/repository/SeatRepository.java), [선택 요약](../src/main/java/org/example/ticket/seat/service/SeatSelectionService.java), [예약 흐름](../src/main/java/org/example/ticket/reservation/service/ReservationBookingService.java), [예약 생성](../src/main/java/org/example/ticket/reservation/service/ReservationCreationService.java), [결제 검증](../src/main/java/org/example/ticket/payment/service/PaymentVerificationService.java).

예약 관련 클래스의 SHA가 로컬 빌드와 실행 JAR에서 달랐다. 로직을 확인할 때는 실제 JAR에서 추출한 클래스의 호출과 RuntimeVisibleAnnotations를 `javap`로 읽었다. 진단 overlay는 원래 JAR의 서비스 클래스 항목 밖에 적용했다. [실행 클래스 검증과 원본 색인](../performance-results/archives/열람본/12_최초_조사_자료_안내.md)

## DB 연결을 기다리는 위치

```text
Service proxy / Hibernate 쿼리 실행
  → DataSource.getConnection()
  → HikariDataSource.getConnection()
  → HikariPool.getConnection()
  → ConcurrentBag.borrow()
      사용 가능한 PoolEntry 검색
      없으면 SynchronousQueue.poll()에서 반환 대기
  → JDBC execute*()
  → 결과 처리·트랜잭션 종료
  → Connection.close() / Hikari 연결 반환
```

연결 획득을 기다리는 Thread는 아직 그 연결로 SQL을 실행하지 못한다. 연결을 얻은 뒤 JDBC가 DB 응답을 기다리는 시간과, MySQL 내부의 행 Lock 대기는 다른 단계다. HikariCP 5.1.0의 [ConcurrentBag 구현](https://github.com/brettwooldridge/HikariCP/blob/HikariCP-5.1.0/src/main/java/com/zaxxer/hikari/util/ConcurrentBag.java)을 실제 사용 버전의 로컬 소스와 대조했다.

내부 경과시간은 `System.nanoTime()`, Thread CPU는 `ThreadMXBean.getCurrentThreadCpuTime()`의 시점 차이로 측정했다. `경과−Thread CPU`에는 park, 스케줄링, GC와 다른 대기가 함께 들어갈 수 있다.

## 실제 수집 수준

위 경로에서 어떤 대기를 직접 확인할 수 있는지는 기록 범위에 달려 있다. 첫 전체 Journey 고부하 여섯 회차는 API별 진행 수와 최종 결과를 확인하는 데 초점을 뒀다. 뒤의 [마지막 여섯 조건 비교](results/04_세_병목_최종_확인.md)에서 요청별 내부 계측을 추가했다. 아래 표의 비율은 그 마지막 비교의 기록 범위다. 즉, 20%·10% 표본 수치는 첫 Baseline 전체에 소급해서 적용하지 않는다.

| 경계 | 마지막 조건 비교 6회 | 해석 제한 |
|---|---|---|
| 클라이언트 요청 의도·HTTP 반환·분류 시작·분류 종료 | 모든 완료된 요청 기록 | 의도 시각은 SYN 송신 시각이 아님. 분류 경과는 순수 CPU가 아님. |
| Valve·Filter 진입·앱 반환·Tomcat 완료 | 모든 식별된 서버 요청 | 정상 서버 완료와 클라이언트 성공은 별도 사건. |
| Handler interceptor·연결 획득/반환·JDBC·Servlet 출력 | 요청 ID hash로 정한 약 20% | 미선정 값은 빈칸. 오류 보존 표본을 정상 분포에 섞지 않음. |
| Executor/Hikari 상태 | 목표 100ms, 실제 시각·수집 경과·유실 기록 | 일정 간격·순간 최대를 보장하지 않음. |
| DB 연결·Lock 표본 | 처음 45초 목표 250ms, 이후 1초 | 수집 사이의 짧은 Lock은 놓칠 수 있음. `DIGEST_TEXT`를 사용하고 SQL 파라미터는 저장하지 않음. |
| Prometheus | 5초 query 표본과 원본·수집 상태 | 순간 최대와 최초 발생 순서를 혼자 입증하지 않음. |
| accept·offer·Worker·Socket 내부 | `04` 조건 비교에서 queue→Worker와 소켓 대기를 추가 기록. 소켓 구간은 10% 표본 | 이벤트 오류·유실이 0인 것과 모든 요청의 내부 시간을 전수 수집한 것은 다르다. |

요청 ID는 로그·사건 연결용이며 Micrometer tag에 넣지 않았다. 서버 상태를 복원한 뒤에는 임시 진단 profile·이미지·프로세스가 남지 않았음을 검증했다.
