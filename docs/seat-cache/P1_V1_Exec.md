# Phase 1 Exec · V1 Cache-Aside

## 01. 선택과 사전 조건

- OCI의 V0 단일 회차 80 VU 반복에서 비교 가능한 결과를 먼저 확인했다. 다회차 V0 측정은 기준 이미지를 그대로 유지한 OCI 스택에서 별도로 진행한다.
- V1은 좌석 지도만 별도 Redis에서 읽는다. 선점·만료·결제·알림의 판단은 기존 관계형 DB 흐름을 사용한다. Spring 코드 검토 기준에서 커밋 경계, DB fallback, stale-fill 경쟁과 응답 계약을 검토한다.
- 좌석 지도는 정렬된 DTO 리스트를 캐시하고, 커밋 뒤 generation 교체와 값 제거를 한 Lua 호출로 수행한다. 이전 generation을 가진 로더의 캐시 적재는 거부한다. 유효 기간은 조회 완료 시점부터 늘려 잡지 않고 DB 읽기 시작 시점을 기준으로 제한한다. [Spring Boot Redis 설정](https://docs.spring.io/spring-boot/3.4/reference/data/nosql.html) · [Spring Data Redis 스크립팅](https://docs.spring.io/spring-data/redis/reference/redis/scripting.html)
- 동일 프로세스의 동시 miss는 제한된 수의 잠금으로 합친다. 다른 앱 인스턴스 간 miss는 별도 검증 항목이다. Redis 장애와 커밋 직후 앱 종료 시 캐시 유효 기간을 측정한다.

## 02. 코드와 실험용 Redis 구성

- `SeatController`의 지도 조회를 `SeatMapCache`로 연결했다. 목록과 ID 정렬은 기존 DTO/JPQL을 사용한다. 빈 회차 응답은 캐시하지 않는다. 회차 생성은 새 ID를 발급하므로 생성 전에 사용될 빈 캐시 키를 만들지 않는다.
- `ReservationCreationService`, `PaymentCompletionService`, `ReservationExpiryTransition`에서 좌석 변경의 COMMIT 후 회차별 무효화를 등록한다. 만료 배치에서 같은 회차는 트랜잭션당 한 번 처리한다. 실패한 Redis 호출 결과는 별도 카운터에 기록한다. Redis에 접속할 수 없으면 지도 조회는 DB로 우회한다.
- [좌석 Redis Compose](lab/compose.cache.yml)는 전용 좌석 Redis를 사용한다. 최초 읽기 캐시는 재생성을 전제로 AOF·RDB를 끄고 메모리 128 MiB의 eviction을 설정했다. 기존 대기열 Redis와 분리한다.

## 03. OCI 빌드와 stale-fill 재현

- OCI에서 V1 `bootJar`와 전용 Redis를 사용하는 `SeatMapCacheRedisTest`를 통과했다. 이전 스냅샷을 읽은 스레드를 멈추고 커밋 콜백이 무효화한 뒤 재개시켰다. 첫 호출은 당시 읽은 데이터를 응답하고, 이전 generation의 적재는 거부됐으며 다음 호출은 최신 RESERVED를 읽었다.
- OCI V1 이미지 빌드와 해당 이미지의 앱·Nginx 기동을 확인했다. 첫 smoke 호출은 공통 비교 설정에 smoke 정의가 없어서 실제 요청 전에 중단됐다. 실행 설정에 1 VU smoke 정의를 추가했다.

## 04. OCI 비교 결과

수정한 smoke와 1·5·10개 공연별 3회가 통과했다. V0와 같은 총 80 VU, 회차당 3,000석에서 각 실행의 DB 확정은 80건, 중복 판매는 0건이었다. [실행 요약](results/v1-comparison.json)

| 동시 공연 | V0 지도 p95 중앙값 | V1 지도 p95 중앙값 | V1 p95 최소–최대 |
| --- | ---: | ---: | ---: |
| 1 | 107.91ms | 383.17ms | 230.07–417.63ms |
| 5 | 109.47ms | 105.27ms | 105.09–144.88ms |
| 10 | 101.43ms | 112.26ms | 106.05–141.85ms |

- smoke와 fixture 검증을 포함한 V1 앱 수명의 지도 카운터는 hit 175, miss 645, 적재 566, generation 불일치 적재 거부 79, 무효화 1,442였다. 관측 hit 비율은 21.34%다. 본 부하 구간의 단독 hit 비율과 구분한다.
- 1개 공연에서 지도 p95가 상승했다. 5개 공연의 p95 중앙값 차이는 실행 간 편차보다 작았다. 조회 SQL·I/O의 세부 효과는 부하 창 안의 DB와 디스크 시계열을 대조해 해석한다. 이 결과만으로 V1 채택 근거를 얻지 못했다.
- OCI의 `k6/results/<run_id>/`에 원자료를 보관했다. Redis INFO와 iostat은 대응하는 `seat-cache-observations/`의 `runner.log` 및 `seat-cache-mode.txt`로 연결한다.
- [결과 JSON](results/v1-comparison.json)의 부하 내부 DB 표본을 비교하면 1개 공연에서 `Com_select` 델타의 중앙값은 1,655 → 1,514였으며, 이 구간의 `Innodb_buffer_pool_reads`는 V0/V1 모두 증가하지 않았다. 표본 간격은 회차별로 다르다. 이 차이를 전체 요청의 정확한 SQL 감소량이나 장치 읽기 개선으로 해석하지 않는다.
