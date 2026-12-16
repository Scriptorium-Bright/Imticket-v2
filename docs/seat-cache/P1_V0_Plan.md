# Phase 1 · V0 Baseline 측정 계획

**상태: OCI에서 실행 중.** 좌석 지도 캐시 없이 현재 코드의 읽기와 상태 전이 비용을 측정한다. V0의 비교 가능한 결과를 확보한 뒤 V1을 시작한다. 기존 Redis 입장 제어는 V0에도 포함한다. 실제 배포 구성과 측정 결과는 [V0 Exec](P1_V0_Exec.md)에 누적한다.

## 1. 가설과 비교 조건

- 3,000석 지도 응답은 반환 행, 네트워크 전송과 JSON/gzip 비용이 크다. SQL 횟수가 줄더라도 Buffer Pool 적중률이 높으면 물리 읽기 감소 폭은 작을 수 있다.
- Hot seat의 쓰기 비용은 선점·결제·만료의 잠금 및 커밋과 연결된다. 조회 병목, 쓰기 병목, Nginx·대기열 포화를 분리해 판단한다.
- 이전 [Run13](../results/07_예매_쿼리와_좌석_잠금_점유.md)은 1,500석·3,000 VU·재선택이며 Queue status timeout으로 전체 workload 검증에 실패했다. 기존 수치는 계측 위치를 고르는 데 쓴다. [쓰기 최적화 기록](../results/09_좌석_선점_쓰기_최적화.md)도 참고하되 비교 회차에서 bulk 플래그를 고정한다.

| 단계 | 조건 후보 | 얻을 결과 |
| --- | --- | --- |
| 사전 점검 | 1회차 소규모 journey smoke, 이후 3,000석 fixture 무결성 확인 | route·permit·결제·대사·수집기 연결 여부, 스크랩 및 SQL 권한, 부하 생성기 용량 |
| A. 지도 중심 | 1/5/10개 공연에서 회차당 3,000석. 정상/버스트, 읽기 위주. 전체 요청 강도를 고정한 비교와 공연당 강도를 고정한 확장 비교를 구분 | 반환·examined rows, SQL/직렬화/전송 시간, 논리·물리 읽기, 공연별 p95/p99 |
| B. 실제 예매 | 동일 좌석 수, 회차별 큐, 조회→선택→선점→prepare→verify→leave. 기존 8 journey/s 정상 목표와 3,000명 동시 시작 피크를 초기 앵커로 삼고 총량/회차당 강도를 명시 | 전체 journey와 API별 지연, 요청 도달률·성공률, 실제 확정 수와 처리량, 병목 |
| C. 경합·반환 | 선정한 B 조건에서 hot seat 집중, 일부 사용자는 결제 포기, 만료 이후 같은 좌석을 새 키로 재선점. 만료 전·경계·후 승인 분리 | 선점 경합과 반환 작업량, 확정/만료/환불 대기 대사 |
| D. 지속 부하 | B/C에서 고른 고정 강도로 만료와 반환, flush가 함께 관측되는 기간 유지. 7분 기본 hold + 스케줄 지연 및 drain을 포함할 기간을 pilot에서 결정 | steady 상태와 종료 후 밀린 작업의 반영 완료 시간 |

먼저 1회차에서 강도와 계측을 검증하고, 수집 가능한 조건에서 5·10회차를 실행한다. 여러 회차는 서로 다른 `performance_time_id`와 좌석 목록을 사용한다. 다수 공연 조건은 각 공연에 테스트 회차 하나를 배정한다. 총 부하 고정에서는 동일 총률을 분배하고 확장 비교에서는 공연당 동일률을 사용한다. full factorial은 사전 실험에서 고른 대표 셀에 적용한다.

조건별 독립 fixture, 동일한 seed와 입력 집합·시나리오 비율, 동일 큐 정책, 요청 시간표, 서버/부하 생성기 자원, Nginx gzip/rate limit, MySQL·Redis 배치, JVM/Hikari, PG 모드와 지연, Outbox/RabbitMQ 설정, 만료 주기를 manifest에 고정한다. 새 좌석 캐시 인스턴스의 자원 및 비용은 전략별로 기록한다. 필요 시 V0에서도 동일 환경에 유휴 캐시 자원을 예약해 자원 격리 효과를 확인한다. A의 지도 중심, B의 E2E 및 장치 식별용 진단 결과는 다른 실험군으로 집계한다.

각 유효 셀을 우선 3회 이상 반복해 회차별 수치, 중앙값과 범위, 요청 표본 수를 남긴다. 판정이 편차에 따라 뒤집히면 반복을 추가한다. Cold/warm은 좌석 Redis만 비운 상태·예열 상태와 별개로 MySQL Buffer Pool/OS warm 상태를 기록한다. V0의 Redis 좌석 캐시 cold/warm은 N/A다. MySQL cold 진단은 격리 인스턴스에서 별도로 진행하고 buffer pool dump/load 및 OS cache 영향을 명시한다.

## 2. 실행 순서와 러너 재사용

1. 격리 환경을 식별하고 deploy commit과 이미지 digest, Nginx 렌더링 설정·실효 허용량, 기초 메트릭, UTC 시계, DB·Redis 설정, 디스크와 cgroup 버전 확인. 공유 운영 환경과 운영 PG 자격 증명은 실험 대상에서 제외한다.
2. [계정·fixture·부하 러너 문서](../../k6/README.md)와 [run-experiment.py](../../k6/scripts/run-experiment.py)로 한 회차를 재현한다. 아래 명령은 기존 프로필 재현 예시다. [pilot_config.py](../../k6/scripts/pilot_config.py)의 좌석 수 검증이 1,000/1,500석만 허용하므로 3,000석 비교 전에 검증 범위와 프로필/fixture를 확장하고, 회차별 실제 좌석 목록을 대사한다.

   ```bash
   python3 k6/scripts/run-experiment.py journey-smoke --profile musical-high --config k6/config/reselection.pilot.example.json --plan
   python3 k6/scripts/run-experiment.py baseline --config k6/config/vu-baseline-final/idol-high.reselection.json --repeat 3 --plan
   ```

   두 명령은 설정 출력과 검토용이다. 실제 V0 실행은 실험 프로필·permit 구성·격리 환경과 수집 설정을 확정한 뒤 해당 설정으로 `--plan` 없이 실행한다.

3. [k6 설정](../../k6/lib/config.js), [API helper](../../k6/lib/api.js), [재선택](../../k6/lib/reselection.js)은 단일 회차를 전제로 한다. 5/10개 공연에는 복수 fixture manifest와 회차별 요청 배정(데이터·permit·헤더 포함), 회차별 결과 대사와 합산, 만료/포기 경로를 테스트 하네스에 확장한다. 동일 공연에 부하 중첩을 일으키는 다중 러너의 독립 reset은 피한다. 본 작업은 Phase 1 범위다.
4. 한 요청 SQL 검증은 부하 측정과 분리한다. 지도/선택/예약 상세와 선점·확정·만료 각각에서 기존 DB 실행문과 바인딩 개수, `ROWS_SENT`/`ROWS_EXAMINED`/`ROWS_AFFECTED`를 수집한다. 대표 지도 SELECT에 `EXPLAIN` 및 격리 fixture의 읽기 전용 진단에서 `EXPLAIN ANALYZE`를 사용한다. 실행 경로를 바꾸는 SQL 로깅·추적은 본 측정에서 끄거나 모든 전략에서 동일 비용을 적용한다.
5. 워밍업은 별도 기록한다. 본 측정은 기준 snapshot → 부하 구간 → 사용자 요청 종료 → 만료/Outbox/해당 전략의 write-back drain → 최종 snapshot과 대사 → fixture 정리 순이다. 사전 정의한 timeout에 drain이 끝나지 않으면 남은 건과 나이를 기록한다. 동일 창에서 유휴·배경 flush를 기록하고 drain·고정 후행 관측 창의 I/O도 포함한다.

## 3. 지표와 현재 수집 범위

| 영역 | 이미 있는 근거 | V0에 추가하거나 확인할 것 |
| --- | --- | --- |
| HTTP·업무 | k6 API/journey 지표와 결과 JSON, 계약 검증, [SLO/SLI](../SLO.md), [seat_inventory.py](../../k6/scripts/seat_inventory.py)의 DB snapshot·확정 좌석 대사 | p50/p95/p99, RPS, 정상 계약 응답·업무 성공·매진/충돌·429·timeout·5xx 각각 집계. 실제 확정 distinct reservation과 확정 좌석 수, TPS, 입장 전후 전환률, 회차별·전체 표본, 지연된 시작·dropped iterations. 외부 PG↔원장 대사는 별도 추가 |
| App | [Actuator](../../src/main/resources/application.yml)와 [5초 Prometheus scrape](../../monitoring/prometheus/prometheus.yml), [Grafana](../../monitoring/grafana/dashboards/baseline.json), [pilot_prometheus.py](../../k6/scripts/pilot_prometheus.py). HTTP, Hikari active/idle/pending/max/acquire, Tomcat busy, JVM GC/heap, process CPU, 예약 생성 단계/트랜잭션/seat lock hold | 실제 노출·히스토그램·scrape coverage 검증, p95/p99는 bucket 또는 k6에서 산출. 5초 짧은 피크 누락 여부 확인. 프로세스 RSS·컨테이너 CPU/메모리와 좌석 지도 DB·encode·응답 bytes, 결제 verify PG/DB 구간 분리. lock-query timer는 SQL 호출 전체, seat-lock-hold는 잠금 쿼리 반환부터 TX completion까지 |
| MySQL SQL/Lock | [baseline_environment.py](../../k6/scripts/baseline_environment.py)의 일부 글로벌 변수·런타임 지문, 기존 결과의 SQL digest/lock 진단 | `events_statements_summary_by_digest` 시작·종료 snapshot, count 및 examined/sent/affected 차이. 읽기·쓰기별 SQL 건수, TX/lock wait, deadlock, lock timeout. `data_lock_waits`는 표본 순간의 차단 관계. `LOCK_TIME`은 문서상 테이블 락 시간. 정확한 행 잠금 p95는 별도 계측이 없으면 미확인 |
| MySQL 상태 | MySQL은 기본 Prometheus scrape 대상에서 제외되어 있다 | counter = `Com_select`, `Com_update`, `Innodb_rows_read`, `Innodb_rows_updated`, `Innodb_buffer_pool_read_requests`, `Innodb_buffer_pool_reads`, `Innodb_os_log_written`, `Innodb_data_written`, `Innodb_row_lock_waits`, `Innodb_row_lock_time`. gauge = `Innodb_buffer_pool_pages_dirty`, `Innodb_row_lock_current_waits`. SQL 수집기 자체 SELECT와 공용 DB의 타 트래픽 영향을 기록 |
| Storage | 저장소 Prometheus 설정에 MySQL·Redis·호스트 exporter 없음 | Linux `iostat -dx -y 1`의 장치 Read/Write IOPS, bytes/s, r_await/w_await, aqu-sz, %util. DB/Redis 별도 볼륨 경로와 장치 확인. 공용 장치면 장치 지연은 합계, cgroup v2 `io.stat` bytes/ops·DB/Redis 내부 지표는 귀속 보조. 귀속이 불가능한 단위는 미확인 |
| Redis·Queue | 기존 [입장 sampler](../../k6/scripts/oci_admission_sampler.py), queue 측정 및 Redis AOF 설정 | V0는 대기열 Redis `INFO stats/memory/persistence` 수집. V1 이후 별도 seat Redis에 같은 수집 적용. counter `keyspace_hits/misses`, `evicted_keys`, `aof_delayed_fsync`; gauge `used_memory`, `instantaneous_ops_per_sec`, `aof_current_size`. 앱 cache hit/miss/fallback/error/expiry와 재적재 수를 별도 집계. 기간 hit ratio는 hits/(hits+misses), 분모 0은 N/A |
| Write-back | V0는 N/A | dirty 좌석 수, pending 작업 수·최고 age, source acceptance→MySQL commit lag, batch 시간, 실패·재시도, coalescing 후보/적용 수, 최종 drain 시간. 이벤트 수와 서로 다른 좌석 수를 구분 |

카운터는 구간 델타와 단위 시간 증가량, gauge는 시계열·최대값·종료값으로 기록한다. 재시작·counter reset·digest 상실·scrape gap은 원자료에 표시한다. RPS는 요청/s, 완료 TPS는 확정 booking/s이며, DB commit/s를 별도로 보는 경우 단위를 명시한다. disk bytes·SQL 수는 초당과 1,000건 지도 조회 또는 완료 예매당 모두 비교하되 분모 차이를 공개한다. 장치 I/O와 MySQL 논리 I/O의 정의는 [공식 레퍼런스](references.md)를 따른다.

## 4. 증거와 V0 완료 조건

- 원시 데이터는 기존 `k6/results/<run_id>/`와 연결하고 좌석 프로젝트 집계는 `docs/seat-cache/results/<run_id>/`에서 추적한다. manifest, UTC 구간, 이미지·코드/설정 지문, k6 summary 및 원자료, Prometheus query, SQL digest·status snapshot, Redis INFO, iostat/cgroup, 데이터 대사 결과와 실패 이유를 기록한다. 원시 자료의 저장 정책상 Git에 넣지 못하는 경우 경로와 해시를 남긴다.
- SLO 초안의 정상/피크 지도·선점 p95/p99 100/300ms 및 500/1,000ms, 결제 확인 200/500ms 및 1,000/2,000ms, 계약 정상 처리율 99.9%를 [기존 부하 조건](../SLO.md)의 기준으로 사용한다. 3,000석·다회차의 적용 셀과 분모는 시작 전에 문서화한다. SLO 미달은 유효하게 측정된 결과일 수 있다. 샘플 누락·부하 생성기 dropped iteration·입력 불일치는 비교 유효성 실패다.
- 기준선 완료는 대표 비교 셀의 반복 측정, 설정·원자료 확보, 필수 정합성 대사 완료, 수집 한계 명시, 그리고 실험 조건 잠금으로 판정한다. 운영 SLO의 수립과 장애 복구 성공 판정은 각각 별도로 다룬다.
