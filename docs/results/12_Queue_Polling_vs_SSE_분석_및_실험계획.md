# 대기열 Polling vs SSE · Phase 0 분석 및 실험 계획

작성일: 2026-12-16  
상태: 분석·계획 완료, 코드 변경 및 신규 부하 실행 없음

## 범위와 저장소 지침

이번 단계는 현재 Queue 실행 경로, STATUS_SCRIPT 책임, 기존 부하 결과와 계측 공백을 확인하고 V0~V2 비교 계획을 세우는 데 한정했다. SSE나 Admission Worker는 구현하지 않았다.

저장소 루트에는 `AGENTS.md`가 없다. `docs/imticket_notification_Phases_P0-P6_v2/AGENTS.md`는 Notification Phase 작업 규칙이라 이번 Queue 문서 경로에는 적용하지 않았다. 문서는 기존 결과 기록 형식에 맞춰 `docs/results/`에 추가한다.

## 1. 현재 Polling 실행 흐름

현재 테스트 클라이언트의 `k6/lib/queue.js:38-102` 흐름은 다음과 같다.

```mermaid
sequenceDiagram
    participant Client
    participant Nginx
    participant Queue as Queue API (async_server.py)
    participant Redis
    participant App as Spring API

    Client->>Nginx: POST /queue/{timeId}/join
    Nginx->>Queue: Join
    Queue->>Redis: JOIN_SCRIPT
    Redis-->>Queue: waiting/admitted
    loop 대기 중 (기본 2초 + 0~0.5초 jitter)
        Client->>Nginx: GET /queue/{timeId}/status
        Nginx->>Queue: Status
        Queue->>Redis: STATUS_SCRIPT
        Note over Redis: 만료 정리·Lease 갱신·FIFO 입장 처리·순번 조회
        Redis-->>Queue: state, position, waiting, active
        Queue-->>Client: JSON 상태
    end
    Client->>Nginx: 좌석·예매·결제 API
    Nginx->>Queue: auth_request /_queue/validate
    Queue->>Redis: VALIDATE_SCRIPT
    Client->>Nginx: POST /queue/{timeId}/leave
    Nginx->>Queue: Leave
    Queue->>Redis: LEAVE_SCRIPT
```

`JOIN_SCRIPT`은 active/waiting 중복을 확인하고, 새 사용자를 대기 ZSET에 FIFO 순번으로 등록한다. `STATUS_SCRIPT`는 각 status 요청에서 만료된 active lease와 1초 입장 이력을 지운 뒤, 현재 active 수와 rolling 1초 admission 예산으로 `min(빈 활성 슬롯, 남은 입장 예산)`명을 Waiting ZSET 앞에서 Active ZSET으로 옮긴다. 그 다음 해당 사용자 상태와 `ZRANK` 순번, 전체 대기·활성 수를 반환한다.

따라서 Polling Status는 읽기 API가 아니다. 사용자가 status를 요청하지 않으면 새 입장이 진행되지 않는다. 적어도 한 status 요청이 Lua Script를 실행해야 대기열 정리와 admission이 진행된다. 입장 허용량은 rolling 1초 ZSET으로 제한하지만, `STATUS_SCRIPT` 한 번이 남은 예산을 한꺼번에 소비할 수 있어 Y가 균일한 간격을 보장하는 token bucket은 아니다. V1에서도 공정하게 비교하려면 이 동작을 그대로 유지하거나 정책 변경을 별도 실험으로 분리해야 한다.

### Lua Script 책임

| Script | 현재 책임 | Polling/SSE 실험에서 보존할 계약 |
|---|---|---|
| `JOIN_SCRIPT` | active/waiting 중복 확인, 순번 증가, Waiting 등록, Queue key TTL 갱신 | 중복 Join은 새 순번을 받지 않으며 FIFO 순번 유지 |
| `STATUS_SCRIPT` | Active Lease 만료 회수, 최근 1초 admission 이력 정리, 현재 사용자의 Active Lease 갱신, X/Y 계산, FIFO Admission, 상태·순번 반환 | X 상한, rolling Y 상한, 상태 응답 필드와 FIFO 유지 |
| `VALIDATE_SCRIPT` | 보호 API가 active permit을 확인하고 유효 Lease 연장 | SSE 연결 여부를 권한 Source of Truth로 사용하지 않음 |
| `LEAVE_SCRIPT` | Waiting/Active에서 사용자를 제거 | 종료된 예매 여정의 명시적 release 유지 |

Active permit은 현재 120초 Lease다. 대기 ZSET 멤버에는 개별 만료가 없다. Queue key는 86,400초 TTL로 갱신되므로 연결을 닫는 것만으로 Waiting 항목이 사라지지 않는다. 활성 사용자의 Lease는 Polling Status 또는 보호 API의 `VALIDATE_SCRIPT`가 갱신한다. V1 Status를 읽기 전용으로 바꾸면 일반 예매 여정에서 보호 API가 Lease를 연장하는지와, admitted 이후에도 Queue Status를 호출하는 다른 Client가 있는지 확인해야 한다.

현재 Queue API 경로는 `queue-service/server.py`와 `queue-service/async_server.py` 모두 같은 Lua Script를 사용한다. 기본 `docker-compose.yml`은 `queue-service/Dockerfile`을 빌드하고 `python server.py`를 실행한다. `queue-service/Dockerfile.async`만 `python async_server.py`를 실행한다. 요청서의 V0는 Async Polling으로 지정되어 있으므로 실험에서는 `Dockerfile.async`와 `async_server.py`를 명시한다. 기본 Compose를 그대로 사용하면 Blocking 서버가 실행되어 V0 조건을 어기게 된다. Run37 사전검사는 이미지 태그와 환경 설정은 남겼지만 이미지 digest/실행 명령을 남기지 않아 역사적 Run37과 동일한 바이너리였는지는 재현할 수 없다.

## 2. 기존 Run37 및 성능 기록

Run37 이름으로 서로 다른 기록이 있어 구분한다.

| 기록 | 조건과 결과 | 실험에 주는 의미 |
|---|---|---|
| Queue Run37, 2026-12-02 (`docs/results/06_Nginx_및_Redis_대기열_비교.md`) | 3,000 VU, 1,500석, X=200, Redis Y=300, 2초 polling + 최대 0.5초 jitter, Join 시작 30초 분산, Lease 120초, Queue 인스턴스 2개, HTTP worker 256×2. 3,000/3,000 admission·여정 완료, transport/system failure·dropped iteration 0. Queue 대기 p50 15.16초. active 최대 200, waiting 최대 1,604, rolling admission 표본 최대 215로 Y=300은 포화되지 않았다. Handler는 55/256·41/256, pending은 0이었다. | X=200/Y=300은 재현 가능한 시작 조건이다. X는 실제 포화됐으나 Y=300을 안전 한도나 필요한 처리량으로 확정한 근거는 아니다. |
| P6 Run37, 2026-12-06 (`docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p6/follow-up/run37-20261206/`) | 같은 3,000 VU·1,500석·X=200/Y=300, 2초+0.5초 jitter, Join 30초 분산. Nginx Join rate 1,000/s, Seat Map rate 300/s. Queue Join p95 739.785ms, Status p95 957.227ms/p99 6,010.850ms, wait p95 104.398초. Queue 활성 상한 초과 0, bypass 0. 전체 응답률 91.074%와 전체 무결성 검사는 실패했지만, 대사에서 좌석 중복/초과판매는 없었다. 전체 실패에는 예매 HTTP 503과 Email/SMS `UNKNOWN` 결과가 포함된다. | Queue SLO p95/p99는 미달했다. 전체 P6 실패를 Queue만의 실패로 해석하면 안 된다. 기존 상대 비교의 단일 실행이며 다른 X/전송 조건과 개선율 비교에 쓰지 않는다. |

위 두 기록 모두 X=200/Y=300을 그대로 비교할 실험 기준으로는 쓸 수 있지만, Y=300의 필요성은 입증되지 않았다. V0~V2 간 X/Y를 바꾸지 않고 첫 비교에 고정한다. 초기 매트릭스는 X=200, Y=300, Lease 120초, Queue 2개를 제안한다. Nginx는 Run37 실효값인 Join 1,000/s, Seat Map 300/s, backlog 4,096, Gzip 설정을 고정한다. Redis X/Y와 Nginx request rate는 서로 다른 제한으로 문서와 그래프에서도 분리한다.

`docs/results/11_Queue_API_비동기_IO_비교.md`의 Async Polling 3회 실험은 3,000 VU, X=200/Y=300, 2초 + 0.5초 jitter, 30초 Join 분산에서 각 방식 3,000 Join/Status/Leave와 9,000 HTTP 요청을 완료했다. Async는 전체 요청 p95 중앙값 129.7ms, Blocking은 162.6ms였고 요청률은 각각 266.98/s와 266.16/s로 비슷했다. Async는 컨테이너 CPU/메모리가 더 컸다. 다만 Y=300과 약 100 Join/s 유입 때문에 각 VU가 첫 Status 응답에서 바로 admitted 되었고, 실제로 많은 사용자가 반복 Polling 하는 부하를 만들지 못했다.

해당 문서의 2026-12-14 burst Polling은 Join을 1초 분산, 0.5초 Polling으로 한 번씩 실행했다. 3,000 여정은 완료됐지만 Async Polling의 admission 확인 p95는 53.88초, Blocking은 34.13초였다. Async의 Event Loop lag은 최대 1.82초/1.10초였다. 별도 Long Poll 프로토타입은 3,000 Async 대기 연결을 수용했지만 V0 Polling 또는 SSE와 같은 조건의 실험은 아니다. `async_longpoll_server.py`는 Pub/Sub를 사용하면서 각 열린 Client마다 STATUS_SCRIPT를 다시 실행하고, server별 promoter가 100ms마다 추가 Lua 상태 전이를 호출한다. 따라서 이를 “SSE + Admission Worker” 구현으로 그대로 재사용하면 사용자별 Redis 조회를 stream 안으로 옮기는 문제가 남는다.

과거 3,000 VU Loop 10→11에서는 Poll 간격을 1초에서 2초로 늘렸을 때 Status poll 수가 106,646→71,424(약 33% 감소)했다. 이 기록은 Polling 요청량이 실질적인 부하 변수임을 보여주지만, Y=25, Nginx 제한 및 transport가 Run37과 다르므로 V0~V2 기대 성과 수치로 전용하지 않는다.

## 3. 측정 경로와 제약

현재 K6 `k6/lib/queue.js`는 Join, 반복 Status, Admission 인지, 전체 여정 완료 후 Leave를 측정한다. `queue_wait_duration`은 Join 직전부터 admitted Status 응답까지라 첫 polling 간격을 포함하며, 정확한 Redis admission-to-client delay가 아니다. Run37 통합 시나리오는 좌석 조회·예매·결제·알림까지 포함하므로 Queue 자원 지표와 예매/API/DB/알림 지표를 동시에 보존한다.

로컬 K6는 `k6 v1.6.1 (commit/devel, darwin/arm64)`로 확인했다. 저장소에는 SSE EventSource 스크립트가 없고 `k6/scripts/queue-longpoll-v1.js`는 HTTP Long Poll을 측정한다. K6 기본 프로토콜 문서는 HTTP/1.1, HTTP/2, WebSocket, gRPC를 기재하며 SSE 전용 Client는 community `xk6-sse` extension으로 확인된다. 기본 HTTP 요청 방식만으로 열린 Event Stream의 이벤트 수신 시각·재연결·취소 동작을 재현할 수 있다고 가정하지 않는다. 후보 Client는 `xk6-sse`이며 extension 버전과 binary checksum을 고정하고, V0/V1/V2 모두 같은 Client binary로 실행한다. 실제 연결 종료, 3,000개 병렬 Stream, event timing이 확인되지 않으면 다른 Client를 검토하되 Client를 바꾼 실행은 같은 비교군에 섞지 않는다.

현재 Nginx `location /queue/`는 `proxy_read_timeout 180s`이며, `proxy_buffering`을 끄지 않아 기본값 `on`이다. SSE 전용 location에서 응답을 즉시 전달하도록 buffering을 끄고, `text/event-stream`, Cache-Control, heartbeat 간격, idle timeout, disconnect 전달을 검증해야 한다. Run37의 최대 queue wait 설정 600초보다 180초 upstream idle timeout이 짧으므로, heartbeat 없이 stream을 열면 장기 연결이 끊길 수 있다. Nginx worker connection, OS file descriptor limit, active downstream/upstream sockets도 preflight에서 확인한다. 설정 및 Nginx 사유는 유지하고 SSE route에 필요한 차이만 별도 기록한다.

### 현재 수집 항목과 부족한 계측

| 영역 | 현재 확인 가능한 값 | 비교 전 필요한 추가 계측 |
|---|---|---|
| K6 | Join/Status/Leave 수, queue failure, wait duration, position, API latency, 전체 iteration/drop | SSE open/close, 동시 Stream, event 수, reconnect/duplicate/missed event, admission state transition→Client receive 지연, rank freshness, stream write backlog |
| Blocking Queue | `/stats`의 active worker, pending socket, 오래된 대기, handler 대기·수행 평균/최대 | Route별 histogram 및 admission-worker 호출/처리 시간. 현재 Server stats는 blocking pool 전용 |
| Async Queue | loopback `/_async_probe/stats`: active/completed request, 요청 시간 sum/max, event-loop lag max, task count | Active SSE connection gauge, first event/last event 시각, event-loop lag histogram 및 send queue/backpressure·disconnect 회수 |
| Nginx/OS | 요청 완료 후 access log의 request/upstream time, 컨테이너/host 표본 | Nginx active connections/stub_status, FD 및 TCP socket 수, accept/reconnect, downstream/upstream byte·connection 카운터 |
| Redis | total ops/commandstats/CPU/네트워크 및 기존 Redis sampleer에서 수집 가능 | `eval` 호출을 join/status/validate/leave/worker별 애플리케이션 counter로 분리, Pub/Sub publish/delivery/subscribe 수, command latency. `MONITOR`는 측정 부하를 바꾸므로 주 비교에서는 사용하지 않음 |
| Spring/MySQL/RabbitMQ | 기존 Run37의 앱·DB·broker 지표와 정합성 대사 | 기존 Prometheus/Hikari/MySQL/notification 지표는 실험군 동일 설정으로 유지. SSE에서 발생한 요청 변화와 downstream 편차를 같은 구간에 수집 |

Admission time은 Redis 상태가 `waiting→active`로 바뀐 순간을 기록하고, Queue 서버가 이벤트 전송 시각, K6 Client가 수신 시각을 함께 보존한다. Host 간 시계 오차를 측정한 뒤 그 오차보다 작은 지연 차이를 주장하지 않는다. Polling 응답의 API latency와 SSE event delivery latency는 별도 지표로 보고하되, 두 방식의 admission-to-client 인지시간은 동일한 기준점과 공식으로 계산한다.

## 4. V0~V2 설계 후보

| 실험군 | Queue 처리 | Client 상태 전달 | 이번 비교에서 보는 효과 |
|---|---|---|---|
| V0 기존 Polling | 현재 STATUS_SCRIPT가 Poll 요청에서 promotion 수행 | 2초 interval + 기존 jitter. Status response에 state/rank | Baseline HTTP·Redis 비용 및 admission-to-client 인지시간 |
| V1 Polling + Admission Worker | Worker가 lease 만료, rolling rate 계산, FIFO promotion을 담당. Lua가 여러 Worker 간 X/Y를 원자적으로 지킴 | Polling을 그대로 2초 유지. Status handler는 사용자 state/rank만 조회 | 입장 전이 책임을 Poll 경로에서 분리했을 때의 Queue/API/Redis 영향 |
| V2 SSE + Admission Worker | V1과 동일한 Worker 및 admission 계약 | 순번 이벤트는 2초 주기, admitted 이벤트는 상태 전이 직후. 입장 인지 후 SSE 종료 | V1 대비 HTTP 요청 감소, SSE 연결/전송/복구 비용 |

### Admission Worker 후보

Worker는 100ms 간격을 첫 구현 후보로 둔다. 기존 `longpoll_support.py` prototype에도 100ms promoter가 있지만 부하/오류 결과는 SSE Worker의 안전성 검증이 아니다. V1과 V2는 동일한 interval, Redis script 및 Worker replica 수를 사용한다.

현재 Queue는 두 API 인스턴스가 같은 Redis를 사용한다. 첫 후보는 두 Queue 인스턴스에서 모두 idempotent admission tick을 돌리고, 단일 Redis Lua Script가 active cap, rolling 1초 rate, FIFO 이동을 원자적으로 강제하는 방식이다. 중복 tick은 no-op 호출을 늘릴 수 있지만 Redis 분산 lock/leader election은 새 장애 모드이므로 초기 후보에 추가하지 않는다. 같은 시점에 둘 이상의 tick이 와도 `active<=X`, rolling admitted count `<=Y`, FIFO 불변식이 유지되는지를 검증한다. 이 방식이 과도한 Redis command를 만들면 단일 논리 Worker와 Redis lease/fencing 후보를 별도 설계·검토한 뒤 추가 비교한다.

### SSE 후보와 Redis 비용

SSE 연결 handler 안에서 2초마다 사용자별 STATUS_SCRIPT를 실행하는 안은 제외한다. 그러면 status poll을 다른 전송 안으로 옮긴 것이라 HTTP는 줄어도 사용자별 Redis script는 남는다.

검토 후보는 Redis 상태가 기준이고 Pub/Sub는 전달 알림으로만 사용하는 방식이다. Admission Worker가 상태를 변경한 뒤 `admitted` 이벤트를 발행한다. 순번 이벤트는 2초 간격으로 Queue 스냅샷을 계산해 변경된 사용자에게 전달하는 방안을 우선 검토한다. 이는 매 Client마다 Redis 상태를 재조회하지 않지만, 대기자 N명일 때 스냅샷과 event fan-out은 O(N) 비용을 낼 수 있으므로 Redis CPU/commands, payload bytes, lag를 측정해야 한다. 다른 후보로는 join/admission/leave 때만 position delta를 누적해 전달하는 방법이 있으나, 정확한 순번·이탈·재입장·만료 순서를 유지하려면 별도 projection 상태가 필요하다. 정확한 현재 position을 2초마다 보여주는 요구와 데이터 구조/비용은 구현 전에 사용자 검토를 받는다.

3,000개 Stream마다 Redis Pub/Sub 연결을 하나씩 만드는 방식은 현재 Async Redis connection pool 기본값 1,024와 맞지 않고 Queue 2개 인스턴스당 약 1,500 connections가 몰릴 수 있다. 후보는 인스턴스당 shared Pub/Sub reader를 두고 로컬 `memberId→SSE connection` map으로 분배하는 것이다. Pub/Sub 유실은 허용하고 복구 시 Redis 상태를 다시 읽어 Snapshot을 보낸다. 따라서 알림 이벤트만으로 입장 권한을 판단하지 않는다. RabbitMQ나 별도 broker는 이 Redis 기반 복구/공유 fan-out이 계측상 부족할 때만 검토한다.

Stream은 최초 상태 Snapshot 후 `position`과 `admitted` event를 제공하고, admitted 상태를 보낸 뒤 종료한다. queue key와 active lease는 연결 종료 시 삭제하지 않는다. Client가 끊긴 동안 queue position은 보존되고, 재연결 시 Redis state를 다시 읽어 복구한다. 같은 사용자의 중복 연결·순번 이벤트 지연·slow client는 확인할 시나리오다. 이벤트 write buffer는 bounded/coalescing 후보로 두고, 늦은 `position`은 최신 값으로 합치되 `admitted`는 버리지 않아야 한다. Redis/PubSub는 상태 복구의 기준이 아니다: Redis ZSET이 기준이며 SSE는 전달만 한다.

## 5. 비교 실험 조건과 절차

### 고정 조건 초안

- `musical-high`, 판매 좌석 1,500, 시작 Client 2,000, seed `20261202`, 1 VU당 1 Journey, warm-up 없음
- Queue X=200, Y=300/s, active Lease 120초, Queue 인스턴스 2개, 256 worker 구성(Async baseline은 Uvicorn worker 1개/인스턴스)
- Join 시작 jitter 30초, Polling V0/V1은 2초 + 최대 0.5초 jitter, Queue wait cap 600초
- Nginx Queue Join 1,000 r/s, Seat Map 300 r/s, backlog 4,096, Gzip/permit auth 설정 동일
- 동일한 Nginx, Async Queue API, Redis, Spring API, MySQL, RabbitMQ/알림, 좌석 캐시 전략, resource limit 및 network path
- V2 순번 event cadence 2초, admission event는 별도 즉시 전달, heartbeat와 Nginx idle timeout은 동일한 SSE 설정으로 고정
- 각 실험군 최소 3회, fresh Queue state와 동일 fixture/시드. `V0/V1/V2` 반복 순서는 라틴 스퀘어로 교차해 시간·warm-cache 편향 완화

요청서의 V0 정의에 따라 baseline은 `async_server.py`를 사용한다. 기본 Compose의 `server.py`와 역사적 Run37 실행 구성은 비교 참고 자료로만 취급한다. X/Y 및 Nginx 값은 첫 매트릭스의 고정 후보이며, 사용자가 검토한 뒤 V0 전에 한 번 확정한다. 실험군별 변경은 허용하지 않는다.

2026-12-16 조건 변경: 3,000 VU 초기화는 OCI의 2 GiB experiment-runner 메모리 한도에서 OOM으로 끝났으며 HTTP 업무 요청은 0건이었다. 사용자가 비교 부하를 2,000 VU로 낮추도록 지시했다. 따라서 V0/V1/V2는 모두 2,000 Client와 1,500석으로 맞춘다. X=200/Y=300, Lease, Poll 주기, Queue/Nginx/App 설정 및 3회 반복은 유지한다. 3,000 VU 기록은 실패한 환경 확인 자료로만 보존하고 성능 결과로 사용하지 않는다. 이어 2,000 VU에서도 실행기 OOM이 발생해 사용자가 experiment-runner 컨테이너의 메모리 상한을 6 GiB로 지정했다. OCI VM 자체의 메모리나 인스턴스 타입은 변경하지 않았으며 CPU 한도와 앱·Queue·DB 자원은 유지한다. 이 load-generator 상한을 V0/V1/V2에서 동일하게 사용한다.

### 실행 순서

1. OCI preflight: 실제 Queue image digest/entrypoint, Async/Redis/Nginx 설정, FD limit, container resource, Redis maxclients/connection pool, clock skew, SSH/client generator CPU·network를 기록한다. 동시에 다른 workload가 있으면 실행하지 않는다.
2. V0 baseline: full 2,000 VU→Queue→좌석→예매/결제→알림 여정을 3회. 좌석 수와 Queue 정책은 고정하고 기준 SLO와 raw event data를 확보한다.
3. V1: Polling API를 state/rank query로, admission 전이를 worker Lua로 분리한다. 기존 X/Y/lease/FIFO와 응답 contract를 유지하는지 정합성 검증 후 같은 V0 workload 3회.
4. V2: V1 Worker를 재사용해 SSE delivery를 붙인다. 초기 Snapshot, 2초 순번 event, immediate admitted event, heartbeat, close/reconnect/DB side effects를 확인하고 같은 workload 3회.
5. 각 run 뒤 DB seat/reservation/payment/notification 정합성, Redis queue state, active/rate invariants, Client journey 수, dropped iterations를 대사한다. 불합격 원인을 자동 수정해 다음 run에 합치지 않고 실패 원자료를 보존한다.

### SLO와 추가 측정

`k6/config/slo.json` 기준과 요청서의 hard gate를 그대로 적용한다.

| 항목 | 기준 |
|---|---:|
| Queue Join p95 | 500ms 이하 |
| Polling Status p95 / p99 | 200ms / 1,000ms 이하 |
| Admission 또는 sold-out 인지시간 p95 | 120초 이하 |
| 좌석 조회 p95 / p99 | 500ms / 1,000ms 이하 |
| 선점 p95 / p99 | 500ms / 1,000ms 이하 |
| 결제 검증 p95 / p99 | 1,000ms / 2,000ms 이하 |
| 정상 계약 응답률, Dropped Iterations | 99.9% 이상, 0 |
| X/Y, FIFO, 중복 admission, 좌석/DB 정합성 위반 | 0 |
| Admission state change→Client 인지 p95 | 3초 이하 (비교 후보 SLO) |

추가 지표: HTTP/API 요청 수·RPS·wire bytes, TCP connect/close와 reconnect, SSE 동시 연결/FD/heartbeat/event, rank freshness, worker tick·lag·batch size, Redis Lua/command/CPU/network latency, Queue CPU/RSS/FD/context switch/Event Loop lag, Spring/Hikari/MySQL/Tomcat, 전체 journey terminal outcome. Polling response p95와 SSE event delay는 서로 다른 타입의 지표로 별도 보고한다.

## 6. 정합성 및 장애 확인

- Redis ZSET의 Join sequence를 지키고 V0~V2 모두 FIFO 순서를 보존한다.
- active permit은 X=200을 넘지 않고 rolling 1초 admission은 Y=300을 넘지 않는다. Lua/Worker 동시 실행에서도 한 번만 입장된다.
- 만료 Lease 회수, `VALIDATE_SCRIPT` 연장, leave/rejoin, waiting disconnect 후 원래 순번 유지 여부를 확인한다.
- SSE 연결/이벤트 성공을 permit으로 해석하지 않는다. Admission event 손실 후 reconnect가 Redis 상태로 회복되는지 확인한다.
- 입장 직전 disconnect, 입장 직후 event 미수신, 동일 사용자 중복 연결, 여러 Client 동시 reconnect, slow client/write buffer 적체, Queue process 재시작, Redis 지연/단절을 격리 실험에서 검사한다.
- 중복 admission, FIFO 위반, X/Y 초과, 좌석 중복판매, 결제/예매/알림 원장 손실은 0이어야 한다.

## 7. 단계별 계획 및 현재 판정

| 단계 | 작업 | 진행 조건 |
|---|---|---|
| Phase 0 | 현재 경로·Run37·SLO·계측 분석, 시험 변수 설계 | 완료. 이 문서만 변경, 코드/부하 실행 없음 |
| V0 | 2초 Polling baseline 3회 (`async_server.py`) | 실제 image digest/entrypoint와 X/Y·Nginx 설정을 기록하고 고정 |
| V1 | Admission Worker 분리 및 Polling 3회 | Worker timer, 복수 replica 동시 실행, queue key/Lease 계약을 구현 전에 검토 |
| V2 | SSE + Worker 3회 | position snapshot/fan-out 설계, xk6-sse 사용성, Nginx stream route를 구현 전에 검토 |
| 종합 | 자원·지연·SLO·정합성·운영비용 비교 | SLO와 hard gate 통과 여부를 함께 기록; SSE가 우월하다고 미리 가정하지 않음 |

### V0 전에 고정할 실험 조건 및 설계 검토

1. 첫 매트릭스는 Run37과 같은 X=200/Y=300, Queue Join 1,000/s·Seat Map 300/s를 후보로 둔다. Y=300은 당시 관측 최고 215/s여서 안전 상한이나 필요 처리량으로 입증되지는 않았다. 해당 조건을 고정하더라도 결과는 이 값에서의 비교로 한정한다.
2. 정확한 순번을 2초마다 보여주기 위해 Worker가 대기자별 Redis 조회 없이 snapshot과 event fan-out을 수행하는 후보를 검토한다. 이 선택은 사용자별 Pub/Sub/RANK 비용과 데이터 구조를 결정하므로 구현 전에 검토한다.
3. V0는 명시적으로 `Dockerfile.async`/`async_server.py`로 실행하고 OCI image digest와 실제 command를 기록한다. 기본 Compose는 `server.py`를 띄우므로 기본 Compose 실행을 V0로 간주하지 않는다.

이 조건과 순번 전달 설계를 검토한 다음 V0 baseline 계획을 고정했다. Phase 0 분석 단계에서는 서버나 Nginx 설정, k6 시나리오, Redis schema를 수정하지 않았다. 이후 2,000 VU 적용 과정에서 하네스의 사용자 수 하한을 2,000으로 조정하고, 실행기의 Docker 메모리 상한을 6 GiB로 설정했다.

## 참조 자료

- `queue-service/server.py`, `queue-service/async_server.py`, `queue-service/async_longpoll_server.py`, `queue-service/longpoll_support.py`
- `queue-service/Dockerfile`, `queue-service/Dockerfile.async`, `docker-compose.yml`
- `nginx/nginx.conf`, `nginx/default.conf.template`
- `k6/lib/queue.js`, `k6/scripts/queue-async-v1.js`, `k6/scripts/queue-longpoll-v1.js`
- `k6/config/slo.json`, `k6/config/profiles.json`
- `docs/results/06_Nginx_및_Redis_대기열_비교.md`
- `docs/results/11_Queue_API_비동기_IO_비교.md`, `docs/results/assets/queue-async-v1-runs.csv`, `docs/results/assets/queue-async-v2-burst-longpoll.csv`
- `docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p6/follow-up/run37-20261206/README.md` 및 `run37-summary.json`
- Grafana k6 protocol guide: https://grafana.com/docs/k6/latest/using-k6/protocols/
- Grafana k6 extension registry: https://grafana.com/docs/k6/latest/extensions/explore/ (`xk6-sse` community extension)
- `xk6-sse`: https://github.com/phymbert/xk6-sse
- Nginx proxy buffering / read timeout: https://nginx.org/en/docs/http/ngx_http_proxy_module.html
