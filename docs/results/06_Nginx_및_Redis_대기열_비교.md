# Nginx 제한과 Redis ZSET 대기열 비교

## 목적과 고정 조건

초기 Phase 3·4 측정은 3,000개 재선택 Journey, X=200으로 진행했다. Phase 3은 Nginx Rate Limiting만, Phase 4는 Nginx와 Redis ZSET 대기열을 함께 썼다. 당시 Y는 단계적으로 바꾸고 Gzip은 켰으며, 별도 Gzip A/B만 Y=25에서 compression negotiation을 바꿨다. 모든 실행은 1,500석·FAKE 결제·같은 `musical-high` 프로필을 사용했다. 다음 반복은 문서 끝의 Loop Engineering 계획을 따른다.

Y 단계는 25, 50, 100, 200건/초다. 각 단계에서 총 3,000회 시작을 계획하며 실행 길이는 각각 120, 60, 30, 15초다. Target Arrival Rate의 마지막 경계 슬롯 한 건은 k6에서 시작되지 않을 수 있다. 실제 시작 건수와 dropped 건수를 별도로 기록한다.

Phase 3의 X=200은 부하 발생기의 최대 동시 VU로 고정한다. Nginx Rate Limiting은 API 요청 속도를 제한하지만 여러 API를 거치는 예매 세션 수를 직접 제한하지 않는다. Phase 4에서는 Redis ZSET의 활성 permit이 X=200을 서버 측에서 제한한다. 두 단계의 X 집행 주체는 다르며 결과 해석에 이를 반영한다.

## OCI 적용 구성

테스트 주소 `168.107.28.124:8080`은 Nginx가 받고 내부 앱으로 전달한다. 앱 컨테이너의 호스트 포트 공개를 제거해 Nginx 우회를 막았다. Nginx는 Seat Map 경로의 전역 제한을 Y건/초로 적용하며 초과 요청은 최대 200건까지 지연 대기시킨다. JSON Gzip은 Nginx에서 적용한다.

Redis 7.4와 Python 큐 서비스를 OCI Compose에 추가했다. 큐 gate는 실험 중 Phase 4에서만 켠다. 큐는 performance time별 대기 ZSET, 활성 permit ZSET, 초당 입장 이력 ZSET을 사용한다. Redis Lua 스크립트가 순번 부여·만료 회수·활성 상한·rolling 1초 입장 상한을 원자적으로 처리한다. Nginx는 예매 API마다 큐 활성 permit을 검증한다. permit은 예매 Journey 종료 시 회수하고, 클라이언트 중단 시 120초 lease로 회수한다.

Gzip 응답은 본 측정 전 1,500석 fixture 조회에서 `Content-Encoding: gzip`을 확인한다. 검증이 실패하면 측정을 시작하지 않는다. 앱 내부에서는 기존 Prometheus HTTP·Tomcat·Hikari·JVM 지표를 수집하고, OCI에서는 앱·MySQL·Nginx·Redis·큐 컨테이너 CPU와 메모리를 2초 간격으로 기록한다.

## 중단 기준

목표 Y를 유지하지 못해 k6가 200 VU 상한에 도달하거나, dropped iteration이 생기면 해당 단계에서 더 높은 Y로 올리지 않는다. Hikari pending, Tomcat worker, 앱/DB CPU, timeout·5xx, Prometheus 수집 상태도 함께 확인한다. 정상적인 `SEAT_UNAVAILABLE` 재선택 경합은 시스템 오류와 분리한다.

## Phase 3: Nginx만 적용

| Y (요청/초) | 실제 Journey 시작 | dropped | Seat Map client p95 | Seat Map server p95 관측 | 앱 CPU 최대 | MySQL CPU 최대 | Tomcat busy 최대 | Hikari pending 최대 | 예매 완료 | 시스템 오류 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | 2,999 | 0 | 892 ms | 8 ms | 127% | 42% | 3 / 200 | 0 | 903 | 0 |
| 50 | 2,999 | 0 | 1,013 ms | 13 ms | 133% | 88% | 5 / 200 | 0 | 904 | 0 |
| 100 | 2,551 | 448 | 1,850 ms | 618 ms* | 235% | 141% | 182 / 200 | 142 | 934 | 0 |

### Gzip ON/OFF — 고정 Y=25 대조

두 실행 모두 Nginx-only, 총 3,000명, X=200, Y=25, `musical-high` 재선택, 1,500석 조건이다. 큐 gate는 껐다. ON은 요청 `Accept-Encoding: gzip`, OFF는 `identity`로 설정했고 fixture 사전 조회에서도 각각 gzip/identity 응답을 확인했다. 두 실행에서 Y나 X는 바꾸지 않았다.

| 설정 | 전체 응답 수신량 | Seat Map client p95 | 전체 HTTP p95 | 실제 시작 | dropped | 시스템 오류 | Hikari pending 최대 | Tomcat busy 최대 | Nginx CPU 최대 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Gzip ON | 33.22 MB | 892 ms | 888 ms | 2,999 | 0 | 0 | 0 | 3 / 200 | 11.0% |
| Gzip OFF | 477.20 MB | 1,674 ms | 1,661 ms | 2,999 | 0 | 0 | 0 | 2 / 200 | 8.0% |

Gzip ON은 k6 총 `data_received`를 93.04% 줄였고 Seat Map client p95는 781.9ms(46.7%) 낮았다. `data_received`는 Seat Map만이 아니라 모든 API 응답의 합이다. 두 실행 모두 k6 검증과 Prometheus 필수 쿼리 29개 수집이 통과했다. 표본에서 ON의 Nginx CPU가 약 3%p 높았지만 app/MySQL/Hikari/Tomcat은 포화되지 않았다.

- ON: [k6 보고서](../../k6/results/20261202T012918.360995KST_musical-high_reselection_pilot_run-01/report.md), [OCI 표본](../../k6/results/20261202T012918.360995KST_musical-high_reselection_pilot_run-01/oci-host-sampler.jsonl)
- OFF: [k6 보고서](../../k6/results/20261202T020623.696878KST_musical-high_reselection_pilot_run-01/report.md), [OCI 표본](../../k6/results/20261202T020623.696878KST_musical-high_reselection_pilot_run-01/oci-host-sampler.jsonl)

`client p95`는 부하 발생기부터 Nginx와 앱을 거쳐 응답 본문을 받을 때까지의 시간이다. `server p95`는 Spring HTTP 요청 처리 구간이다. Y=100의 server p95는 유효한 Prometheus histogram quantile 점이 한 개뿐이므로 탐색용 수치로만 본다.

Y=25와 Y=50에서는 개별 API 요청 오류가 없었고 Hikari 대기도 없었다. 단, Nginx를 포함한 client p95는 0.9~1.0초였다. 앱 내부 Seat Map p95는 8~13ms였다.

Y=100에서는 k6가 X=200 상한에 닿아 448개 시작을 포기했고 목표 100건/초를 유지하지 못했다. 같은 구간에 앱 컨테이너 CPU 최대 235%, MySQL 141%, Tomcat busy 182/200, Hikari active 30/30·pending 최대 142가 관측됐다. HTTP timeout·5xx와 Journey 시스템 오류는 0이었지만, 요청 처리 대기가 급격히 늘어났다. 따라서 Phase 3에서는 Y=100을 최초 병목 구간으로 기록하고 Y=200은 실행하지 않았다.

## Phase 3 실행 원본

- Y=25: [k6 보고서](../../k6/results/20261202T012918.360995KST_musical-high_reselection_pilot_run-01/report.md), [OCI 표본](../../k6/results/20261202T012918.360995KST_musical-high_reselection_pilot_run-01/oci-host-sampler.jsonl)
- Y=50: [k6 보고서](../../k6/results/20261202T013331.115048KST_musical-high_reselection_pilot_run-01/report.md), [OCI 표본](../../k6/results/20261202T013331.115048KST_musical-high_reselection_pilot_run-01/oci-host-sampler.jsonl)
- Y=100 중단: [k6 보고서](../../k6/results/20261202T013540.774024KST_musical-high_reselection_pilot_run-01/report.md), [OCI 표본](../../k6/results/20261202T013540.774024KST_musical-high_reselection_pilot_run-01/oci-host-sampler.jsonl)

2026-12-02 01:21 KST의 첫 Y=25 시도는 큐 validator가 Phase 3 요청 경로에 남아 있어 비교에서 제외했다. 그 뒤 Gzip 응답을 확인하는 ON 실행과, 같은 Y=25에서 identity 응답을 강제한 OFF 실행으로 유효한 대조를 마쳤다. 첫 실행은 [별도 진단 보고서](../../k6/results/20261202T012149.619276KST_musical-high_reselection_pilot_run-01/report.md)에 보존한다.

## Phase 4: Nginx + Redis ZSET

### Y=25 — 큐 진입 병목 기준점

X=200, 3,000 target VU, 대기열 admission Y=25건/초, Gzip 사용 조건으로 Nginx와 Redis ZSET gate를 함께 적용했다. 사전 좌석/Gzip 검증은 통과했다. `/queue/` 경로에는 Nginx `limit_req`가 없어서 3,000개 join 요청은 거의 동시에 큐 서비스에 도착했다. Y=25는 join 유입률이 아니라 Redis 대기열 admission 상한이다. 테스트 시작 전 permit을 놓치는 검증 경로가 두 번 발견되어 수정했으며, 두 사전 실패 시도는 부하 결과에서 제외했고 fixture도 자동 정리됐다.

실제 부하 실행은 약 61초 뒤 병목 확인 후 중단했다. k6에서는 큐 join 3,000회, admission 1,032회, status 조회 34,809회, 큐 실패 이벤트 1,661건(join 1,363, status 296, release 2건)이 기록됐다. 큐 join 응답 p50은 1.37초, p95 29.69초였고 1,359건이 499로 끊겼다. status 응답 p95는 91ms였으며 296건이 timeout/499로 끊겼다. 평균 큐 대기는 26.8초, p95 49.0초, 최대 58.8초였다. 3,000 iteration 중 2,691회가 끝났고 309회는 미완료 상태였다. 예매 완료는 916건, Journey 시스템 timeout은 16건이다. 중단 시 Redis 표본은 waiting 1,764, active 200이었다.

선택한 실행 시간대의 Nginx 로그에서 큐 join은 200이 1,637건, client abort 499가 1,359건이었다. 큐 status는 200이 34,534건, 499가 300건이었다. k6와 Nginx 집계는 기록 경계가 달라 완전히 일치하지 않는다.

OCI 2초 표본상 queue CPU 최대 108.8%, Nginx 44.6%, app 65.0%, MySQL 50.8%, Redis 22.2%였고 호스트 메모리 여유는 최소 16.35 GiB였다. Queue 프로세스 수는 최대 130으로, 코드에 설정된 128 worker 규모에 도달했다. 같은 부하 구간을 사후 복구한 Prometheus 자료에서 Hikari active 최대 3/30, pending 0, timeout 0, Tomcat busy 최대 4/200, JVM process CPU 최대 14.5%를 확인했다. Redis `EVAL`은 44,613회 평균 51.91µs였고 slowlog는 0건이었다. **대기열 HTTP 처리 계층에서 병목이 발생한 것은 확인했지만**, 당시 executor backlog와 upstream 연결 점유를 수집하지 않아 128 worker 포화가 단독 원인인지는 확정하지 않았다. 초당 약 554회의 status poll도 같은 처리 경로에 추가 부하를 줬다.

Prometheus 최종 조회는 처음에 OCI 장애가 아니라 수동 중단 때 로컬 임시 SSH 터널(`127.0.0.1:63962`)이 끊겨 실패했다. 원격 Prometheus `/ready`와 앱 scrape target은 정상이었다. 새 터널로 테스트 시간대의 query range를 다시 수집해 필수 쿼리 29개를 모두 복구했고, 터널 SSH 프로세스는 별도 세션으로 분리해 재발을 막았다. 이 실행은 수동 중단되어 k6 summary가 완성되지 않았으므로 완주 성능 비교로 간주하지 않는다. 당시 결과는 Y=25에서 대기열 경로가 통과하지 못했다는 기준점이다. 원자료는 [중단 기록](../../k6/results/20261202T014422.674785KST_musical-high_target-vu-3000_reselection_run-01/queue-bottleneck-notes.md) 및 같은 디렉터리의 원시 파일에서 확인할 수 있다.

## 현재 적용 상태

Run23 종료 후 OCI에서 확인한 적용값은 X=200, 대기열 admission Y=75건/초, Nginx 좌석 조회 제한 75건/초, queue join 유입 제한 1,000건/초, Python HTTP worker 256×2, Gzip 사용, Redis queue gate 활성화다. 실제 컨테이너 환경변수와 `nginx -T` 결과를 확인했다. 이 값은 Y=75 진단 반복을 위한 상태이며, 3,000명 완주가 검증된 설정은 아니다.

## 현재 실험 계획

현재는 3,000 VU, X=200을 고정하고 Y만 단계적으로 올린다. Nginx rate limiting과 Redis ZSET 대기열을 함께 적용하고, 각 단계에서 3,000 Journey가 모두 시작·종료됐는지, dropped iteration·전송 오류가 없는지, 필수 Prometheus 표본과 서버 원자료가 보존됐는지 확인한다. 하나라도 충족하지 못하면 다음 Y로 올리지 않고 해당 구간을 병목 기준점으로 기록한다.

문제 원인을 확인한 뒤에는 X와 Y를 그대로 유지해 같은 단계에서 수정 효과를 재검증한다. Y=75에서 Hikari pool 대기가 반복 확인되어 현재는 Y를 더 올리는 일을 멈췄다. Hikari 대기 경로를 특정하고 공개 TCP 연결 손실과 구분한 다음, 같은 X/Y로 재측정한다. 3,000 VU가 검증을 통과한 뒤에만 더 높은 사용자 수 단계를 별도 계획으로 연다. 이전 초안의 X/Y 후보 조합 및 4,000–8,000 VU 계획은 현재 지시와 달라 이 단계에는 적용하지 않는다.

### Loop 1: 대기열 worker 128 → 256

1. **문제:** 기준 실행에서 128 worker 조건의 join 499와 queue 실패가 컸다.
2. **해결 계획:** target 3,000 VU, X=200, Y=25를 유지하고 worker만 256으로 바꿔 완주한다.
3. **수정:** `QUEUE_HTTP_WORKERS` 환경 설정을 추가하고 OCI 컨테이너에서 256을 확인했다.
4. **결과:** [실행 보고서](../../k6/results/20261202T083606.169711KST_musical-high_target-vu-3000_reselection_run-01/report.md). 3,000 iteration은 모두 끝났고 dropped 0이지만 검증은 실패했다. join 3,000건 중 816건이 Nginx 499, status 조회 240,989건 중 559건이 499였으며 admission은 1,608건, queue 실패는 1,393건이다. queue wait p95는 336.8초, 예매 완료는 899건, Journey timeout은 26건이다. HTTP 5xx는 없었다. 실행 중 queue CPU 평균/최대 49.2%/134.1%, Redis 11.6%/24.9%, 앱 7.7%/67.8%, MySQL 6.3%/52.6%였다. worker만 256으로 늘려서는 통과하지 못했고 CPU 포화도 단독 원인으로 확인되지 않았다.

### Loop 2: queue upstream 연결 수명 분리

1. **문제:** 256 worker 실행도 join/status 499와 긴 queue 대기를 남겼다. 원인을 구분할 Nginx upstream timing과 queue TCP 연결 수가 없었다.
2. **해결 계획:** 3,000 VU, X=200, Y=25, worker 256을 고정하고 queue upstream 연결 종료와 timing/연결 계측을 확인한다.
3. **수정:** OCI Nginx 1.30.8의 `/queue/`를 HTTP/1.0 + `Connection: close`로 바꾸고 upstream timing을 기록했다. 내부 `/_queue/validate`는 부하 시작 뒤 graceful reload로 바뀌어 실행 전체는 완전한 단일 조건이 아니다. 부하 중인 app/DB는 재시작하지 않았다.
4. **결과:** [실행 보고서](../../k6/results/20261202T085624.587736KST_musical-high_target-vu-3000_reselection_run-01/report.md). 3,000 iteration, dropped 0; admission 2,778건, queue 실패 461건, queue wait p95 206.4초, 예매 919건, system failure 1건이다. 첫 worker run보다 admission은 늘었지만 검증은 실패했다. queue CPU 평균/최대 100.4%/147.4%, queue HTTP worker 257개, established 연결 최대 1,560개, listen backlog 최대 1,505개였다. Nginx에는 upstream premature-close 로그가 37,392회 남았다. queue upstream 연결 종료 설정만으로는 원인을 해결하지 못했다.

### Loop 3: Python 응답의 연결 종료 표시

1. **문제:** Loop 2에서 upstream premature-close 기록이 37,392건이었다. Python handler가 닫는 연결을 응답 헤더에도 표시하는지 확인할 필요가 있었다.
2. **해결 계획:** 3,000 VU, X=200, Y=25, worker 256을 유지하고 queue 두 경로를 시작 전에 같은 HTTP/1.0 + close 설정으로 맞춘다.
3. **수정:** queue service의 JSON·빈 응답에 `close_connection`일 때 `Connection: close`를 추가하고 OCI queue만 재생성했다. Nginx 설정은 부하 전에 직접 경로와 내부 validate 경로 모두 반영했다.
4. **결과:** [실행 보고서](../../k6/results/20261202T091119.245250KST_musical-high_target-vu-3000_reselection_run-01/report.md). 3,000 iteration, dropped 0, admission 2,982, queue join 실패 18건으로 workload 검증은 실패했다. Prometheus는 수집됐다. 측정 구간 Nginx에는 join/status/leave 2,982/119,460/2,982건이 모두 200으로 기록됐고 upstream error는 0건이었다. 대신 status upstream connect p95 873ms, header p95 2,297ms, queue listen queue 최대 1,645, established 최대 2,064가 관측됐다. 응답 종료 오류는 사라졌지만 요청 처리 압박은 남았다. [Nginx 공식 설명](https://blog.nginx.org/blog/keep-alive-to-upstreams-is-now-default-in-nginx-1-29-7), [Python 공식 문서](https://docs.python.org/3.14/library/http.server.html#http.server.BaseHTTPRequestHandler.protocol_version).

### Loop 4: Nginx upstream keep-alive 재사용

1. **문제:** Loop 3은 status 조회가 초당 평균 668회였고 매번 upstream TCP 연결을 새로 만들었다. 4 OCPU에서 Nginx CPU 최대 277%, queue CPU 최대 144%였으며 status 연결 설정 p95가 873ms였다.
2. **해결 계획:** 사용자 3,000, X=200, Y=25, worker 256, poll 1.0±0.5초를 유지하고 upstream 연결 방식만 재사용으로 바꾼다. 요청 ID를 함께 기록한다.
3. **수정:** `/queue/`와 `/_queue/validate`를 HTTP/1.1로 바꾸고 `Connection` 헤더를 비워 Nginx upstream keep-alive를 사용했다. worker당 idle cache는 16으로 제한했다. queue auth 설정과 X/Y는 유지했다.
4. **결과:** [실행 보고서](../../k6/results/20261202T092831.074482KST_musical-high_target-vu-3000_reselection_run-01/report.md). 3,000 iteration, dropped 0, admission 2,943, queue 오류 57건(join 40, status 17)으로 검증은 실패했다. Nginx upstream error는 0건이었다. status upstream connect p95는 0ms, header p95는 272ms로 개선됐고 Nginx CPU 최대도 58%로 낮아졌다. 반면 join header p95는 6.45초였고 queue CPU 최대 162%, listen queue 최대 1,386이었다. 연결 재사용은 TCP 연결 비용을 줄였지만 Python 처리 대기는 남았다.

### Loop 5: Python queue worker 256 → 512

1. **문제:** Loop 4에서 worker pool 대기 가능성과 join/status timeout이 확인됐다. Nginx connect 지연은 줄었지만 3,000개 join burst가 queue handler로 몰렸다.
2. **해결 계획:** upstream keep-alive를 유지한 채 worker 수만 256에서 512로 올리고 같은 3,000 VU, X=200, Y=25, poll 주기로 다시 측정한다. 실패 ID를 k6와 Nginx 양쪽에서 대조한다.
3. **수정:** OCI queue 컨테이너만 worker 512로 재생성했다. k6 실패 로그에 join/status request ID를 남기도록 보완했다. Nginx와 admission 조건은 바꾸지 않았다.
4. **결과:** [실행 보고서](../../k6/results/20261202T093739.177332KST_musical-high_target-vu-3000_reselection_run-01/report.md). admission은 2,943에서 2,998로 늘고 queue 오류는 57에서 2로 줄었지만, 두 실패 ID(`k6-214-0-join-0`, `k6-1496-0-join-0`)는 Nginx access log에 없었다. 두 요청은 Nginx에 완결된 요청으로 기록되기 전에 timeout됐으며, 어느 네트워크 구간에서 멈췄는지는 아직 확정하지 못했다. 모든 기록된 join은 200, upstream error는 0건이다. join header p95는 8.83초로 더 낮아지지 않았고 queue listen queue는 1,403까지 남았다. 512 worker는 admission 실패 수를 크게 줄였지만 workload validation은 2명의 여정 누락 때문에 실패했다. queue CPU 최대 128%, Nginx 최대 55%, host load 최대 13.97이었다.

### Loop 6: Nginx/host ingress 계측

1. **문제:** Loop 5의 실패 요청이 Nginx access log에 없어, 요청이 OCI ingress에 도달했는지 구분하지 못했다.
2. **해결 계획:** 3,000 VU, X=200, Y=25, worker 512, keep-alive 16을 유지하고 Nginx listen queue와 host TCP drop/overflow 카운터를 함께 수집한다.
3. **수정:** 2초 간격으로 Nginx TCP 상태와 host `ListenOverflows`, `ListenDrops`, `TCPBacklogDrop` 등을 기록하도록 OCI sampler를 보강했다.
4. **결과:** [실행 보고서](../../k6/results/20261202T094530.950003KST_musical-high_target-vu-3000_reselection_run-01/report.md). admission 2,965/3,000, join 실패 35건(8 reset, 4 dial timeout, 23 request timeout)으로 검증은 실패했다. 실패 ID 35개는 Nginx 완료 access 기록에 없었다. Nginx listen queue 최대 0, host ListenOverflows 0, ListenDrops는 7에서 변하지 않았고 TCP backlog/drop 카운터도 증가하지 않았다. 반면 queue service listen queue는 최대 1,303이었다. 이는 queue 경로의 압박을 보여주지만 worker pool이 꽉 찼다는 증거는 아니다. `/proc`의 513 threads도 active worker 수를 뜻하지 않는다.

### Loop 7: queue worker 활성·대기 계측 시도

1. **문제:** Loop 6은 queue 서비스 내부에서 handler가 실행 중인지, executor 대기열이 쌓이는지 보여주지 않았다.
2. **해결 계획:** 같은 3,000 VU, X/Y, worker 512, keep-alive 16 조건에서 active/pending handler를 2초마다 기록한다.
3. **수정:** queue 서비스에 loopback 진단 endpoint와 sampler를 추가했다. 첫 구현은 endpoint도 부하 대상 worker pool 안에서 처리해, 가장 바쁜 구간의 일부 표본 10/107건을 놓쳤다. 이 계측 자체가 worker 상태 조회를 지연시킬 수 있음을 확인해 다음 반복은 별도 loopback listener로 분리한다.
4. **결과:** [실행 보고서](../../k6/results/20261202T095304.488913KST_musical-high_target-vu-3000_reselection_run-01/report.md), [OCI 표본](../../k6/results/20261202T095304.488913KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run07-sampler-final.jsonl), [Nginx 원본 로그](../../k6/results/20261202T095304.488913KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run07-nginx.log). 3,000 iteration은 끝났고 admission 2,992/3,000, join 실패 8건이라 검증은 실패했다. Nginx 완료 로그에는 join 2,994건이 모두 200/upstream 200으로 남았고 upstream error는 0건이었다. 실패 ID 8개는 모두 완료 로그에 없었다. 유효 표본에서는 active handler 최대 394/512, pending 최대 6, queue listen queue 최대 112였지만, worker 진단이 몰린 구간에 표본이 빠져 512 포화 여부를 확정할 수 없다. Nginx listen queue는 0, host TCP drop 카운터는 증가하지 않았다.

**다음 조치:** worker 수를 더 올리지 않고 512를 유지한다. 진단을 queue 처리 pool과 독립된 `127.0.0.1:8082` listener로 옮기고, active/pending 수와 가장 오래 대기한 요청 시간, accept-to-worker 시작 지연을 빠짐없이 수집해 같은 조건을 다시 검증한다. active가 512에 닿고 pending이 누적될 때만 worker 증설을 다음 변수로 시험한다.

### Loop 8: 독립 진단으로 queue burst 재검증

1. **문제:** Loop 7은 진단 endpoint가 worker pool 안에 있어 실패 시점 표본을 놓쳤다. 따라서 worker 증설을 판단할 수 없었다.
2. **해결 계획:** 같은 3,000 VU, X=200, Y=25, worker 512, keep-alive 16 조건을 유지하고 pool 외부 진단 listener에서 active/pending, accept-to-worker 지연, listener backlog를 모두 수집한다.
3. **수정:** stats HTTP listener를 queue 컨테이너의 loopback `127.0.0.1:8082`에 분리하고 executor 대기 나이와 누적 start/completion 지연 지표를 추가했다. 부하 전 표본 2/2건, 부하 중 표본 86/86건을 받았다.
4. **결과:** [실행 보고서](../../k6/results/20261202T100225.069927KST_musical-high_target-vu-3000_reselection_run-01/report.md), [OCI 표본](../../k6/results/20261202T100225.069927KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run08-sampler-final.jsonl), [Nginx 원본 로그](../../k6/results/20261202T100225.069927KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run08-nginx.log), [실제 Nginx 설정](../../k6/results/20261202T100225.069927KST_musical-high_target-vu-3000_reselection_run-01/nginx-effective-config.txt). admission은 2,985/3,000, join 실패는 15건(6 dial timeout, 9 request timeout)으로 workload 검증에 실패했다. 측정 중 worker active 최대 191/512, executor pending 최대 74, 가장 오래된 pending 270ms였지만 queue TCP listen backlog는 최대 1,425였다. Nginx listen queue는 0, host TCP drop/overflow도 증가하지 않았다. Nginx에서 기록된 queue join의 upstream connect p95는 2ms, response-header p95는 10.876초였다. 실제 설정에서 rate limit은 좌석 조회에만 있고 `/queue/{id}/join`은 제한 없이 queue 서비스로 전달됐다. 이는 512 executor worker가 가득 찬 상황보다 동시 join burst를 queue 서비스가 받아 처리하는 listener/accept 경로의 정체를 더 강하게 가리킨다. 단, 실패한 6 dial timeout의 외부 연결 경로는 별도 원인으로 남는다.

### Loop 9: Nginx queue-join 유입 제한 200/s

1. **문제:** Loop 8은 512 worker pool 포화는 보이지 않았지만 queue TCP listener backlog가 1,425까지 올랐고 `/queue/{id}/join`에는 Nginx 유입 제한이 없었다.
2. **해결 계획:** VU=3,000, X=200, Redis admission Y=25, worker=512, keep-alive=16을 유지하고 queue join만 200건/초, burst 3,000으로 지연 전달한다.
3. **수정:** Nginx에 `QUEUE_JOIN_RPS` zone과 join 전용 location을 추가했다. 실제 설정에서 `200r/s`와 `burst=3000`을 확인했다.
4. **결과:** [실행 보고서](../../k6/results/20261202T101643.605175KST_musical-high_target-vu-3000_reselection_run-01/report.md), [OCI 표본](../../k6/results/20261202T101643.605175KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run09-sampler-final.jsonl), [Nginx 원본 로그](../../k6/results/20261202T101643.605175KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run09-nginx.log), [실제 설정](../../k6/results/20261202T101643.605175KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run09-nginx-effective-config.txt). admission 2,936/3,000, join 실패 64건(51 reset, 4 dial timeout, 9 request timeout)으로 검증에 실패했다. 429는 없고 Nginx 499는 50건이었다. 정상 완료 join의 Nginx request p50/p95/max는 6.62/15.62/26.65초였지만 upstream response p50은 61ms였다. 대부분의 정상 완료 응답 지연은 Nginx 제한 대기였다. queue listener backlog는 1,146, Nginx listener backlog는 0이었다. worker pool active=512/pending=515도 관측됐지만 join 오류가 난 뒤에 나타나 초기 실패의 단독 원인은 아니다. 200/s는 실패를 줄이지 못했고 응답 지연을 키웠다.

### Loop 10: queue acceptor 1개 → 2개

1. **문제:** Loop 9에서 single queue process의 accept backlog와 후반 pool 대기가 모두 남았다. 1024 worker를 먼저 적용하면 acceptor 수와 total worker 수가 함께 바뀐다.
2. **해결 계획:** X=200, Y=25, VU=3,000, join 제한 200/s를 유지하고 총 worker=512를 두 인스턴스에 256씩 나눠 accept loop 수만 늘린다.
3. **수정:** 두 번째 queue 컨테이너를 추가해 Redis를 공유하고, Nginx upstream을 두 인스턴스에 라운드로빈으로 연결했다. sampler는 두 인스턴스별 active/pending/backlog를 기록하고 Nginx 로그에 upstream 주소를 남긴다.
4. **결과:** [실행 보고서](../../k6/results/20261202T102815.415699KST_musical-high_target-vu-3000_reselection_run-01/report.md), [OCI 표본](../../k6/results/20261202T102815.415699KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run10-sampler-final.jsonl), [Nginx 원본 로그](../../k6/results/20261202T102815.415699KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run10-nginx.log), [실제 설정](../../k6/results/20261202T102815.415699KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run10-nginx-effective-config.txt). upstream 요청은 두 인스턴스에 56,306/56,262건으로 거의 균등 분배됐다. admission 2,958/3,000, join 실패 42건(2 reset, 40 request timeout)으로 검증은 실패했다. 합산 queue listener backlog 최대는 1,146에서 644로 줄었고, 성공 join의 upstream header p95는 6.49초에서 143ms로 줄었다. Nginx queue join request p95는 12.51초였으며, queue instance 1은 active 256/pending 169, instance 2는 active 159/pending 45까지 올랐다. 총 worker 수는 포화 직전까지 사용됐지만 실패 ID 41개가 완료 access record에 없고 queue service log도 비어 있어 남은 timeout의 정확한 hop은 확정하지 못했다. accept 병목은 완화됐지만 3,000명 조건은 아직 통과하지 못했다.

**다음 조치:** 독립 검증에서 queue 요청의 약 89%가 status polling으로 확인되어, join 제한을 바꾸기 전에 poll 간격만 1초에서 2초로 바꿔 Loop 11에서 확인했다. worker는 총 512로 유지한다.

**CS/포트폴리오 포인트:** admission rate와 join 유입률은 별개다. worker pool, accept backlog, upstream 연결 재사용, polling 부하를 분리해 관측하고 조정한다.

### Loop 11: status polling 간격 1초 → 2초

1. **문제:** Loop 10은 3,000 VU에서 admission 2,958건, join 실패 42건으로 검증에 실패했다. 독립 검증 결과 queue 요청의 약 89%가 status polling이었고, timeout 때 worker pending도 남아 polling 부하를 먼저 분리할 필요가 있었다.
2. **해결 계획:** VU=3,000, X=200, Redis admission Y=25건/초, queue join 제한=200건/초, 인스턴스 2개·총 worker=512, Gzip·reselection을 고정하고 poll 간격만 `1초 → 2초`로 바꾼다.
3. **수정:** poll 간격을 2초, jitter를 ±0.5초로 설정했다. OCI 표본과 Nginx access log를 run11 결과 폴더에 보존했다.
4. **결과:** [실행 보고서](../../k6/results/20261202T103752.737576KST_musical-high_target-vu-3000_reselection_run-01/report.md), [OCI 표본](../../k6/results/20261202T103752.737576KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run11-sampler.jsonl), [Nginx 원본 로그](../../k6/results/20261202T103752.737576KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run11-nginx.log), [실제 설정](../../k6/results/20261202T103752.737576KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run11-nginx-effective-config.txt). 3,000 iteration은 완료했지만 queue join transport 오류 29건(22 reset, 7 dial timeout)으로 admission은 2,971건이라 검증 실패다. 별도의 HTTP 실패 32건은 정상적인 `pre-reserve 409` 좌석 경합이다. Run10 대비 status poll은 106,646→71,424건(약 33% 감소), combined active handler peak는 396→92, pending은 214→2, listener backlog는 644→1로 줄었다. Queue CPU 최대도 약 82–85%에서 51–53%로 낮아졌다. 반면 worker pool은 인스턴스별 active 최대 49/256, 47/256에 그쳤고 Nginx listen queue는 0, host TCP ListenDrops/ListenOverflows 변화가 없었다. 따라서 worker 증설은 근거가 없다. 실패 29건 중 11건은 Nginx 499, 9건은 Nginx가 upstream 200을 기록했지만 K6는 reset으로 관측, 9건은 Nginx access log에 없다. 성공 join의 Nginx request p95는 12.256초였지만 upstream header p95는 7ms로, 지연 대부분은 200건/초 Nginx 제한 대기였다. 남은 오류는 queue worker가 아니라 ingress/클라이언트 연결·응답 전달 구간에 있다. 단, 해당 구간의 정확한 네트워크 hop은 아직 미확정이다.

**다음 조치:** worker=512, X=200, Y=25, VU=3,000, poll=2초를 유지한다. Nginx의 queue join 유입 제한만 200→3,000건/초로 바꾸고, Nginx/OCI 연결 지표를 함께 수집해 12초 지연과 reset/dial 오류가 제한 대기에서 비롯됐는지 재검증한다. Redis admission Y는 바꾸지 않는다.

### Loop 12: Nginx queue join 제한 200/s → 3,000/s

1. **문제:** Loop 11에서 queue worker 압력은 낮아졌지만 join 오류 29건이 남았다. Nginx join 제한으로 정상 join도 p95 12.3초 지연되어 제한 대기 영향을 분리할 필요가 있었다.
2. **해결 계획:** VU=3,000, X=200, Redis admission Y=25건/초, worker=256×2, poll=2초, Gzip·reselection을 고정하고 Nginx join 유입 제한만 3,000건/초로 높인다.
3. **수정:** OCI Nginx에 `QUEUE_JOIN_RPS=3000`을 적용하고 설정 검증을 통과했다. 부하 발생기에도 로컬 TCP 연결 상태, FD 한도, K6 프로세스·메모리 표본을 추가했다.
4. **결과:** [실행 보고서](../../k6/results/20261202T105736.964460KST_musical-high_target-vu-3000_reselection_run-01/report.md), [OCI 표본](../../k6/results/20261202T105736.964460KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run12-sampler.jsonl), [Nginx 원본 로그](../../k6/results/20261202T105736.964460KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run12-nginx.log), [실제 설정](../../k6/results/20261202T105736.964460KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run12-nginx-effective-config.txt), [부하 발생기 표본](../../k6/results/20261202T105736.964460KST_musical-high_target-vu-3000_reselection_run-01/load-generator-observations.json). admission은 2,942/3,000, queue join transport 오류는 58건(reset 11, dial timeout 10, request timeout 37)으로 검증 실패다. 별도 HTTP 실패 18건은 좌석 충돌 `409`다. Nginx join request p95는 535ms로 줄었지만 upstream header p95는 477ms로 높아졌고, Nginx access log에 없는 실패 ID가 48건이다. 실패 ID 9건은 K6가 reset을 기록했으나 Nginx/upstream은 200을 완료했고, 1건은 Nginx 499다. 두 queue upstream의 join 수는 1,477/1,476으로 균등했다. 순간 표본에서 queue1은 active 91, pending 129, listener backlog 135, CPU 최대 85%; queue2는 active 56, pending/backlog 0, CPU 최대 77%였다. 두 풀 모두 worker 상한 256에는 도달하지 않았다. Nginx listen queue는 0, host TCP drop/overflow도 증가하지 않았다. 로컬 K6는 target TCP 연결 최대 2,989개, `SYN_SENT` 최대 11개, FD soft limit 1,048,575를 기록했지만, 이것만으로 클라이언트 또는 특정 네트워크 구간이 원인이라고 확정할 수 없다. 높은 join 유입이 Nginx shaping 지연은 낮추고 queue 처리 압력은 올렸지만, 남은 연결 timeout의 정확한 hop은 미확정이다.

**다음 조치:** worker=256×2, X=200, Redis Y=25, VU=3,000, poll=2초를 유지하고 Nginx join 제한만 3,000→1,000건/초로 낮춘다. 요청 시작 burst를 그대로 두고 제한의 중간값에서 queue 응답 지연과 실패가 어떻게 달라지는지 TCP 헤더 표본과 함께 확인한다. worker 증설은 풀 포화가 관측될 때만 별도 비교한다.

### Loop 13–16: Y=25 반복 및 시작 간격 조정

1. **문제:** Loop 12까지 남은 queue join 전송 오류가 worker 부족인지, 부하 발생기와 OCI 사이의 연결 문제인지 반복 측정으로 구분할 필요가 있었다.
2. **해결 계획:** X=200, Y=25, queue worker 256×2, Nginx join 유입 1,000건/초를 유지해 같은 3,000 VU를 반복한다. Loop 16에서만 join 시작에 3초 jitter를 더한다.
3. **수정:** Loop 13–15는 같은 조건을 반복했고, Loop 16은 시작 간격만 3초 분산했다.
4. **결과:** 네 실행 모두 Journey 집계 검증에 실패했다. Y=25에서 보인 queue 전송 실패는 각각 40, 42, 7, 7건이다. 기록된 Journey 수는 각각 2,960, 2,958, 2,993, 2,993건이다. 반복과 3초 jitter만으로 실패가 없어지지 않았다.

| Loop | Journey 수 | queue 전송 실패 | 변경 | 원본 |
|---:|---:|---:|---|---|
| 13 | 2,960 | 40 | 기준 반복 | [보고서](../../k6/results/20261202T111610.344690KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [Nginx 로그](../../k6/results/20261202T111610.344690KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run13-nginx.log) |
| 14 | 2,958 | 42 | 기준 반복 | [보고서](../../k6/results/20261202T112821.229900KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [Nginx 로그](../../k6/results/20261202T112821.229900KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run14-nginx.log) |
| 15 | 2,993 | 7 | 기준 반복 | [보고서](../../k6/results/20261202T113503.254634KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [Nginx 로그](../../k6/results/20261202T113503.254634KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run15-nginx.log) |
| 16 | 2,993 | 7 | join 시작 3초 jitter | [보고서](../../k6/results/20261202T114309.956163KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [Nginx 로그](../../k6/results/20261202T114309.956163KST_musical-high_target-vu-3000_reselection_run-01/imticket-loop-run16-nginx.log) |

### Loop 17–19: SSH 터널 부하 경로 제외

1. **문제:** SSH `-L` 터널을 통해 3,000개 부하를 전달한 진단에서 실패가 컸고, 앱 처리량 결과와 터널 용량을 분리할 수 없었다.
2. **해결 계획:** 터널 경유 실행은 OCI 앱의 용량 결과로 사용하지 않고, 부하 요청은 공개 주소로 직접 보내도록 되돌린다.
3. **수정:** Loop 20부터 k6는 `http://168.107.28.124:8080`에 직접 연결하고, SSH 터널은 비공개 Prometheus 조회에만 사용한다.
4. **결과:** Loop 17은 SSH 채널/파일 디스크립터 한계 부근에서 약 1,017 Journey 후 실패했다. Loop 18은 733명만 admission되고 2,267건이 실패했으며, Loop 19는 3,000건 모두 터널 연결 실패로 끝났다. 이 세 실행은 앱 용량 측정에서 제외한다. Loop 18·19 Prometheus 조회는 사후 복구했지만 시간 구간 내 표본이 드물어 용량 판정에 쓰지 않는다.

- Loop 17: [보고서](../../k6/results/20261202T125703.367285KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [Nginx 로그](../../k6/results/20261202T125703.367285KST_musical-high_target-vu-3000_reselection_run-01/imticket-run17-nginx-join.log)
- Loop 18: [보고서](../../k6/results/20261202T130559.645272KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [복구된 Prometheus 상태](../../k6/results/20261202T130559.645272KST_musical-high_target-vu-3000_reselection_run-01/prometheus/collection-status.json)
- Loop 19: [보고서](../../k6/results/20261202T131025.374399KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [복구된 Prometheus 상태](../../k6/results/20261202T131025.374399KST_musical-high_target-vu-3000_reselection_run-01/prometheus/collection-status.json)

### Loop 20: 공개 주소로 직접 연결, Y=25

1. **문제:** 터널 부하 결과는 앱 용량을 판정하지 못했다.
2. **해결 계획:** 같은 3,000 VU, X=200, Y=25 조건에서 공개 주소로 직접 부하를 보낸다.
3. **수정:** k6 target을 `http://168.107.28.124:8080`으로 설정하고 Prometheus 조회 터널만 따로 썼다.
4. **결과:** 3,000회 중 2,993 Journey가 시작됐고, queue join `dial: i/o timeout` 7건이 발생해 검증은 실패했다. 실패 ID는 Nginx access log에 없어 앱·queue handler까지 도달하지 않은 요청이다. 측정 표본에서 queue worker 포화와 OCI listen/drop 증가는 없었다. [보고서](../../k6/results/20261202T131821.755561KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [OCI 표본](../../k6/results/20261202T131821.755561KST_musical-high_target-vu-3000_reselection_run-01/oci-sampler.jsonl) · [Nginx 로그](../../k6/results/20261202T131821.755561KST_musical-high_target-vu-3000_reselection_run-01/nginx-join.log)

### Loop 21: 대기열 admission Y=50

1. **문제:** Y=25 반복에서 소수의 공개 TCP dial timeout이 남았다.
2. **해결 계획:** X=200을 유지하고 admission Y만 50건/초로 올린다.
3. **수정:** Nginx 좌석 조회 제한과 Redis admission을 Y=50으로 적용했다.
4. **결과:** 2,997/3,000 Journey가 시작되어 3건의 queue join dial timeout 때문에 검증에 실패했다. queue 대기시간 p50은 약 33.4초였다. Seat Map client p95는 2.89초였으나 앱 histogram의 최고 p95는 473ms였다. 지연 중 상당 부분이 Nginx limit 대기일 가능성이 있지만, 당시 Seat Map access log에 request/upstream timing이 없어 각 요청의 대기 구간을 분해하지 못했다. 따라서 Y=50은 완전 통과 기준이 아니라 비교용 하한 후보로 남긴다. [보고서](../../k6/results/20261202T132622.164126KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [OCI 표본](../../k6/results/20261202T132622.164126KST_musical-high_target-vu-3000_reselection_run-01/oci-sampler.jsonl) · [Nginx join 로그](../../k6/results/20261202T132622.164126KST_musical-high_target-vu-3000_reselection_run-01/nginx-join.log)

### Loop 22: admission Y=75

1. **문제:** Y=50에서는 앱 처리 병목과 Nginx 제한 대기 시간을 분리하기 어려웠다.
2. **해결 계획:** X=200을 유지하고 Y만 75건/초로 올려 앱·DB·queue 표본을 비교한다.
3. **수정:** Redis admission 및 Nginx 좌석 조회 제한을 75건/초로 적용했다. queue는 HTTP worker 256개씩 두 인스턴스를 사용했다.
4. **결과:** 2,995/3,000 Journey가 시작됐고 queue join dial timeout 5건으로 검증은 실패했다. Redis admission 실효 속도는 평균 약 52.9건/초로 설정값 75건/초보다 낮았다. Hikari pool은 30/30까지 사용되고 pending은 114까지 올랐으며 acquire 대기 gauge 최대는 2.849초였다. Tomcat busy는 149/200, 앱 CPU 최대 157.5%, MySQL CPU 최대 93.5%였다. Queue worker 사용량은 각 인스턴스 93/256 이하로 전체 worker 포화가 아니었다. [보고서](../../k6/results/20261202T133555.156295KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [OCI 표본](../../k6/results/20261202T133555.156295KST_musical-high_target-vu-3000_reselection_run-01/oci-sampler.jsonl) · [Nginx join 로그](../../k6/results/20261202T133555.156295KST_musical-high_target-vu-3000_reselection_run-01/nginx-join.log)

### Loop 23: Y=75 재현 및 SQL 실행 시간 대조

1. **문제:** Loop 22에서 Hikari 대기가 관측됐지만 좌석 조회 SQL 자체가 느린 것인지 확인할 필요가 있었다.
2. **해결 계획:** X=200, Y=75, 3,000 VU를 그대로 반복하면서 Performance Schema digest를 테스트 전후 비교한다.
3. **수정:** 같은 Y=75 설정을 확인하고, Performance Schema 요약을 전후 저장했다. OCI 표본·Nginx 로그·실효 설정도 함께 보존했다.
4. **결과:** 2,983/3,000 Journey가 시작되어 17건의 queue join dial timeout으로 검증 실패했다. Hikari는 30/30, pending 최대 115, acquire gauge 최대 2.229초였다. 30초 평균 acquire 시간은 측정 구간 p50 약 156ms, 최대 193ms였고 usage 시간은 p50 약 69.6ms, 최대 226.8ms였다. Tomcat busy 최대 154/200, 앱 CPU 157.1%, MySQL CPU 112.7%였다. Queue worker는 두 인스턴스 합산 최대 160/512 수준이었고 한쪽에서만 짧은 listener backlog가 관측돼 전체 worker 증설 근거가 되지 않았다.

   Performance Schema에는 좌석 조회 SQL 3,570회, 평균 3.04ms, 누적 10.85초가 기록됐다. 최대 실행시간은 전후 비교에서 증가하지 않았고 48.7ms였다. 이 요약은 fixture 준비·정리와 배경 쿼리도 포함하므로 테스트 구간만의 순수 카운터는 아니지만, 초 단위 Seat Map 지연을 SQL 한 문장의 실행시간으로 설명하지는 못한다. 따라서 Y=75에서 더 강한 앱 병목 증거는 느린 좌석 SQL보다 Hikari pool 대기다. [보고서](../../k6/results/20261202T134427.886542KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [Performance Schema 전후 차이](../../k6/results/20261202T134427.886542KST_musical-high_target-vu-3000_reselection_run-01/mysql-performance-schema-delta.json) · [OCI 표본](../../k6/results/20261202T134427.886542KST_musical-high_target-vu-3000_reselection_run-01/oci-sampler.jsonl) · [Nginx join 로그](../../k6/results/20261202T134427.886542KST_musical-high_target-vu-3000_reselection_run-01/nginx-join.log)

### 공개 TCP 연결 진단

Y=75 반복에서 queue join dial timeout이 Nginx 로그에 나타나지 않아, HTTP 요청을 보내지 않는 TCP 연결 대조를 별도로 했다. 로컬에서 OCI 공개 주소 8080에 3,000개 연결을 시도한 결과 2,990개가 연결됐고 10개가 timeout됐다. OCI 공개 NIC 캡처에서는 SYN 2,992개, SYN-ACK 2,992개, 최종 ACK 2,990개가 관측되어 정상 handshake 수와 클라이언트 성공 수가 일치했다. ListenOverflows, TCPBacklogDrop, TCPRcvQDrop은 증가하지 않았다. 실패는 Nginx HTTP access log 이전의 공개 TCP handshake 구간에서 발생했으며, 어느 ISP/router hop인지까지는 식별할 수 없다. [진단 JSON](../../k6/results/20261202T134427.886542KST_musical-high_target-vu-3000_reselection_run-01/public-tcp-connect-diagnostic.json) · [재현 스크립트](../../k6/results/20261202T134427.886542KST_musical-high_target-vu-3000_reselection_run-01/public-tcp-connect-control.py)

## 핫스팟 재검증 및 X permit 적용 확인

### Wi-Fi / 초기 핫스팟 실행

- Wi-Fi 실행은 3,000 VU 중 예매 여정 1,802건이 시작되고 시스템 timeout 80건이 발생했다. Prometheus 최종 수집도 timeout됐다. 부하 발생기에서 OCI까지의 연결 문제가 해결되지 않은 상태였으므로 앱 용량 결과로 쓰지 않는다. [Run26 보고서](../../k6/results/20261202T160943.508886KST_musical-high_target-vu-3000_reselection_run-01/report.md)
- 핫스팟으로 바꾼 Run27은 2,997/3,000 queue admission, Prometheus 수집 성공이었다. 실패한 join 3건은 Nginx 기록에 없었다. Performance Schema에서 좌석 목록 SQL 평균 2.584ms, `FOR UPDATE` SQL 평균 4.232ms를 확인했고, 느린 SQL 하나로 초 단위 지연을 설명하지 못했다. [Run27 보고서](../../k6/results/20261202T161954.321301KST_musical-high_target-vu-3000_reselection_run-01/report.md)
- Run28은 핫스팟에서 3,000/3,000 여정을 완료하고 검증을 통과했다. 사후 실효 설정 확인에서 Nginx `QUEUE_AUTH_DIRECTIVE`가 비어 있어 Redis active permit을 예매 API에서 검증하지 않는 구성을 발견했다. 따라서 Run28은 클라이언트가 대기열 절차를 따른 Y=75 결과이며, 서버가 X=200 permit을 강제하는 조합의 최종 기준으로 사용하지 않는다. [Run28 보고서](../../k6/results/20261202T163042.366251KST_musical-high_target-vu-3000_reselection_run-01/report.md)

### OCI 적용 보완과 Y 단계별 결과

OCI `/home/ubuntu/Imticket-v2`에 있던 Nginx 템플릿에는 내부 `/_queue/validate` 경로가 있었지만, 실행 환경 변수 `QUEUE_AUTH_DIRECTIVE`가 비어 있었다. `/home/ubuntu/.config/imticket-admission.env`(디렉터리 0700, 파일 0600)를 만들어 기존 JWT 및 queue 값을 보존하고 `QUEUE_AUTH_DIRECTIVE="auth_request /_queue/validate;"`를 설정했다. queue 두 인스턴스와 Nginx만 재생성했으며, Nginx 설정 검사와 queue health check를 통과했다. 앱·MySQL은 재시작하지 않았다. 이 설정은 OCI에만 저장했고 저장소의 앱 코드는 바꾸지 않았다.

사전 fixture DB 확인은 `K6_SSH_TARGET=imticket`, Prometheus는 `K6_PROMETHEUS_SSH_PORT=9090`으로 연결한다. 3,000개 preissued token이 만료된 경우 기존 테스트 계정으로 새 토큰을 발급하고 전체 실행·정리 시간보다 긴 유효기간을 확인한 뒤 측정한다.

Run29는 X 검증 적용 뒤 2,999/3,000에 그쳤다. 실패 ID `k6-56-0-join-0`은 Nginx access log에 없었고, 기록된 join은 모두 upstream 200이었다. 최초 실행에서는 터널 변수가 빠져 Prometheus가 `not-configured`였지만, 테스트 시간 범위의 152개 query를 SSH 터널로 사후 복구했다. 동일 Y=75를 다시 실행해 이 누락을 고친 뒤 유효 기준을 확보했다. [Run29 보고서](../../k6/results/20261202T165317.872674KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [복구된 Prometheus 상태](../../k6/results/20261202T165317.872674KST_musical-high_target-vu-3000_reselection_run-01/prometheus/collection-status.json)

Run30은 X=200, Y=75, 3,000 VU, join 시작 jitter 30초, Reselection, Gzip, worker 256×2를 유지한 채 queue permit 검증을 켜고 실행했다. **3,000/3,000 admission 및 여정 완료, 시스템 실패 0, dropped iteration 0, Prometheus 37개 query 수집 성공으로 검증을 통과했다.** 예매 918건, 매진 종료 2,082건, 좌석 충돌 후 재선택 497건은 정상 업무 결과다. [Run30 보고서](../../k6/results/20261202T170309.979221KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [Prometheus 상태](../../k6/results/20261202T170309.979221KST_musical-high_target-vu-3000_reselection_run-01/prometheus/collection-status.json)

Run30의 Hikari pool 최대치는 30, active 최대 28, pending 최대 25였고 timeout은 0이었다. acquire 평균은 27.874ms, usage 평균은 36.159ms, usage 최대 gauge는 672ms였다. usage 지표는 기본 query plan에서 빠져 있어 동일 측정 구간의 Prometheus 원자료를 별도 수집했다. 이 결과는 Y=75에서 순간적인 pool 대기가 있지만 연결 timeout이나 지속 포화는 없었다는 뜻이다. [Hikari query](../../k6/results/20261202T170309.979221KST_musical-high_target-vu-3000_reselection_run-01/prometheus/hikari.json) · [usage 보완 query](../../k6/results/20261202T170309.979221KST_musical-high_target-vu-3000_reselection_run-01/prometheus/hikari-usage-manual.json)

Run31은 Y=100, X=200에서 2,999/3,000 여정이 시작됐다. 한 건은 client dial timeout으로 Nginx join 기록 전에 실패했고, Prometheus는 수집됐다. 이 실행은 전체 3,000명 검증에는 실패했지만 DB 구간에는 거의 전체 부하가 들어갔으므로 같은 설정의 원인 진단 자료로 사용한다. Hikari active는 30/30, pending 최대 97, acquire 최대 1.851초, timeout 0이었다.

Run31의 Performance Schema 전후 차이에서는 좌석 목록 조회가 3,620회, 평균 3.101ms였다. 반면 선택 좌석 FOR UPDATE는 1,536회, 평균 6.359ms였고 SUM_LOCK_TIME은 8.442초(호출당 평균 5.497ms)였다. 한 번의 현재 lock-wait 표본도 확인됐다. seat-map 조회 SQL이 느린 것이 아니라, 예약 생성 중 좌석 행 잠금을 기다리는 시간이 Hikari 커넥션을 붙잡고 뒤 요청의 pool 대기를 키우는 경로가 확인됐다. [DB 진단 요약](../../k6/results/20261202T171613.386981KST_musical-high_target-vu-3000_reselection_run-01/mysql-performance-schema-y100-summary.json)

코드에서도 ReservationCreationService.create 트랜잭션 안에서 멱등성 행과 선택 좌석을 잠그고 예약 및 좌석 상태를 기록한 뒤 커밋한다. 좌석은 SeatRepository.findByPerformanceTimeIdAndIdsForUpdate의 PESSIMISTIC_WRITE로 잠근다. 따라서 잠금 대기는 트랜잭션과 Hikari 커넥션 점유 시간에 직접 포함된다. [ReservationCreationService.java](../../src/main/java/org/example/ticket/reservation/service/ReservationCreationService.java:33) · [SeatRepository.java](../../src/main/java/org/example/ticket/seat/repository/SeatRepository.java:13)

핫스팟 전환 후 같은 Y=100 조건으로 실행한 Run32는 **3,000/3,000 admission 및 여정 완료, transport error 0, system failure 0, dropped iteration 0, Prometheus 검증 통과**로 전체 검증을 통과했다. 예매 911건, 매진 종료 2,089건, 좌석 충돌 후 재선택 556건이었고 전 좌석 판매 및 중복 판매 없음도 DB에서 확인했다. 연결 오류는 이번 실행에서 재현되지 않았다. 단, 이것만으로 직전 1건 timeout의 발생 원인을 단정하지는 않는다. [Run32 보고서](../../k6/results/20261202T172152.536710KST_musical-high_target-vu-3000_reselection_run-01/report.md) · [Prometheus 상태](../../k6/results/20261202T172152.536710KST_musical-high_target-vu-3000_reselection_run-01/prometheus/collection-status.json)

Run32 Hikari는 max 30, active peak 30, pending peak 27, timeout 0이었다. 측정 구간 acquire 평균은 약 23.97ms, usage 평균은 약 33.35ms, acquire 최대 gauge는 770ms였다. usage 지표는 기본 query plan에 없어서 동일 측정 구간을 Prometheus에서 별도 조회해 보완했다. 이전 Run31에서는 pending peak 97과 acquire 최대 1.851초까지 올라갔다. Y=100에서 모든 실행이 같은 pool 대기 수준을 보인 것은 아니지만, 최대 30개 커넥션 포화와 대기는 반복 관측됐다. [Run32 Hikari 보완 query](../../k6/results/20261202T172152.536710KST_musical-high_target-vu-3000_reselection_run-01/prometheus/hikari-usage-manual.json)

Run31 OCI 표본에서는 앱 CPU 최대 163.1%, MySQL 118.1%, Nginx 62.7%, queue 두 인스턴스 39.4%·48.1%였다. queue handler는 각각 41/256, 44/256까지 사용했고 listener 대기열은 최대 3·0이었다. Host ListenOverflows, TCPBacklogDrop, TCPRcvQDrop 변화는 0이었다. 따라서 해당 실행의 큰 Hikari pending을 queue worker나 서버 listen backlog로 설명할 근거는 없다. [OCI 표본](../../k6/results/20261202T171613.386981KST_musical-high_target-vu-3000_reselection_run-01/imticket-y100-oci.jsonl)

Run33은 핫스팟에서 Y=100, X=200을 유지하고 DB/OCI 샘플러를 함께 켠 재검증이다. **3,000/3,000 여정 완료, transport error 0, system failure 0, dropped iteration 0, Prometheus 수집 및 전체 검증 통과**였다. Hikari active peak 30/30, pending peak 76, acquire 평균 77.633ms, usage 평균 43.381ms, acquire 최대 1.435초였고 timeout은 0이었다.

Run33의 Performance Schema에서 seat-map 조회는 3,592회 평균 2.973ms였다. 선택 좌석 FOR UPDATE는 1,505회 평균 4.133ms였지만, 총 6.220초 중 5.080초가 lock time이었다. 현재 lock-wait 표본 6개가 두 시점에서 잡혔고, 대기 중인 statement들은 모두 선택 좌석 FOR UPDATE였다. 좌석 목록 SQL이 빠른데도 Hikari pending이 생긴 이유가 실제 좌석 row-lock 경합과 트랜잭션 커넥션 점유라는 점을 같은 실행에서 확인했다. [Run33 DB 진단 요약](../../k6/results/20261202T173701.765323KST_musical-high_target-vu-3000_reselection_run-01/mysql-performance-schema-y100-summary.json) · [Run33 Hikari usage query](../../k6/results/20261202T173701.765323KST_musical-high_target-vu-3000_reselection_run-01/prometheus/hikari-usage-manual.json)

Run33 OCI 표본 36개 모두 정상 수집됐다. 앱 CPU 최대 180.0%, MySQL 118.4%, Nginx 56.6%, queue 두 인스턴스 37.6%·41.0%였다. queue handler peak는 74/256·37/256, listen queue peak는 29·0이었고, host ListenOverflows·ListenDrops·SyncookiesSent·TCPBacklogDrop·TCPRcvQDrop 변화는 모두 0이었다. 첫 queue 인스턴스에 짧은 accept queue가 있었지만 worker 포화나 연결 drop으로 이어지지는 않았다. [Run33 OCI 표본](../../k6/results/20261202T173701.765323KST_musical-high_target-vu-3000_reselection_run-01/imticket-y100-oci.jsonl)

이전 TCP 캡처 집계는 -i any에 포함된 Docker bridge 중복 패킷을 재전송으로 잘못 셌다. 공개 NIC(ifindex 2)만 다시 세면 Run30은 client SYN 3,057개(고유 tuple·sequence 3,013개), SYN-ACK 3,055개(고유 3,013개), 반복 SYN 44개, RST 7개다. 캡처에는 마지막 ACK가 포함되지 않아 완전한 3-way handshake 수는 판정할 수 없다. Host backlog/drop 카운터는 증가하지 않았다. 그러므로 기존의 “재전송 194개” 및 handshake 완료 단정은 이 문서에서 정정한다. [Run30 TCP header capture](../../k6/results/20261202T170309.979221KST_musical-high_target-vu-3000_reselection_run-01/imticket-y75-authenticated-handshake.pcap)

핫스팟 전환 뒤 Y=200으로 재실행한 Run36은 **3,000/3,000 admission 및 여정 완료, transport error 0, system failure 0, dropped iteration 0, Prometheus 수집 및 전체 검증 통과**였다. 예매 929건, 매진 종료 2,071건, 1,500석 전부 판매, 중복 판매 0이었다. HTTP p95는 628ms, queue 대기 p50은 23.09초였다. [Run36 보고서](../../k6/results/20261202T180329.872825KST_musical-high_target-vu-3000_reselection_run-01/report.md)

Run36 Hikari는 active 30/30, pending 최대 83, acquire 평균 55.86ms, 최대 1.470초, timeout 0이었다. Performance Schema에서 좌석 목록 SQL 5,483회 평균 2.191ms, 선택 좌석 FOR UPDATE 2,663회 평균 2.741ms·평균 lock time 2.037ms였다. 같은 구간 OCI 표본에서 queue handler는 42/256·81/256, host TCP drop·overflow 변화는 0이었다. [Run36 DB 요약](../../k6/results/20261202T180329.872825KST_musical-high_target-vu-3000_reselection_run-01/mysql-performance-schema-y200-summary.json) · [Run36 OCI 표본](../../k6/results/20261202T180329.872825KST_musical-high_target-vu-3000_reselection_run-01/imticket-y200-oci.jsonl)

Run36 공개 NIC 캡처에서 3,002개 연결 모두 3-way handshake를 완료했다. 일부 SYN 재전송(90개)과 추가 SYN-ACK(61개)은 있었지만, 완료되지 않은 handshake는 0개였고 server listen/drop 카운터 변화와 k6 transport error도 0이었다. 핫스팟 전환 뒤 연결 timeout은 재현되지 않았다. [Run36 TCP 요약](../../k6/results/20261202T180329.872825KST_musical-high_target-vu-3000_reselection_run-01/tcp-handshake-y200-summary.json)

다음 Y=300 Run37도 **3,000/3,000 admission 및 여정 완료, transport error 0, system failure 0, dropped iteration 0, Prometheus 검증 통과**였다. 예매 923건, 매진 종료 2,077건, 1,500석 전부 판매 및 중복 판매 0이었다. HTTP p95는 583ms, Seat Map p95 702ms, queue 대기 p50 15.16초였다. [Run37 보고서](../../k6/results/20261202T182536.911340KST_musical-high_target-vu-3000_reselection_run-01/report.md)

Run37은 Redis ZSET을 직접 읽어 X=200 활성 permit이 실제 200까지 찬 것을 확인했다. 대기 인원 표본은 최대 1,604명이었고, 최근 1초 admission 표본 최대는 215명으로 설정한 Y=300에는 못 미쳤다. Seat Map 요청도 약 81.7건/초로 Nginx의 300건/초 제한에 닿지 않았다. [Run37 Redis ZSET 요약](../../k6/results/20261202T182536.911340KST_musical-high_target-vu-3000_reselection_run-01/redis-zset-y300-summary.json)

Run37 Hikari는 active 30/30, pending 최대 81, acquire 평균 72.65ms, 최대 1.587초, timeout 0이었다. Performance Schema에서 좌석 목록 SQL 5,390회 평균 2.419ms인 반면 선택 좌석 FOR UPDATE 2,589회는 평균 5.689ms였고 평균 lock time은 4.952ms(쿼리 시간의 약 87%)였다. 현재 lock-wait 표본도 5개 시점에서 8건 잡혔다. 선택 좌석 잠금 경합이 Hikari 대기를 만드는 원인이 Run37에서도 재현됐다. [Run37 DB 요약](../../k6/results/20261202T182536.911340KST_musical-high_target-vu-3000_reselection_run-01/mysql-performance-schema-y300-summary.json)

Run37 OCI 표본에서 queue handler peak는 55/256·41/256, listener queue와 pending connection peak는 0이었다. 앱 CPU 최대 168.8%, MySQL 118.0%였고 host/Nginx TCP drop·overflow는 없었다. 공개 NIC에서는 3,001개 handshake가 모두 완료됐으며 retransmission과 커널 capture drop은 0이었다. 핫스팟 전환 뒤 이전 dial timeout은 두 번의 전체 실행에서 재현되지 않았다. 실패 당시 패킷이 없어 최초 timeout의 손실 지점을 특정할 수는 없지만, 현재 연결 경로는 전체 부하를 전달하고 있다. [Run37 OCI 표본](../../k6/results/20261202T182536.911340KST_musical-high_target-vu-3000_reselection_run-01/imticket-y300-oci.jsonl) · [Run37 TCP 요약](../../k6/results/20261202T182536.911340KST_musical-high_target-vu-3000_reselection_run-01/tcp-handshake-y300-summary.json)

Run37의 부하 발생기는 8개 논리 CPU 중 최대 약 7.2개를 사용했지만 3,000 VU를 전부 실행했고 dropped iteration은 없었다. 더 높은 Y로 절대 처리량 한계를 주장하지 않는다. 이미 X=200 permit 포화와 그 아래의 DB row-lock/Hikari 대기가 확인됐으므로 현재 실험은 원인을 찾는 목표를 달성했다. Y=300을 운영 안전값으로 확정한 것은 아니다.

### 선택 좌석 락 대기: `NOWAIT`와 일반 `FOR UPDATE`

Run37에서 선택 좌석 row-lock 대기와 Hikari 대기가 함께 관측되어, 선점 쿼리를 `NOWAIT`로 실행하는 0ms 조건을 진단했다. Run03의 `NOWAIT` 실행은 3,000개 Journey 전부가 정상 종료됐고, 이후 코드를 기존 설정으로 복구했다. Run04는 앱 재시작 직후 실행되어 Hikari 획득 타임아웃 76건이 발생했으므로 대조군에서 제외했다. 앱이 부하를 받은 뒤 실행한 Run05의 일반 `FOR UPDATE` 실행도 3,000개 Journey를 모두 정상 종료했다.

두 유효 실행은 3,000 VU, X=200, Y=300, Gzip, Reselection, 1,500석, 동일 random seed로 진행했다. 실행별 Journey 시작 분산은 Run03 44.58초, Run05 53.17초로 달랐다. 따라서 전체 응답 p95 차이를 락 설정 하나의 효과로 단정하지 않고, 락·풀 지표를 중심으로 비교한다.

| 측정 항목 | `NOWAIT` Run03 | 일반 `FOR UPDATE` Run05 |
|---|---:|---:|
| Journey 완료 / 시스템 실패 / dropped | 3,000 / 0 / 0 | 3,000 / 0 / 0 |
| 예매 완료 / 매진 종료 / 좌석 충돌 재선택 | 909 / 2,091 / 710 | 947 / 2,053 / 650 |
| 선택 좌석 락 쿼리 호출 수 | 1,619 | 1,597 |
| 선택 좌석 락 쿼리 평균 실행 시간 | 0.571 ms | 6.525 ms |
| 선택 좌석 락 대기 평균 | 0.0015 ms | 6.053 ms |
| Hikari active 최대 / pending 최대 | 30 / 144 | 30 / 107 |
| Hikari 획득 평균 / 사용 평균 | 185.3 / 64.3 ms | 185.6 / 69.8 ms |
| 실행 중 Hikari timeout 증가 | 0 | 0 |
| 전체 HTTP p95 / Seat Map p95 | 838 / 1,100 ms | 954 / 1,180 ms |

Performance Schema의 쿼리 평균은 실행 전후 누적 digest 차이로 계산했다. Hikari 획득·사용 평균은 Prometheus의 5초 scrape counter 차이로 계산한 근사값이다. Run05의 Hikari timeout 누적값은 이전 Run04에서 남은 76이었지만 실행 전후 증가량은 0이었다.

**Timeout 설정 정정:** Run05는 코드에 `jakarta.persistence.lock.timeout=3000`이 적혀 있었지만, 이를 실제 3초 대조군으로 부르면 안 된다. OCI는 MySQL 8.4.13이고, `performance_schema.variables_by_thread`에서 앱 Hikari 세션 5개 모두 `innodb_lock_wait_timeout=50`을 확인했다. 사용 중인 Hibernate 6.6.11 MySQL dialect는 positive lock timeout을 지원하지 않으며, 실제 SQL도 `FOR UPDATE`로 실행됐다. 따라서 Run05와 Run37의 일반 `FOR UPDATE`는 MySQL 세션 기본값 50초를 따른 것으로 판단한다. `NOWAIT`는 SQL에 실제 `NOWAIT`가 붙어 대기하지 않았다. Hikari `connectionTimeout=3000ms`는 커넥션을 풀에서 기다리는 시간이며, InnoDB 행 락 대기와 별개다. 앞서 3초 행 락 제한이라고 설명한 내용은 정정한다.

OCI `SHOW INDEX FROM seat`로 실제 인덱스를 확인했다. `PRIMARY(id)`, `uk_seat_performance_position(performance_time_id, seat_section, seat_row, seat_number)`, `idx_seat_performance_status(performance_time_id, seat_status)`가 있다. Run05 fixture 정리 후 실행한 읽기 전용 `EXPLAIN`은 좌석 목록에 `uk_seat_performance_position`을 사용하고 `ORDER BY id`에 filesort를 표시했다. 다만 그 시점에는 테스트 좌석이 정리되어 테이블 cardinality가 0이었으므로, 이 계획의 추정 행 수는 부하 시 계획을 대표하지 않는다. 현재 부하 중 Performance Schema에서 좌석 목록 SQL은 평균 2.419ms였고 선택 좌석 락 대기가 평균 4.952ms였으므로, 인덱스를 추측으로 추가하지 않는다. 필요하면 fixture가 채워진 상태에서 `EXPLAIN ANALYZE`로 정렬 비용을 확인한 뒤 판단한다.

`NOWAIT`는 선택 좌석 락 대기를 사실상 없앴지만 Hikari 커넥션 획득 대기는 줄이지 못했다. 두 실행의 Hikari 획득 평균은 약 185ms로 같았고, 0ms 실행에서 pending peak가 더 높았다. 즉, 락 대기는 실제 원인 경로의 일부지만 이를 0ms로 바꾸는 것만으로 Hikari 풀 경합이 해소되지는 않았다. 두 실행 모두 Hikari timeout 없이 3,000개 Journey를 마쳤으므로, 현재 조건의 풀 대기는 관측된 지연이며 요청 실패를 만든 병목은 아니다.

0ms 실행에서 HTTP p95가 더 낮았지만 시작 분산과 fixture 실행이 달라 이를 개선 효과로 판정하지 않는다. 실제 3초 행 락 timeout을 적용하기 위해 Hikari 연결 초기화 SQL을 추가하고 작동하지 않는 positive JPA timeout 힌트를 제거했다. OCI 앱 세션 5개 모두 `innodb_lock_wait_timeout=3`인 것을 확인했다. 적용 직후 실행한 Run06은 Hikari 획득 timeout 88건이 발생해 기준 비교에서 제외했다. 앱이 부하를 받아 준비된 뒤 실행한 Run07은 같은 조건의 유효한 기준 실행이다. [Run03 보고서](../../k6/results/20261202T224755.964328KST_musical-high_target-vu-3000_reselection_run-03/report.md) · [Run05 보고서](../../k6/results/20261202T233113.217479KST_musical-high_target-vu-3000_reselection_run-05/report.md) · [Run05 OCI 표본](../../k6/results/20261202T233113.217479KST_musical-high_target-vu-3000_reselection_run-05/imticket-locknowait-oci.jsonl)

### 다음 개선 실험: 좌석 상태 조건부 갱신

**문제:** 선택 좌석 `SELECT ... FOR UPDATE`에서 락 대기가 쿼리 시간의 대부분을 차지했다. `NOWAIT`는 이 쿼리 대기를 없앴지만 Hikari 획득 대기는 약 185ms로 그대로 남았다.

**가설:** 좌석 정보를 일반 조회한 뒤, `seat_status = AVAILABLE` 조건을 포함한 단일 `UPDATE`로 선점하면 별도의 pessimistic read-lock 왕복을 없애고 락 점유 구간을 줄일 수 있다. `UPDATE`도 InnoDB 행 락을 사용하므로 대기 자체가 없어질 거라고 가정하지 않고 측정한다. 여러 좌석 요청에서 갱신된 행 수가 요청한 좌석 수보다 적으면 예외로 전체 트랜잭션을 롤백해 부분 예매를 막는다. `@Version`도 갱신해 후속 JPA 업데이트의 버전 일관성을 유지한다.

**순서와 고정 조건:** 먼저 앱 Hikari 세션의 `innodb_lock_wait_timeout`을 3초로 설정하고, 다른 좌석 선점 로직은 그대로 둔 3,000 VU 대조군을 실행한다. 그 결과를 기준으로 X=200, Y=300, Reselection, Gzip, 1,500석을 고정한 뒤 예약 선점 방식만 바꾼다. **판정:** 3,000 Journey의 terminal accounting과 무결성을 통과한 상태에서 선택 좌석 lock time, Hikari usage/acquire/pending, API p95와 예약 처리량을 비교한다. 개선이 없거나 예매 무결성이 깨지면 새 방식을 유지하지 않는다.

#### Timeout 설정 보정 — 성능 비교 전제

기존 `jakarta.persistence.lock.timeout=3000`은 Hibernate MySQL dialect에서 실제 행 락 timeout을 설정하지 않았다. 기존 OCI Hikari 세션은 모두 MySQL 기본값 50초였다. 이를 바로잡기 위해 Hikari `connection-init-sql`에서 각 MySQL 세션에 `innodb_lock_wait_timeout=3`을 적용하고, 작동하지 않는 positive JPA lock timeout 힌트를 제거했다. H2 테스트 프로필에서는 MySQL 전용 초기화 SQL을 끈다. 이 보정만 한 기준 실행을 먼저 수행하고, OCI 앱 세션이 실제로 3초인지 확인한 뒤 조건부 갱신 비교로 넘어간다.

이 보정은 OCI에 적용했고 앱 Hikari 세션 5개에서 3초 값을 확인했다. 재시작 직후의 Run06은 Hikari acquire timeout 88건 때문에 비교에서 제외했다. 이후 앱을 워밍업하고 실행한 Run07은 3,000/3,000 Journey 완료, 시스템 실패 0, dropped 0, fixture cleanup 및 Prometheus 수집 검증을 통과했다. Run07 예매는 917건, 매진 종료는 2,083건, HTTP p95는 1,543.6ms였다.

Run07의 Hikari 최대 연결은 30/30, pending peak 108, 측정 구간 acquire 평균 101.4ms였다. timeout counter는 전후 증가하지 않았다(누적 88은 이전 Run06에서 발생한 값). Performance Schema에서 선택 좌석 `FOR UPDATE`는 1,704회, 평균 쿼리 시간 4.435ms, 평균 lock time 3.922ms였다. 따라서 3초 timeout 상태에서도 요청은 정상 완료됐지만 행 락 경합과 Hikari 대기는 실제로 관측됐다. [Run06 보고서](../../k6/results/20261203T000738.152356KST_musical-high_target-vu-3000_reselection_run-06/report.md) · [Run07 보고서](../../k6/results/20261203T001203.601439KST_musical-high_target-vu-3000_reselection_run-07/report.md) · [Run07 Hikari 원자료](../../k6/results/20261203T001203.601439KST_musical-high_target-vu-3000_reselection_run-07/prometheus/hikari.json)

### 좌석 선점 개선 실험: 조건부 갱신과 원복

#### 문제와 가설

유효 기준 Run07에서 선택 좌석 `SELECT ... FOR UPDATE`는 평균 4.435ms였고 그중 InnoDB lock time은 3.922ms였다. Hikari는 30개 연결이 모두 사용됐고 pending peak 108, 평균 acquire 101.4ms였다. 따라서 확인된 문제는 좌석 조회 SQL이 아니라 예약 생성 중 좌석 행 락 경합과 그에 동반된 커넥션 대기였다. 단, Run07은 3,000 Journey를 실패 없이 끝냈으므로 이는 지연/경합이지 요청 실패를 만든 timeout 병목은 아니었다.

선택 좌석을 일반 조회한 뒤 `seat_status = AVAILABLE` 조건부 UPDATE로 선점하면 pessimistic read-lock 왕복을 줄일 수 있다는 가설을 검증했다. UPDATE 자체도 행 락을 사용하므로, 처리량·Hikari 지표·DB 락 대기·예매 무결성이 함께 나아지는지 확인해야 했다.

#### 측정 결과

| 실행 | 결과 | 선점 SQL / Hikari 결과 | 판단 |
|---|---|---|---|
| Run09: 조건부 갱신, 예약 행 삽입 전 좌석 상태 갱신 | 3,000/3,000 Journey, 시스템 실패 0, dropped 0 | 조건부 UPDATE 평균 8.609ms, lock 평균 6.817ms. Hikari acquire 평균 146.96ms, usage 71.04ms, pending peak 106 | 완료와 무결성은 통과했지만 Run07보다 DB 락·Hikari 시간이 늘어 개선으로 판정하지 않음. 전체 HTTP p95는 918ms로 낮았으나 다른 API도 함께 변해 선점 변경의 성능 이득으로 단정하지 않음. |
| Run10: 조건부 갱신을 예약 행 삽입 뒤로 이동 | 3,000회 계획 중 2,403 admission, queue system failure 602, HTTP transport timeout 664, k6 exit 99 | 서버 API 표본은 최대 0.815초, Nginx queue p95 178ms, Hikari acquire 평균 2.02ms, pending peak 8 | 앱/DB가 Run07 수준의 요청을 받지 못한 실행이다. 알고리즘 비교에서 제외하며, 더 낮은 DB 지표를 개선 근거로 사용하지 않음. |
| Run11: 같은 lock-last 순서 재실행 | 3,000/3,000 admission 및 Journey 종료, dropped 0이나 system failure 182 (`invalid-json`) | MySQL rollback/`CannotAcquireLockException` 각 182건. `SHOW ENGINE INNODB STATUS`에서 seat id 89772를 대상으로 두 트랜잭션이 S lock을 가진 채 동일 레코드 X lock을 기다리는 deadlock 확인 | 부하 집계가 완료됐어도 오류 182건이 있어 성공 실행이 아니다. lock-last 순서는 회귀로 판정. |

Run11 교착은 `ReservedSeat` FK 참조 행을 먼저 삽입한 뒤 좌석 상태 UPDATE를 수행하는 순서에서 발생한 것으로 판단한다. 두 트랜잭션의 FK 확인이 같은 좌석 레코드에 S lock을 잡고, 이후 둘 다 X lock으로 승격하려다 교착한 것으로 보인다. 이는 코드 순서와 InnoDB deadlock report에 기록된 S-lock/X-lock 대기 쌍을 결합한 원인 추론이다. 같은 실행에서 앱 로그의 `MySQLTransactionRollbackException`/`CannotAcquireLockException` 182건도 확인했다.

Run11의 캡처 파일은 잘못된 호스트 포트 필터(공개 포트 8080 대신 80)를 사용해 네트워크 결론에서 제외했다. 교착 판단은 해당 캡처에 의존하지 않고 MySQL deadlock report와 애플리케이션 예외로 확인했다.

#### 조치와 현재 배포 상태

실험용 조건부 갱신 및 lock-last 순서를 제거하고, 기준 구현인 좌석 `SELECT ... FOR UPDATE` 후 상태 변경 순서로 되돌렸다. 비효과적인 JPA timeout 힌트 제거와 MySQL 세션별 `innodb_lock_wait_timeout=3` 초기화는 유지했다. 로컬 `./gradlew test`는 통과했다. OCI 앱을 기준 구현으로 재배포한 뒤 `/actuator/health`가 UP이고, Hikari MySQL 세션 5개 모두 lock timeout 3초인 것을 확인했다.

따라서 이번 개선 시도는 성능 개선으로 성공하지 않았다. Run09는 유효했지만 지표가 악화됐고, Run10은 부하 전달 검증을 통과하지 못했으며, Run11은 교착을 만들었다. 운영/현재 OCI 기준 코드는 원복되어 있고, 조건부 갱신 구현은 유지하지 않는다. [Run07 기준 보고서](../../k6/results/20261203T001203.601439KST_musical-high_target-vu-3000_reselection_run-07/report.md) · [Run09 보고서](../../k6/results/20261203T003703.183496KST_musical-high_target-vu-3000_reselection_run-09/report.md) · [Run10 보고서](../../k6/results/20261203T145338.352234KST_musical-high_target-vu-3000_reselection_run-10/report.md) · [Run11 보고서](../../k6/results/20261203T152153.032031KST_musical-high_target-vu-3000_reselection_run-11/report.md)

## 현재 결론과 다음 조치

- **3,000명 전체 검증은 핫스팟 조건 Y=75, 100, 200, 300에서 통과했다.** Y=200과 Y=300 모두 3,000/3,000 admission, transport/system failure 0, 전 좌석 판매 및 중복 판매 0이었다. 통과 결과만으로 해당 Y를 운영 안전값으로 확정하지 않는다.
- **선택 좌석 row-lock 대기는 재현됐고, `NOWAIT`는 그 대기만 줄였다.** Run37의 일반 `FOR UPDATE` 실행에서는 좌석 락 대기가 평균 4.952ms였고, 0ms 실행에서는 평균 0.0015ms였다. Hikari acquire 평균은 두 조건 모두 약 185ms였다. 별도의 유효 기준 Run07에서도 Hikari pending peak 108과 acquire 평균 101.4ms가 관측됐다.
- **현재 부하에서 Hikari 대기는 지연으로 관측됐지만 기준 Run07에서는 실패를 만들지 않았다.** Run07은 3,000/3,000 Journey 완료 및 시스템 실패 0이었다. pending peak 108, acquire 평균 101.4ms, usage 평균 60.48ms였고 측정 구간 Hikari timeout 증가는 없었다.
- **Y=300 rate cap은 관측 구간에서 포화되지 않았다.** Redis active permit은 X=200까지 찼고 rolling 1초 admission 표본 최대는 215였다. Seat Map 요청률도 약 81.7건/초였다. 현재 대기 원인은 Y=300 제한이 아니라 활성 동시 예매 안에서 지속되는 DB 잠금 경합이다.
- **queue worker, host backlog와 핫스팟 TCP 연결은 원인이 아니다.** Run37 worker는 55/256·41/256, listener 대기열과 TCP drop/overflow는 0이었다. 공개 연결 3,001개 모두 handshake를 완료했다. 이전 dial timeout은 핫스팟 전환 뒤 재현되지 않았다.
- **조건부 갱신은 성능 개선으로 확인되지 않아 원복했다.** Run09에서 lock/Hikari 지표가 Run07보다 나빠졌고, Run11의 예약 행 삽입 후 좌석 UPDATE 순서는 동일 좌석 deadlock 182건을 만들었다. 현재 OCI는 기준 `SELECT ... FOR UPDATE` 순서로 복구됐다.
- **다음 분석은 커넥션 점유 구간을 단계별로 분해하는 것이다.** 현재 `ReservationCreationService.create` 한 트랜잭션은 멱등성 행 `FOR UPDATE`, 좌석 행 `FOR UPDATE`, 회원 조회, 예약 및 `ReservedSeat` 저장, 멱등성 성공 갱신까지 포함한다. Hikari usage 평균 60.48ms는 풀 전체 평균이라 이 중 어느 구간이 점유 시간을 만드는지는 아직 모른다. 기준 락 순서는 유지한 채 트랜잭션 전체와 각 DB 단계 시간을 계측하고, 같은 X/Y 부하로 재현한다. 지금 증거만으로 인덱스를 추가할 근거는 없다. 계측 전후에도 Run07과 같은 무결성 검증을 적용한다.
