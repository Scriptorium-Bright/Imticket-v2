# OCI 3,000명 예매 병목 조사

## 목적과 조건

OCI 168.107.28.124:8080에서 1,500석 공연 응답의 Gzip 성능을 비교한 뒤, 3,000 Target VU 재선택 모델로 병목을 확인한다. Hikari 대기, Tomcat 워커, HTTP 지연과 실패를 관찰하고, 병목이 재현되면 중단한다. 단일 시도 모델은 재선택 실행에서 병목이 확인되면 실행하지 않는다.

비교 조건은 musical-high 프로필과 1,500석이다. 재선택과 단일 시도는 각기 새 fixture로 측정하며, 워밍업 fixture는 측정 fixture와 분리한다. 결제는 저장소 설정대로 FAKE gateway를 사용한다.

## 사전 확인

OCI 2026-12-01 KST 기준 서버는 Git e25b4d3, ARM64 4 vCPU·약 24 GiB다. 앱, MySQL, Prometheus, Grafana가 동작 중이며 Health는 HTTP 200이었다. Tomcat 워커는 200개, Hikari 풀은 30개다.

1,500석이 모두 AVAILABLE인 임시 fixture의 Seat Map을 Accept-Encoding: gzip으로 조회했다. 응답은 HTTP 200이지만 Content-Encoding이 없어 본문이 154,230바이트 그대로였다. 기존 앱에는 압축 설정이 없고 Tomcat acceptCount는 기본값 100, Linux somaxconn은 4,096이다.

로컬 테스트 계정 1개와 fixture를 만들어 이 사전 확인에 사용했다. 실행 결과, fixture ID, 실제 설정, 단계별 측정 결과와 정리 상태는 아래에 계속 기록한다.

## 진행 기록

| 시각 (KST) | 단계 | 결과 |
|---|---|---|
| 사전 확인 | SSH 및 서버 상태 | IP와 imticket SSH alias 일치. 앱·MySQL·Prometheus·Grafana 정상 |
| 사전 확인 | 기존 설정 | 앱 이미지 imticket-v2-app:latest, Tomcat 200, Hikari 30, acceptCount 100 |
| 사전 확인 | Gzip 설정 전 | 1,500석, HTTP 200, identity 154,230 B, 압축 미적용 |

## Gzip 비교

2026-12-01 23시대 KST에 1,500석 Seat Map을 조건별 100회, 동시 요청 10개로 읽었다. 두 조건 모두 같은 OCI 앱 이미지와 Tomcat `acceptCount=100`을 사용했고, Gzip 설정만 바꿔 앱을 재기동했다. 10개 worker가 각각 HTTP 연결 하나를 만들고 10회 요청 동안 재사용했다. 본문은 매 요청마다 1,500석인지 확인했다.

| 조건 | Content-Encoding | 응답 크기 | 중앙 지연 | p95 |
|---|---:|---:|---:|---:|
| Gzip 끔 | identity | 154,230 B | 110.84 ms | 516.96 ms |
| Gzip 켬 | gzip | 8,868 B | 68.36 ms | 424.50 ms |

이 표본에서는 압축 응답이 94.25% 작았고, 중앙 지연은 38.3%, p95는 17.9% 낮았다. 100회씩 한 차례 측정한 저동시성 결과라서 부하 시험의 처리량이나 운영 p95로 일반화하지 않는다. 첫 비교 시도는 Compose에 오버라이드를 전달하지 않아 두 조건 모두 identity였으므로 폐기했다. 바로잡은 실행은 오버라이드 파일을 명시하고 응답 헤더까지 검증했다.

3,000개 고유 테스트 계정과 토큰 준비를 마쳤다. 계정 준비 트래픽은 측정 전에 끝냈다. 본 부하 실행은 서버 Gzip을 켜고 `server.tomcat.accept-count=100`을 설정했다.

## 3,000 VU 중단 기준

Prometheus 5초 스크레이프와 OCI의 공개 포트 listen socket을 관찰한다. HTTP 5xx, Hikari 연결 획득 시간초과 증가, k6 시스템 실패, 필수 모니터링 중단 중 하나가 보이면 graceful stop을 보낸다. Hikari pending이 두 스크레이프 연속 1 이상, Tomcat 사용 스레드나 앱 CPU가 최대치의 95% 이상으로 세 스크레이프 연속, API 지연 p95가 5초 이상이고 최근 표본이 30개 이상인 상태가 두 번 연속이면 중단한다. 공개 포트의 `ss`는 `Recv-Q`가 관측 `Send-Q`의 80% 이상으로 두 번 연속이면 보조 신호로 사용한다. 이 포트는 Docker publish listener여서 Tomcat 내부 `acceptCount` 큐와 동일한 지표는 아니다. 각 실행의 실시간 표본과 정지 사유를 결과 폴더에 남긴다.

## 재선택 3,000 VU 결과

2026-12-01 23:27 KST에 `musical-high` 프로필로 3,000 VU를 한 번에 시작했다. fixture는 1,500석 전부 AVAILABLE인 새 공연(`performanceTimeId=2`)이었다. 측정은 13.8초 뒤 중단됐다.

| 항목 | 관측 결과 |
|---|---:|
| Journey 시작 | 3,000, 시작 간격 0.247초 |
| Seat Map 요청 | 3,000 |
| HTTP 완료 | 360 |
| 시스템 실패 | 2,687: timeout 2,674, connection reset 13 |
| HTTP 5xx | 0 |
| 요청 지연 | p50 9.16초, p95 9.91초, p99 10.00초 |
| 예약 완료 / 좌석 판매 | 0건 / 0석 |
| 중단 시 미완료 Journey | 313 |

모든 Journey가 첫 Seat Map 단계에서 출발했고 좌석 선택·선점·결제 단계에 도달하지 못했다. 따라서 이 실행에서 확인된 병목은 좌석 충돌이나 결제 경합이 아니라, 동시 Seat Map 접근 초기에 나타난 응답 지연과 전송 실패다. 마지막 DB 검증은 초기 1,500석이 모두 AVAILABLE이고 oversell invariant가 통과했음을 확인했다.

중단 감시기는 부하 중 Prometheus 조회 timeout과 필수 series 누락을 연속으로 만난 뒤 23:27:46.988 KST에 k6에 SIGINT를 보내 안전 정지했다. k6 측 failure counter가 끝에 기록한 값은 2,687이다. 감시기 예외 때문에 이 정지는 특정 임계 지표가 아니라 모니터링 상실에 따른 것이다.

5초 간격의 실제 측정 구간 안에는 Prometheus 표본이 한 번만 들어왔다. 그 표본은 Tomcat busy 86/200, Hikari active 8/30·pending 0, app CPU 30%였다. 측정이 끝난 직후 23:27:51 KST의 다음 표본에서는 busy 114/200, Hikari active 30/30·pending 120, app CPU 83%가 관측됐고 Hikari acquisition timeout은 0이었다. 요청 실패와 함께 DB 연결 풀 대기가 밀린 정황이지만, 지표 간격이 거칠어 정확한 병목 시작 시점이나 단일 원인을 단정할 수 없다.

공개 포트 `ss`는 실행 중 표본에서 `Recv-Q=0`, `Send-Q=4096`을 보였다. 이 값은 Docker publish listener에서 읽혔고 Tomcat 내부 queue 점유를 나타내지 않는다. k6 프로세스는 최대 RSS 2.63 GiB(2.82 GB), CPU 111.9%를 사용했고 로컬 호스트의 swap 사용량은 최대 약 3.52 GiB(3.78 GB)였다. 따라서 로컬 부하 생성기 자원도 연결·응답 시간에 영향을 줬을 수 있다. OCI 호스트 CPU/네트워크 및 MySQL lock wait 지표는 수집되지 않아, 서버 DB 풀 압력과 클라이언트 쪽 영향을 분리하는 추가 계측이 필요하다.

재선택에서 시스템 오류가 확인되어 사용자 요청대로 단일 시도 실행은 건너뛰었다. 앱은 이후 Health HTTP 200, MySQL healthy, 앱 컨테이너 restart 0으로 회복 상태였고, 준비했던 두 임시 공연 fixture는 정리했다. Gzip 비교와 부하 실행에 사용한 임시 Compose override 파일을 지우고 원래 Compose 설정으로 앱을 재기동했다. 복구 후 Seat Map 응답은 HTTP 200, identity 154,230 B로 돌아왔다. 3,000개 생성 테스트 계정은 추후 시험 재사용을 위해 남아 있다.

측정 원본: [Gzip 비교 결과](/Users/jeonjeonghyeon/studyCollection/Imticket-v2/k6/results/oci-gzip-comparison-20261201.json). 실행 산출물: [재선택 결과 보고서](/Users/jeonjeonghyeon/studyCollection/Imticket-v2/k6/results/20261201T232731.450624KST_musical-high_target-vu-3000_reselection_run-01/report.md), [중단 및 실시간 지표](/Users/jeonjeonghyeon/studyCollection/Imticket-v2/k6/results/20261201T232731.450624KST_musical-high_target-vu-3000_reselection_run-01/monitor-summary.json).

## 다음 검증 가설: Redis ZSet 대기열

이번 결과는 3,000명이 0.25초 안에 좌석 목록 API를 동시에 호출하는 급격한 유입에서 연결·응답 실패가 발생했음을 보여준다. 저동시성 Gzip 비교는 p95 425 ms였으므로, 1,500석 응답 자체가 항상 큰 병목이라고 볼 근거는 부족하다. Hikari 대기 표본은 중단 직후에만 포착됐고 로컬 k6 호스트도 swap을 사용했으므로, ZSet 대기열 시험은 서버 DB 대기 압력과 부하 생성기 영향을 구분하면서 진행해야 한다.

ZSet은 FIFO에 가까운 대기 순서를 관리하는 데 쓸 수 있다. 하지만 ZSet의 최대 저장 인원과 실제 시스템에 동시 입장시키는 인원은 별개다. 병목을 줄이는 값은 주로 활성 예매 Journey 수와 입장률이다. 3,000명을 모두 대기열에 넣어도 한 번에 전부 풀어주면 기존 부하가 그대로 재현된다.

검증 시에는 대기열 진입을 첫 Seat Map 요청보다 앞에 두고, 입장 허가는 예약 완료·매진·취소·만료까지 예매 Journey 전체에 유지한다. Seat Map 직후 허가를 해제하면 다음 요약·선점 API에 부하가 몰릴 뿐이다. 중복 입장 방지, 원자적 순번/허가 부여, 만료된 허가 회수, 대기열 위치 조회 간격도 같이 설계한다.

비교 측정에서는 대기 인원 3,000명을 유지하면서 활성 Journey 상한과 초당 입장률을 작은 단계부터 올린다. 각 단계에서 대기 시간과 예매 시간, Hikari pending/active, 좌석 조회 p95, timeout/reset, 예약 정확성 및 oversell을 별도로 기록한다. 안전한 상한은 현재 자료만으로 정하지 않고 이 단계별 측정으로 찾는다. 이 가설은 아직 구현·검증 전이다.


## 쿼리 실행 시간·커넥션 점유 계측

2026-12-02 00:08 KST, 같은 OCI 환경에서 Gzip을 켜고 acceptCount=100으로 둔 채 재선택 3,000 VU를 한 번 더 실행했다. 앱 소스 코드는 바꾸지 않았고, Performance Schema 조회 권한도 추가하지 않았다. 애플리케이션 DB 계정은 Performance Schema 조회 권한이 없어 MySQL 컨테이너에서 관리자 계정으로 읽기 전용 스냅샷을 수집했다.

Seat Map SQL의 EXPLAIN ANALYZE는 임시 1,500석 fixture에서 약 1ms, 1,500행으로 끝났다. 실행 계획은 PRIMARY 인덱스 전체 스캔 뒤 performance_time_id 필터를 적용했다. 이 한 번의 유휴 조회만으로 동시 부하를 설명할 수는 없고, fixture도 단일 공연의 1,500행 규모이므로 더 큰 테이블에서의 인덱스 효율은 별도로 확인해야 한다.

Performance Schema의 같은 Seat Map SQL digest를 실행 전후 비교했다. 카운터는 누적값이며 두 스냅샷 사이에는 fixture 준비·정리와 앱 요청도 포함된다.

| 지표 | 실행 전 | 실행 후 | 차이 |
|---|---:|---:|---:|
| 실행 횟수 | 3,469 | 6,417 | 2,948 |
| SQL 누적 시간 | 23,658.596 ms | 28,081.954 ms | 4,423.358 ms |
| 구간 평균 SQL 시간 |  |  | 약 1.50 ms |
| rows examined / sent | 9,655,500 / 5,205,000 | 14,085,000 / 9,634,500 | 각각 +4,429,500 |
| 누적 최대 SQL 시간 | 35.887 ms | 35.887 ms | 증가 없음 |

Hikari의 누적 타이머도 실행 전후 차이로 평균을 계산했다. 기준 스냅샷은 00:06:40, 종료 후 스냅샷은 00:09:17 KST라서 부하 구간 이외의 fixture·검증 요청도 섞여 있다.

| Hikari 지표 | 실행 전후 차이 | 구간 평균 | 종료 후 관측 최대 |
|---|---:|---:|---:|
| Acquire | 3,360회, 합계 392.754초 | 약 116.89 ms | 951 ms |
| Usage | 3,360회, 합계 127.524초 | 약 37.95 ms | 1.576초 |
| Connection timeout | 0회 |  |  |

부하 직후에 잡힌 표본에서는 Hikari active 23/30, pending 100, Tomcat busy 30/200, 앱 CPU 91.4%였다. 이 표본은 k6 측정 종료 약 2초 뒤라서 정확한 부하 중 최고치로 보지는 않는다. 부하 시간대 Prometheus 조회가 연속 실패해 중단 감시기가 모니터링 상실 사유로 k6에 SIGINT를 보냈고, 실행 보고서는 검증 실패로 표시됐다. 따라서 3,000 VU 부하 결과는 완주한 정상 실행이 아니라 실패 양상을 관측한 중단 실행이다.

3,000개 Journey는 0.17초 안에 시작했다. Seat Map 요청 p50은 9.44초, p95는 10.05초였다. 2,601건은 10초 요청 시간초과, 51건은 연결 재설정으로 종료됐고, 396건은 Seat Map HTTP 응답을 받았다. 예약·선점 단계는 완료되지 않았고, 초기 1,500석은 모두 AVAILABLE로 남았다.

현재 관측으로는 Seat Map SQL 실행 자체가 10초 지연의 원인이라고 보기 어렵다. SQL은 부하 구간 평균 약 1.50ms였지만 HTTP 요청은 약 10초까지 밀렸고, Hikari 대기와 높은 앱 CPU 표본이 뒤따랐다. 애플리케이션 요청 처리·응답 전달과 연결 풀 압력이 함께 나타난 정황이다. 모니터링 공백과 로컬 k6 생성기의 자원 사용 때문에 어느 한 구간을 단일 원인으로 확정할 수는 없다. 좌석 선점·재선택 경합은 이번 요청들이 그 단계에 도달하지 않아 측정하지 못했다.

실행 후 임시 Compose override를 제거하고 원래 Compose 설정으로 앱을 재생성했다. Health는 HTTP 200, 컨테이너 restart count는 0이며 임시 SPRING_APPLICATION_JSON은 없는 것을 확인했다. 임시 fixture도 삭제됐다. 실행 산출물은 [이번 재선택 보고서](/Users/jeonjeonghyeon/studyCollection/Imticket-v2/k6/results/20261202T000813.015965KST_musical-high_target-vu-3000_reselection_run-01/report.md)와 [모니터링 표본](/Users/jeonjeonghyeon/studyCollection/Imticket-v2/k6/results/20261202T000813.015965KST_musical-high_target-vu-3000_reselection_run-01/monitor-samples.jsonl)에 있다.


### Prometheus 스크레이프 공백의 사후 확인

OCI Prometheus TSDB에 남은 up과 scrape_duration_seconds 시계열을 조회했다. 00:08:19와 00:08:24 KST 스크레이프에서 대상 앱의 up이 0으로 떨어졌고, 각각 약 5.00초가 걸렸다. 설정된 scrape timeout도 5초다. 00:08:29에는 up이 1로 회복됐다. 로컬 감시기에서 오류가 기록된 00:08:21, 00:08:26, 00:08:29와 시간대가 일치한다. 부하 중 앱의 Prometheus 지표 엔드포인트가 제한 시간 내 응답하지 못해 필수 Hikari/Tomcat 시계열을 읽지 못했을 가능성이 높다. 로컬 감시기는 예외 종류 RuntimeError만 남겨 구체적인 응답 오류는 확인할 수 없다.

Prometheus와 앱 컨테이너 로그에는 해당 시간대 오류 행이 없었다. 상세 근거는 [Prometheus 타깃 스크레이프 이력](/Users/jeonjeonghyeon/studyCollection/Imticket-v2/k6/results/20261202T000813.015965KST_musical-high_target-vu-3000_reselection_run-01/prometheus/target-scrape-history.json)에 보존했다. 기존 collection-status의 collected 표시는 테스트 후 쿼리가 성공했다는 뜻이며, 부하 시간대는 각 시계열에 유효 표본이 한 번뿐이라 모니터링 공백을 보여주는 값이다.


## OCI 호스트 계측을 붙인 재현

2026-12-02 00:33 KST, 이전과 같은 Gzip 켬·acceptCount=100 조건으로 재선택 3,000 VU를 재현했다. 이번에는 OCI의 임시 호스트 수집기가 59개 표본을 남겼다. 표본 간격은 Docker stats 응답 지연 때문에 평균 약 2.03초였다. 앱의 Actuator 지표 수집에 의존하지 않고 호스트 CPU·메모리, 컨테이너 자원, TCP 상태, MySQL 상태를 읽었다.

3,000 Journey는 0.275초 안에 시작했다. 첫 시스템 실패 지표가 확인되자 k6에 SIGINT를 보내 중단했다. 중단 처리 중 32건의 연결 재설정이 기록됐고 2,968개 Journey는 미완료였다. 의도적으로 중단한 실행이라 검증 상태는 실패이며, 예약은 없고 1,500석은 모두 AVAILABLE이었다.

| OCI 표본 | 관측값 |
|---|---:|
| 앱 컨테이너 CPU 최대 | 371.70% |
| 호스트 CPU 사용률 최대 | 80.47% |
| 앱 컨테이너 메모리 최대 | 530.5 MiB |
| MySQL 컨테이너 CPU 최대 | 29.74% |
| MySQL 컨테이너 메모리 최대 | 529.7 MiB |
| 호스트 MemAvailable 최소 | 약 16.9 GiB |
| MySQL Threads_running / row lock wait | 부하 직전 2 / 0 |

이번 부하에서 확인된 1차 병목은 앱 계층의 동시 요청 처리다. 3,000명 유입 직후 앱 컨테이너 CPU가 순간적으로 약 3.7개 코어 수준(371.70%)까지 올라가며 연결 재설정이 발생했다. 같은 수집 구간의 MySQL 컨테이너 CPU 최대는 29.74%, 호스트 MemAvailable 최저는 약 16.9 GiB였고, 이전 Performance Schema의 Seat Map SQL 구간 평균은 약 1.50ms였다. 따라서 DB 쿼리나 메모리보다 앱 CPU·요청 수용 경로에서 먼저 포화가 관측됐다. 이번 실행은 첫 시스템 실패 직후 중단했고 MySQL 상태 질의도 10초 간격이어서, JVM 내부에서 CPU를 소비한 정확한 코드 경로까지 확인한 것은 아니다.

부하 수집기와 테스트용 override는 모두 임시 파일로 운용했다. 실행이 끝난 뒤 수집 파일을 로컬 결과 폴더에 보존하고 서버의 임시 파일과 Gzip override를 지웠다. 앱은 원래 Compose 설정으로 재생성됐고 Health HTTP 200을 확인했다. [OCI 호스트 표본](/Users/jeonjeonghyeon/studyCollection/Imticket-v2/k6/results/20261202T003323.240106KST_musical-high_target-vu-3000_reselection_run-01/oci-host-sampler.jsonl), [이번 실행 보고서](/Users/jeonjeonghyeon/studyCollection/Imticket-v2/k6/results/20261202T003323.240106KST_musical-high_target-vu-3000_reselection_run-01/report.md), [중단 요약](/Users/jeonjeonghyeon/studyCollection/Imticket-v2/k6/results/20261202T003323.240106KST_musical-high_target-vu-3000_reselection_run-01/host-sampler-watch-summary.json).
