# 공식 레퍼런스

저장소 소스는 현재 구현의 근거로, 아래 문서는 엔진 동작·계측 정의·외부 계약의 근거로 쓴다. 실제 환경에 맞춰 MySQL 8.4, Spring Boot 3.4 / Framework 6.2, Redis 7.4의 적용 가능 항목을 확인한다.

| 자료 | 적용 지점 |
| --- | --- |
| [MySQL 8.4 InnoDB 시스템 변수](https://dev.mysql.com/doc/refman/8.4/en/innodb-parameters.html), [격리 수준](https://dev.mysql.com/doc/refman/8.4/en/innodb-transaction-isolation-levels.html) | Buffer Pool, redo 용량과 flush, lock timeout, global/session 격리 확인 |
| [MySQL 8.4 상태 변수](https://dev.mysql.com/doc/refman/8.4/en/server-status-variables.html) | 논리 read requests, Buffer Pool miss와 bytes, row lock 누적값 정의 |
| [Statement event 컬럼](https://dev.mysql.com/doc/refman/8.4/en/performance-schema-events-statements-current-table.html), [Statement digest 요약](https://dev.mysql.com/doc/refman/8.4/en/performance-schema-statement-summary-tables.html), [data_lock_waits](https://dev.mysql.com/doc/refman/8.4/en/performance-schema-data-lock-waits-table.html) | SQL delta, examined/sent, 테이블 lock 시간, 관측 순간의 차단 관계 |
| [Spring Framework 6.2 TransactionSynchronization](https://docs.spring.io/spring-framework/docs/6.2.x/javadoc-api/org/springframework/transaction/support/TransactionSynchronization.html), [Spring Boot 3.4 Metrics](https://docs.spring.io/spring-boot/3.4/reference/actuator/metrics.html) | COMMIT 이후 콜백, Hikari·Tomcat·JVM 및 HTTP 계측 |
| [Redis Persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/), [Redis INFO](https://redis.io/docs/latest/commands/info/), [Eviction](https://redis.io/docs/latest/develop/reference/eviction/) | RDB/AOF, fsync 비용·유실 경계, 메트릭 정의, eviction 조건 |
| [Redis Lua](https://redis.io/docs/latest/develop/programmability/eval-intro/), [Redis Streams](https://redis.io/docs/latest/develop/data-types/streams/) | 상태와 로그 등록, ACK 전 crash와 재처리. Streams는 Redis 7.4에서 지원하는 명령 범위로 설계 |
| [Nginx limit_req](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html), [Grafana k6 dropped iterations](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/dropped-iterations/) | 공유 rate limit 및 지연, 계획한 부하가 실제 시작됐는지 판정 |
| [PortOne V2 결제 API](https://developers.portone.io/api/rest-v2/payment?v=v2) | 승인/취소 상태 재조회, merchant ID와 공급자 거래 ID에 근거한 대사 |
| [sysstat iostat](https://man7.org/linux/man-pages/man1/iostat.1.html), [Linux cgroup v2](https://docs.kernel.org/admin-guide/cgroup-v2.html) | IOPS·요청 지연·큐 길이·장치 활용도와 컨테이너 I/O 귀속 |
