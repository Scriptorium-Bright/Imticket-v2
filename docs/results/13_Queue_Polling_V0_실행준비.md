# Queue Polling vs SSE · V0 실행 준비 기록

작성일: 2026-12-16

상태: 2,000 VU Run01도 실행기 OOM으로 중단 — 다음 자원/부하 조정 검토 대기

## 결정한 V0 조건

V0는 요청서에 따라 `async_server.py` 기반 Async Queue와 전체 예매 여정을 사용한다. 첫 비교값은 Run37에서 사용한 설정으로 고정했다.

| 항목 | V0 설정 |
|---|---:|
| 판매 좌석 / 사용자 | 1,500석 / 2,000 VU |
| Async Queue 인스턴스 | 2개, Uvicorn worker 1개씩 |
| 최대 Active / 초당 admission | X=200 / Y=300 |
| Lease | 120초 |
| Poll 간격 / jitter | 2초 / 0~0.5초 |
| Join 시작 분산 | 30초 |
| Nginx Join / Seat Map 제한 | 1,000 / 300 요청/초 |
| 앱 좌석 캐시 | OFF |
| 예매 여정 | 재선택(reselection), 매 실행 1회/VU |
| 반복 | 독립 실행 3회, 매번 새 공연·회차·좌석 Fixture |

Y=300은 과거 Run37의 설정을 재현하기 위한 값이다. 당시 관측한 초당 입장 표본 최대는 215여서 Y=300의 필요성은 입증되지 않았다.

처음 시도한 3,000 VU 설정과 실패 자료는 보존한다. 현재 실행 설정은 `experiments/queue-polling-vs-sse/v0/baseline-async-2000.json`, 실행 스크립트는 `experiments/queue-polling-vs-sse/v0/run-v0-2000.sh`다. Compose 설정은 `experiments/queue-polling-vs-sse/v0/compose.override.yml`에 있다. 좌석 수 1,500, X=200/Y=300과 나머지 부하 조건은 유지한다. OCI VM은 증설하지 않고 experiment-runner 컨테이너의 메모리 상한을 6 GiB, CPU 상한을 1.5개로 지정했다.

## OCI 환경 준비

- OCI 호스트: 4 vCPU, 23 GiB 메모리, Docker 29.10.1, Compose 5.8.1, linux/arm64
- 기존 OCI에는 실행 중인 컨테이너와 이미지가 없었다. 기존 38개 미사용 Volume과 Docker build cache는 삭제하지 않았다.
- 현재 작업 트리는 기존 업무 변경이 포함된 dirty 상태다. 필요한 소스만 임시 스냅샷으로 복사해 `/home/ubuntu/qps-v0-d34c0af`에서 실행했다. 스냅샷 Git ID는 `d34c0af01d97c97aef525c870e6150da3b799275`, 기준 저장소 HEAD는 `38d88673ddab9c568f47b8535097776f08b0b7f7`이다.
- 별도 Compose project `qps-v0`와 새 Project 전용 MySQL·Redis·RabbitMQ·Prometheus Volume을 만들었다. 기존 OCI Volume에는 접근하거나 데이터를 지우지 않았다.
- k6 실행기는 OCI 안에서 `grafana/k6:1.6.1` ARM64 이미지를 사용하도록 고정했다. 확인한 image digest는 `sha256:a5ad6bc089a08d77c3ec49f3db8c6fa7a148e4073efcac44c675dbaf3568d8e1`이다.
- Nginx 38080과 Prometheus 39090 포트는 호스트 loopback에만 바인딩했다. MySQL 포트는 공개하지 않았다.

## 기동 및 사전 확인

Compose 이미지 빌드가 성공했다. Java 앱은 `gradle clean bootJar`를 완료했다. MySQL, Redis, 두 Async Queue, RabbitMQ는 Healthy였고, 앱 readiness는 `UP`, Prometheus는 Ready였다. Nginx `nginx -t`도 통과했으며 Queue 보호 API에 `auth_request /_queue/validate;`가 두 경로에 적용된 것을 확인했다.

최초 스택 기동 시에는 부하 요청, 계정 등록, 공연 Fixture 생성을 시작하지 않았다. 이후 3,000 VU Run01 사전 준비에서 합성 계정 3,000개를 만들었으며, 해당 실행의 Fixture는 정리됐다.

## 실행기 시작 오류와 해결

실험 스택 기동 중 `queue-polling-sse-runner` 컨테이너만 종료됐다.

```text
exit=2
python3: can't open file '/workspace/sleep': [Errno 2] No such file or directory
```

`experiments/queue-polling-vs-sse/v0/Dockerfile.runner`의 기본 명령은 `ENTRYPOINT ["python3"]`이다. `compose.override.yml`은 실행기 컨테이너 유지 명령으로 `command: ["sleep", "infinity"]`를 전달했다. 따라서 실제로 `python3 sleep infinity`가 실행됐다. 이 오류는 실험 대상 앱이나 Queue 문제가 아니라 실행기 시작 설정의 불일치다.

사용자가 수정 방안을 승인했다. Compose 실행 명령만 Python 대기 명령으로 바꿔 실행기 컨테이너만 재생성했다. 새 명령은 `python3 -c "import time; time.sleep(2147483647)"`로 해석되며, 실행기 이미지 재빌드 없이 `running` 상태를 확인했다. 앱, Queue, Redis, DB 및 기존 Volume은 재생성하지 않았다.

## Snapshot 필수 파일 누락 — 해결

2026-12-16에 V0 Run01 명령을 시작했으나 부하 단계 전에 종료됐다.

```text
Cannot run experiment: [Errno 2] No such file or directory: '/workspace/k6/docs/metric-inventory.json'
exit code: 2
```

원인은 OCI에 올린 격리 소스 Snapshot에서 추적 중인 `k6/docs/metric-inventory.json` 파일이 누락된 것이었다. 로컬 저장소에는 파일이 있으며 `git ls-files`로 추적 상태를 확인했다. Snapshot 아카이브에는 `k6/scripts/pilot_runner.py`와 `k6/scripts/pilot_prometheus.py`는 포함됐으나 `k6/docs/`는 포함되지 않았다.

실패 경로는 다음과 같다.

1. `k6/scripts/pilot_runner.py:75`가 실행 미리보기를 만들기 위해 `plan()`을 호출한다.
2. `plan()`은 `k6/scripts/pilot_runner.py:41`에서 `query_plan()`을 호출한다.
3. `k6/scripts/pilot_prometheus.py:13,54-56`이 해당 JSON을 읽어 검증된 Prometheus 메트릭 이름 목록을 구성한다.
4. 파일 읽기에서 실패해 `execute_one()` 및 계정 준비·공연 Fixture 생성·k6 실행 단계에 도달하지 못한다.

누락 파일만 OCI Snapshot에 추가했다. 로컬과 OCI SHA-256은 모두 `1c65b40705ebb3dcf101037e0947fc422680d4ae03486c4b90ac507d4a4f0e84`로 일치했다. OCI에서 `run-experiment.py ... --plan`을 실행해 3,000 VU / 1,500석 / Reselection 설정과 Prometheus query plan까지 통과했다. 이 검증은 네트워크 요청, 계정 생성, Fixture 생성을 하지 않았다.

## Run01 실행 실패 — 실행기 메모리 제한

계정 3,000개와 1,500석 Fixture 생성까지 성공했다. k6 사전 검사는 통과했으나 k6 VU 초기화 도중 프로세스가 약 9초 만에 종료됐다.

```text
Cannot run experiment: [Errno 2] No such file or directory: '/workspace/k6/results/20261216T170743.716933KST_musical-high_target-vu-3000_reselection_run-01/k6-summary.json'
run metadata k6_exit_code: -9
```

실제 원인은 요약 파일 후처리 오류가 아니라 실행기 cgroup의 OOM 종료로 확인됐다. Docker에서 실행기 `State.OOMKilled=true`, 설정 메모리 한도 2 GiB, CPU 한도 1.5개로 관측됐다. k6 부하 생성기 관측 파일은 k6 RSS가 5초 시점에 1,223,233,536 byte, CPU 145%였음을 기록한다. 마지막 k6 point에서 `vus_max=2842`였고 테스트 중인 `vus=0`이었다. k6 로그는 비어 있고 HTTP 및 업무 요청은 시작되지 않았다.

`k6-points.json`은 VU 초기화 시계열 18줄뿐이다. `http_reqs`, `journey_started`, `journey_finished`, `queue_polls`, `seat_choices` 합계는 모두 0이며, 관측된 대상 TCP 연결 수도 0이다. 따라서 이 실행은 성능 반복으로 집계하지 않는다.

컨테이너 종료 후 OCI 호스트는 총 메모리 23 GiB 중 20 GiB available, swap 0으로 관측됐다. 이는 실패 시점의 peak 여유가 아니라 k6 종료 후 확인한 시점의 호스트 메모리 상태다. 앱의 성능 결과로 해석하지 않는다.

### 데이터 정합성 및 정리

- MySQL 일관 읽기 대사: 좌석 1,500개 모두 AVAILABLE, LOCKED 0, RESERVED 0, 확정 예매 0건, 중복 판매 0건. DB 대사는 `verified`였다.
- Fixture 삭제가 완료됐다. 새 공연·회차·좌석 Fixture는 남아 있지 않다.
- 3,000개 합성 계정 저장소는 다음 반복에 재사용하도록 OCI 실험 디렉터리에 유지한다. 계정 저장소 자체는 로컬 원자료로 복사하지 않았다.
- 보조 좌석 API 검증 요청은 `GET /api/seats/1`에서 HTTP 403을 받았고, DB 대사는 성공했다. Queue admission 보호가 적용된 API라 대기/미입장 토큰으로 조회한 이 보조 결과는 판정에 쓰지 않는다. 좌석 정합성 판정은 DB snapshot을 사용한다.
- MySQL, Redis, Queue 및 앱의 격리된 V0 서비스는 실행 중이고 기존 OCI Volume은 변경하지 않았다.

### 보존된 Run01 원자료

OCI 원자료를 로컬에 복사했다.

`experiments/queue-polling-vs-sse/raw-results/v0/failed/run01/20261216T170743.716933KST_musical-high_target-vu-3000_reselection_run-01/`

이 폴더에는 `run-metadata.json`, `k6-points.json`, `load-generator-observations.json`, `seat-inventory-db-snapshot.json`, Fixture 정리 결과와 설정 파일이 포함된다. 런타임 샘플은 같은 Run 폴더의 `runtime-samples.jsonl`이다.

### 실행기 OOM 대응 결정

3,000 VU와 2,000 VU에서 실행기 OOM이 발생했다. 사용자는 VM 성능 증설과 구분해 experiment-runner 컨테이너 상한을 6 GiB로 지정했다. OCI VM 메모리/인스턴스는 변경하지 않았고 실행기 CPU 상한 1.5개와 서비스 자원은 유지했다. Compose가 `experiment-runner`만 재생성했으며 새 컨테이너는 6 GiB/1.5 CPU 상한으로 `running` 상태다.

## 2,000 VU 조건 적용 및 Run01 결과

먼저 사용자가 VU를 2,000으로 낮추도록 지시했고, 2 GiB 한도에서 OOM이 재현된 뒤 experiment-runner 컨테이너를 6 GiB로 설정하도록 추가 승인했다. 기존 설정 검사기가 admission 실험의 최소 사용자 수를 3,000으로 고정했으므로 `k6/scripts/pilot_config.py`의 허용 하한과 오류 문구를 2,000으로 맞췄다. 이는 지정한 부하 조건을 통과시키기 위한 하네스 설정 변경이다.

새 설정은 `baseline-async-2000.json`에서 VU 수, token pool, total users를 각각 2,000으로 지정하고 1,500석 및 X=200/Y=300을 유지한다. 기존 3,000개 합성 계정 중 첫 2,000개를 재사용해 새 계정을 추가 등록하지 않는다. 이전 3,000 VU config와 실패 자료는 보존한다.

2,000 VU 설정은 로컬과 OCI의 Plan-only 검증을 모두 통과했다. Plan은 target VU 2,000, 좌석 1,500, token pool 2,000, X=200/Y=300 및 Prometheus query plan을 확인했다. 이후 실행에서는 기존 3,000 계정 중 앞 2,000개를 로그인해 사용했으며 새 계정 생성은 0건이었다.

새 Fixture 생성과 k6 사전 검사는 성공했지만, k6가 14.1초 후 SIGKILL(-9)로 종료됐다. Docker 실행기의 `OOMKilled=true`가 다시 확인됐고 메모리 상한은 2 GiB 그대로였다. k6 RSS 관측 최대는 1,733,570,560 byte, CPU 최대 143%였다. VU 초기화 시계열은 `vus_max=2000`, `vus=2000`까지 도달했다. 종료 후 `k6-summary.json`이 없어 후처리에서 `FileNotFoundError`가 발생했다. 이 요약 파일 오류는 OOM 이후의 2차 증상이다.

부분 부하 산출물에는 iteration 시작 2,000회, HTTP 요청 780회, Queue Join 435회, Status poll 240회, Admission 200회, booking journey 시작 200회와 종료 8회가 기록됐다. 따라서 2,000 VU 부하가 실제 시작되기는 했으나 실행이 비정상 종료돼 이 결과를 성능 반복으로 집계하지 않는다.

실행 후 DB 일관 읽기 snapshot은 좌석 1,500개 중 AVAILABLE 1,448, LOCKED 26, RESERVED 26, 확정 예매 18건과 좌석 배정 26건을 확인했다. 중복 판매는 0건이었다. 이는 부분 실행 시점의 관측치이지 정상 완료 결과가 아니다. Fixture 삭제가 끝났고 `pilot-cleanup.json`의 오류는 0건이다.

원자료는 `experiments/queue-polling-vs-sse/raw-results/v0/failed/run01-2000/20261216T172203.765347KST_musical-high_target-vu-2000_reselection_run-01/`에 저장했다. 이 OOM 발생은 `State.OOMKilled=true`, 2 GiB cgroup 상한, k6의 -9 종료가 일치해 확인됐다. 현재 실행기 메모리 한도를 올리지는 않았다.

### 다음 실행 조건

사용자 지시에 따라 experiment-runner 메모리 상한을 6 GiB로 설정하고 실행기만 재생성했다. 이 값은 k6 옵션이 아니라 OCI VM 안의 Docker cgroup 상한이며 OCI VM 자체 증설은 하지 않았다. 2,000 VU Plan 설정과 CPU 1.5개 및 앱·Queue·DB 설정은 유지한다. Run01을 재시작한 뒤 정상 종료와 정합성 검증을 통과하면 Run02·Run03으로 진행한다. OOM 또는 부하 생성기 병목이 다시 나타나면 다음 반복 전에 멈추고 원자료를 검토한다. 향후 V1/V2도 같은 2,000 VU 및 실행기 자원 조건으로 맞춘다.

## 산출물 및 다음 단계

- 보존한 3,000 VU 설정: `experiments/queue-polling-vs-sse/v0/baseline-async-3000.json`
- 현재 2,000 VU 설정: `experiments/queue-polling-vs-sse/v0/baseline-async-2000.json`
- OCI Compose 설정: `experiments/queue-polling-vs-sse/v0/compose.override.yml`
- 실행기 Dockerfile: `experiments/queue-polling-vs-sse/v0/Dockerfile.runner`
- 실행 스크립트: `experiments/queue-polling-vs-sse/v0/run-v0-2000.sh`
- 런타임 지표 수집기: `experiments/queue-polling-vs-sse/v0/collect-runtime.py`

6 GiB 실행기가 기동된 상태에서 V0 Run01을 다시 시작하고 완료 검증 후 Run02·Run03으로 진행한다. 실행 결과와 원자료는 OCI의 `k6/results/` 및 로컬의 `experiments/queue-polling-vs-sse/raw-results/v0/`에 보존한다. 추가 오류나 정합성 위반이 발견되면 다음 반복으로 넘어가지 않고 해당 증거를 기록한다.
