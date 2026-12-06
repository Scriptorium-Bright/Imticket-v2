# P3 Outbox 채택과 검증 결과

## 결정

확정 알림의 유실을 복구하기 위해 Transactional Outbox를 채택했다. 기존 구조의 F04에서는 결제가 커밋된 뒤 발행 전에 프로세스가 종료되면 재기동과 결제 재확인으로도 발행할 이벤트를 복구하지 못했다. 발행 실패 로깅은 발행 코드에 진입한 뒤에만 동작하므로 이 문제를 해결할 수 없다. [기존 F04](../f04-result.json)

예약을 확정하는 트랜잭션에서 Outbox에 예약·결제·이벤트 ID와 이벤트 스키마 버전, 발생 시각을 함께 저장한다. PK는 이벤트 ID이고 예약·이벤트 유형은 유일하다. 상태는 PENDING, PROCESSING, PUBLISHED다. MySQL 8.4에서 대기 예약 시각과 Lease 만료 시각에 각각 복합 인덱스를 사용했다. 이 프로젝트의 기존 Hibernate 스키마 업데이트에서 테이블을 생성한다. [DDL과 실행 계획](mysql-plan.txt)

Relay는 대기 또는 만료 행을 READ COMMITTED 트랜잭션에서 제한된 크기로 잠가 선점한다. 이 트랜잭션을 끝낸 뒤 RabbitMQ에 발행한다. ACK이 오고 Return이 없을 때 완료로 갱신한다. 브로커 라우팅 실패는 ACK가 오더라도 Return으로 구분한다. Timeout은 결과 미확인으로 기록한다. [MySQL Locking Reads](https://dev.mysql.com/doc/refman/8.4/en/innodb-locking-reads.html) · [Spring AMQP CorrelationData](https://docs.spring.io/spring-amqp/docs/3.2.0-M2/api/org/springframework/amqp/rabbit/connection/CorrelationData.html)

실패나 결과 미확인은 같은 이벤트 ID로 1·2·4·8·16초부터 최대 30초 간격까지 재시도한다. 완료 갱신에 실패하거나 프로세스가 종료되면 Lease 만료 후 다시 선점한다. 상태 갱신은 선점 토큰을 검사한다. 재발행은 가능하며, 이미 수락을 저장한 이메일은 기존 Consumer가 이벤트 ID로 중복을 건너뛴다. 외부 수락 직후 Consumer가 종료되거나 응답을 유실한 경우의 복구는 P4 범위다.

완료 행은 감사와 장애 대사를 위해 보관한다. 완료 기록이 누적되는 운영 비용과 보관 기간은 아직 실측하지 않았다. 삭제 정책을 적용할 때는 PUBLISHED 행의 완료 시각을 기준으로 제한하고, 대기·처리 중인 행을 유지한다.

## 실제 검증

로컬 앱과 MySQL 8.4.8, 기존 OCI P0 격리 RabbitMQ를 사용했다. 애플리케이션과 테스트 소스는 로컬에서 실행했다. 앱과 브로커 사이의 로컬 프록시로 연결 단절 및 Confirm 유실을 만들었다. 장애 시험은 1초 Confirm 대기와 10초 Lease를 사용했고, 운영 기본 설정은 2초와 60초다.

| 사례 | 관측 |
|---|---|
| F01 연결 단절 | 확정 DB 상태를 유지하고 SEND_ERROR로 남겼다. 연결을 복구한 뒤 같은 ID로 2차 시도에서 완료했다. |
| F02 라우팅 실패 | 잘못된 라우팅에서 RETURNED로 남겼다. 경로를 바로잡은 뒤 같은 ID로 2차 시도에서 완료했다. |
| F03 브로커 Confirm 유실 | 원본 1건을 게이트웨이가 이미 수락한 상태에서 브로커 ACK 프레임 1개를 차단했다. Relay에 TIMEOUT을 기록하고 같은 ID로 재발행했다. Consumer에서 중복 처리됐으며 게이트웨이 수락은 1건이었다. |
| F04 강제 종료 | 이전과 같은 커밋 이후 발행 전 구간에서 종료했다. 이번 구현은 PROCESSING 행을 DB에 보존했고, 재기동 후 Lease를 회수해 같은 이벤트를 1건 수락했다. 강제 종료부터 수락까지 약 10.03초였다. 결제 재확인 3회에서 Outbox 행이 늘지 않았다. |
| F05 DB 쓰기 실패 | Outbox INSERT를 차단했을 때 예매는 미확정, 결제는 READY, 좌석은 LOCKED로 롤백됐고 행은 0건이었다. HTTP는 기존 오류 처리 경로에서 403으로 관측됐다. 별도로 ACK 뒤 PUBLISHED 갱신을 차단했을 때 Lease가 만료된 뒤 2차 시도에서 완료했고, 수락은 1건이었다. |

기존 예매 단독과 같은 k6 single-attempt의 8회/s, 40초로 한 회차를 실행했다. 선점 p95/p99 8.69/13.22ms, 결제 확인 8.63/13.04ms였다. 예매 API 계약 정상 1,671/1,671건, dropped와 시스템 오류 0건이었다. 320회 시도 중 237건 완료, 확정 좌석 329석을 대사했다. 확정 이메일 237/237건이 10초 내 수락됐고 p95/p99는 312/359ms였다. [SLO 판정](slo-result.json)

예매 API와 확정 알림의 정상 부하 SLO는 이 환경에서 충족했다. OCI 기존 수치와의 직접 전후 비교는 환경이 달라 수행하지 않았다. P3에서 추가 성능 조정은 종료했다. [원시 압축본](p3-local-evidence.tar.gz) · [SHA-256](p3-local-evidence.sha256)

## F05 HTTP 응답 후속 검증

최초 장애와 같은 MySQL INSERT 트리거를 사용해 HTTP 500과 `PENDING_PAYMENT / READY / LOCKED` 상태 유지를 재검증했다. 인증 필터를 거치지 않는 내부 `ERROR` 디스패치의 `/error` 매핑을 허용했다. 직접 호출한 미인증 `GET /error`는 HTTP 403을 반환했다. [F05 재검증 JSON](f05-http-recheck.json) · [직접 호출 결과](../../p4/direct-error.json)
