# Phase 1 Exec · V0 No Cache

기준 코드 `38d8867`. Phase 0 이후 사용자가 V0~V4 순차 진행과 각 변형 문서화를 요청했다. 이 파일은 V0에서 실제 실행한 작업과 비교 기준의 판정을 누적한다.

## 01. 격리 환경 사전 점검

- 로컬 개발 호스트는 Darwin arm64이며 Docker Compose, k6와 Java 21을 확인했다. 첫 Docker API 확인은 소켓이 없어서 실패했다. `docker desktop start --detach`로 Docker Desktop 시작을 요청했다. 기본 샌드박스에서는 켜진 Docker 소켓에 권한이 없어 실험 명령은 별도 실행 권한이 필요하다.
- OCI의 SSH 상태 조회에서 기존 예매 및 알림 컨테이너가 실행 중인 것을 확인했다. 조회만 수행했다. 우선 로컬에서 별도 프로젝트, 포트·볼륨과 기준 커밋 애플리케이션을 사용한다. Desktop에서 얻은 호스트 I/O는 Linux OCI 성능 수치와 섞지 않는다.
- [격리 Compose override](lab/compose.override.yml)를 추가했다. 공용 호스트 포트를 제거하고 Nginx와 Prometheus만 별도 루프백 포트에 연결한다. 대기열 검증은 고정 활성화한다.

## 02. OCI로 실험 환경 확정

- 사용자가 OCI가 비어 있고 모든 실험을 OCI에서 진행해도 된다고 명시했다. 로컬 Compose 실행은 이미지 pull 도중 중단했다.
- OCI에서 CPU 4개, 약 18 GiB 가용 메모리, 약 119 GiB 남은 디스크, `iostat`, 기존 Docker 이미지 및 `grafana/k6:1.6.1`을 확인했다. k6와 앱은 OCI에서 함께 실행한다. CPU 및 I/O 비교 해석에 부하 생성기의 자원 사용도 포함한다.
- 기존 스택과 별도인 `imticket-seat-cache` 프로젝트 및 `/home/ubuntu/imticket-seat-cache-lab`에 기준 커밋을 준비한다. 호스트 공개 포트를 추가하지 않는다.

## 03. 3,000석 사전 실행 구성

- k6 설정 검증에서 3,000석을 허용하고 [파일럿 설정](lab/v0-pilot.json) 및 [프로필](lab/profiles.json)을 추가했다. 300 VU 버스트는 단일 회차에서 시작하는 계측 검증용 후보이며, 다회차·지속 부하를 대표하는 측정은 별도다.

## 04. 첫 배포와 포트 충돌

- OCI에서 기준 소스의 Gradle `bootJar` 빌드가 통과했다. 별도 볼륨과 app/MySQL/Queue/RabbitMQ를 시작했지만 Nginx의 루프백 18080 포트가 이미 사용 중이어서 첫 배포가 실패했다. health 확인은 502였고, smoke는 시작하지 않았다.
- 실험 기본 포트를 Nginx 28080, Prometheus 29090으로 변경했다. [V0 러너](lab/run-v0.sh)는 실제 바인딩이 지정 프로젝트 소속인지 먼저 확인하고 MySQL 상태, Queue Redis INFO와 `iostat` 원자료를 매 실행별 경로에 남긴다.
- 새 포트의 스택 기동과 health 확인은 성공했다. 첫 러너 실행은 초기 MySQL 설정 조회 문장에 잘못 포함된 `+`로 실패했으며 부하 요청은 시작하지 않았다. SQL을 변수와 고정 문장으로 나누어 수정했다.

## 05. 3,000석 smoke 통과 및 300 VU 파일럿 실패

- OCI의 실측 smoke에서 좌석 3,000석을 확인하고 대기열 입장, 선점, 결제 검증, 확정, permit 반환까지 완료했다. API 계약 검증 10개 통과, 시스템 실패 0건. 원자료 `k6/results/20261215T163317.977448KST_seat-cache-burst_target-vu-300_reselection_run-01/`. smoke 실행은 1 VU다.
- 최초 300 VU 파일럿은 300개 iteration 완료, API 시스템 실패 24건, DB 확정 277건과 판매 좌석 447개, 좌석 중복 판매 0건을 관측했다. 원자료 `k6/results/20261215T163338.003744KST_seat-cache-burst_target-vu-300_reselection_run-01/`와 `seat-cache-observations/20261215T073320808880578Z-baseline/`. Hikari 커넥션 획득 3초 timeout과 Nginx 503을 확인했다. 종료 즉시 DB에서 LOCKED 19석이 관측됐고 만료 후 대사는 이 회차에서 수행하지 않았다. 277건 중 k6에서 결제 승인 이후 상세 조회까지 성공한 것은 276건이다.
- OCI Python 3.10에서 기존 VU 분석기가 k6의 나노초 RFC 3339를 직접 파싱하면서 원시 이벤트를 버렸고, Prometheus 조회 구간이 생성되지 않았다. 원본의 공용 timestamp parser로 통일했다. 실패 회차는 계측 미충족과 503이 함께 발생한 진단 기록으로 보존한다.
- [부하 조건을 줄인 공통 설정](lab/v0-comparison.json)은 동일 3,000석에 80 VU, 입장 시작 지터 10초를 사용한다. 300 VU burst 진단과 직접 비교하지 않는다. 다회차 실행은 80 VU 총량을 1·5·10회차에 균등 분배하고 k6 태그, 회차별 fixture와 DB 대사를 별도로 남긴다.

## 06. 1·5·10개 공연 V0 결과

OCI 전용 프로젝트에서 `bash docs/seat-cache/lab/run-v0.sh baseline 3 <1|5|10>`을 실행했다. 3,000석/회차 × 1·5·10, 총 80 VU, 고정 seed, 동일 OCI에서 k6 실행, 대기열 활성 조건이다.

| 동시 공연 | 반복 | 공연당 시작 | 지도 p50 중앙값 | 지도 p95 중앙값 (최소–최대) | 지도 p99 중앙값 | 회차당 확정 | 좌석 중복 판매 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 3 | 80 | 28.11ms | 107.91ms (98.10–168.24ms) | 169.78ms | 80 | 0 |
| 5 | 3 | 16 | 38.40ms | 109.47ms (98.86–117.96ms) | 182.10ms | 80 | 0 |
| 10 | 3 | 8 | 29.94ms | 101.43ms (85.51–107.29ms) | 122.99ms | 80 | 0 |

- 9회 모두 워크로드 검증과 Prometheus 수집 통과. 합계 DB 확정 예매 720건, 중복 판매 0건, 회차별 실행 건수도 기대치와 일치했다. p95/p99는 각 실행에서 얻은 백분위의 중앙값이다. 전체 요청표본을 합쳐 재산출한 수치와 구분한다.
- [비교 요약 JSON](results/v0-comparison.json)에 run ID, DB 대사, 요청수·지연, 회차별 분배를 보관했다. 원시 결과는 OCI 실험 경로의 `k6/results/<run_id>/`, 외부 계측은 `seat-cache-observations/` 아래에 있다.
- **이 비교 셀의 기준선 확보.** 300 VU 실패 회차, 지속 부하/만료·반환, DB cold cache, 실제 PG 결과 대사와 장치별 쓰기 귀속은 별도다. 총 부하를 80 VU로 고정한 결과여서 공연당 같은 강도로 부하를 늘렸을 때의 확장성을 보여주지는 않는다.
- 변경한 러너의 구문, `--performances 10 --plan`, pilot 및 VU 관측 단위 테스트 총 14건을 검증했다. OCI에서는 3,000석 fixture와 실제 다회차 배정·데이터 대사를 확인했다.

## 07. SQL·I/O 수집 범위

- OCI 실험 DB의 전역 설정에서 Buffer Pool 128 MiB, Redo 용량 100 MiB, `innodb_flush_log_at_trx_commit=1`, `sync_binlog=1`, `log_bin=ON`, `O_DIRECT`를 확인했다. MySQL 세션의 lock wait는 전역 기본값과 Hikari 연결 초기화 값을 구분한다.
- [결과 JSON](results/v0-comparison.json)에 부하 창에 완전히 들어온 MySQL 카운터 델타와 OCI `sda` 장치 1초 표본을 연결했다. V0 9회에서 이 구간의 `Innodb_buffer_pool_reads` 증가는 모두 0이었다. 이 부하에서 SQL 읽기 감소가 곧 물리 DB 읽기 감소를 의미하지 않는다.
- `sda`는 DB와 Redis 및 호스트가 공유한다. IOPS·처리량·대기시간은 장치 합계다. 카운터 샘플 구간의 앞뒤 일부 요청은 관측에 포함되지 않으므로 `sample_span_s`를 함께 기록한다.
