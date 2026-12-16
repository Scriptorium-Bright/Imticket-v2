# Queue API 비동기 I/O 비교

측정일: 2026-12-14 (KST)

## 결론

OCI에서 기존 blocking Queue API와 FastAPI·Uvicorn·`redis.asyncio` 후보를 같은 조건으로 각각 3회 실행했다. 세 쌍 모두에서 async의 평균 HTTP 응답 시간과 p95가 낮았다. 실행별 중앙값으로 보면 평균은 98.3ms에서 75.8ms로 22.9%, p95는 162.6ms에서 129.7ms로 20.2% 낮았다.

3,000개 Journey는 양쪽 모두 매회 전부 끝났고 HTTP 오류도 없었다. HTTP 요청률은 blocking 266.16건/s, async 266.98건/s로 거의 같았다. 이 부하에서는 blocking worker pool이 포화되지 않았다. 컨테이너 PID 최고치는 blocking 26~30, async 4~8이었다. 반면 컨테이너당 평균 CPU는 10.2%에서 16.2%로, 평균 메모리는 25.4MiB에서 41.3MiB로 늘었다.

따라서 이 결과는 **현재 Polling 부하에서 async 응답 지연이 줄어든 것과 프로세스·스레드 수가 줄어든 것을 보여준다. 처리량 상한 개선은 확인하지 못했다.** Queue API를 바로 교체할 근거로 삼기보다, burst 부하나 실제 장기 대기 연결을 추가해 async의 동시 연결 처리 이점을 확인할 후보로 둔다.

## 실험 구성

| 항목 | 조건 |
|---|---|
| 실행 환경 | OCI P6 전용 테스트 스택 |
| blocking 서버 | 기존 `HTTPServer`와 `ThreadPoolExecutor`, worker capacity 256 |
| async 후보 | FastAPI 0.168.0, Uvicorn 0.56.0, redis-py 5.2.1, Uvicorn worker 1개 |
| 이미지 | 기존 `imticket-v2-queue:latest` digest를 기반으로 async 의존성만 추가 |
| Queue 인스턴스 | 각 방식 2개, 동일한 Redis와 설정 사용 |
| 공통 Queue 설정 | gate 활성화, X=200, Y=300 admission/s, lease 120초 |
| Redis | 두 방식 모두 최대 연결 1,024개, 같은 Lua Script와 키 규칙 |
| Nginx | 각 방식 앞에 임시 Nginx를 두고 같은 upstream 2개, keepalive 16, join limit 1,000r/s·burst 3,000, listen backlog 4,096 적용 |
| 부하 | 3,000 VU, VU마다 1회 Queue Journey, join을 30초에 걸쳐 분산 |
| 부하 발생기 | 로컬 k6에서 OCI loopback으로 향하는 SSH 포트 터널 12개 사용 |
| Journey | join → 2초마다 ±0.5초 간격으로 status 조회 → admission 후 1초 유지 → leave |
| 반복 순서 | blocking-1 → async-1 → blocking-2 → async-2 → blocking-3 → async-3 |

각 실행은 3,000개 admission과 release를 확인했다. Join, Status, Leave는 각각 3,000회씩 호출되어 총 9,000 HTTP 요청이 발생했다. 세 실행 모두 3,000 Journey가 완료됐고, HTTP 실패와 Queue 처리 오류는 0이었다.

이 비교는 Queue API와 Redis 경로를 분리해 확인했다. 예매 앱·Java, MySQL, 좌석 예약, RabbitMQ는 요청 처리에 포함하지 않았다. 기존 P6 서비스 컨테이너 대신 임시 Queue와 Nginx 컨테이너를 사용했다. 테스트 종료 후 임시 컨테이너·이미지·Redis 테스트 키를 삭제했고, 기존 P6 서비스 7개가 실행 중인 것을 확인했다.

## 반복 결과

각 실행의 HTTP 응답 시간은 Join·Status·Leave 전체 9,000 요청을 합친 값이다. CPU와 메모리는 해당 Queue 컨테이너 두 개의 Docker stats 표본 평균이며, PID 최고치는 컨테이너별 최고값이다. PID에는 프로세스와 스레드가 함께 포함된다.

| 실행 | 방식 | HTTP 평균 | HTTP p95 | 요청률 | Journey 완료 | HTTP 오류 | 컨테이너당 CPU 평균 | 컨테이너당 메모리 평균 (최고) | PID 최고치 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | Blocking | 105.7ms | 183.0ms | 266.2건/s | 3,000/3,000 | 0 | 8.4% | 24.7MiB (38.1MiB) | 30 |
| 1 | Async | 77.4ms | 132.6ms | 266.8건/s | 3,000/3,000 | 0 | 16.2% | 41.3MiB (51.6MiB) | 4 |
| 2 | Blocking | 98.3ms | 160.5ms | 266.1건/s | 3,000/3,000 | 0 | 10.4% | 25.6MiB (37.7MiB) | 26 |
| 2 | Async | 75.8ms | 129.7ms | 267.1건/s | 3,000/3,000 | 0 | 16.3% | 41.3MiB (53.6MiB) | 8 |
| 3 | Blocking | 98.2ms | 162.6ms | 266.2건/s | 3,000/3,000 | 0 | 10.2% | 25.4MiB (37.9MiB) | 30 |
| 3 | Async | 71.8ms | 123.6ms | 267.0건/s | 3,000/3,000 | 0 | 16.0% | 41.3MiB (53.6MiB) | 5 |

세 실행 중앙값 비교:

| 지표 | Blocking | Async | 변화 |
|---|---:|---:|---:|
| HTTP 평균 응답 시간 | 98.3ms | 75.8ms | -22.9% |
| HTTP 응답 p95 | 162.6ms | 129.7ms | -20.2% |
| HTTP 요청률 | 266.16건/s | 266.98건/s | +0.3% |
| 컨테이너당 CPU 표본 평균 | 10.2% | 16.2% | +58.7% |
| 컨테이너당 메모리 표본 평균 | 25.4MiB | 41.3MiB | +62.6% |
| 컨테이너 PID 최고치 중앙값 | 30 | 5 | -83.3% |

HTTP 평균과 p95는 세 번 모두 async가 낮았다. 다만 요청률과 Journey 처리율은 사실상 동일하다. 낮은 지연이 더 높은 Queue 처리량으로 이어졌다고 해석할 수는 없다.

## 동시성 계측과 해석

Async 서버 내부 계측에서 인스턴스별 최대 동시 요청은 각 실행에서 7/7, 8/7, 10/8이었다. 100ms 간격으로 측정한 이벤트 루프 지연의 실행별 최댓값은 13.0ms, 6.7ms, 12.3ms였다.

현재 부하에서는 Join이 약 100건/s로 30초에 나뉘어 들어왔고 Y는 초당 300건이었다. 각 VU는 첫 Status 요청에서 admission을 확인해 Journey당 Status 호출은 1회였다. 그래서 이 테스트는 Queue를 오래 기다리는 다수 연결이나 Polling 폭증을 만들지 못했다. Blocking worker capacity 256에 비해 관측된 PID 최고치가 26~30에 머문 것도 worker pool이 포화되지 않았음을 보여준다.

`queue_probe_wait_ms`는 join 요청 직전부터 admission을 확인한 첫 status 응답까지 잰 값이다. 첫 Polling 간격도 포함하며 정확한 Queue 대기시간 계측은 아니다. 이 값의 중앙값은 blocking 2.465초, async 2.418초였지만 Queue 대기 개선으로 해석하지 않는다.

CPU·메모리 측정에는 async 후보의 요청 관측 middleware와 100ms 간격 이벤트 루프 지연 감시 작업이 포함됐다. 이 진단 코드가 CPU 비교에 일부 영향을 줄 수 있다. 운영용 빌드에서는 같은 진단 작업을 제거하거나 양쪽 서버에 동등한 계측을 적용해 재측정해야 한다.

## 판정과 다음 단계

완만한 Polling에서는 async의 응답 지연이 낮았지만 CPU와 메모리가 늘었다. 뒤이은 burst 한 회에서는 blocking과 async가 모두 3,000 Journey를 끝냈으나 async Polling의 Journey 처리율과 대기 지표가 더 나빴고 이벤트 루프 지연도 커졌다. **Polling을 유지한 채 서버만 async로 바꿀 이유는 현재 결과에서 확인하지 못했다.**

Long Polling 프로토타입은 3,000개 대기 연결을 모두 수용했지만 앱 CPU가 순간 약 100%에 닿고 이벤트 루프 지연이 최대 약 1초였다. Blocking Long Polling은 256개 worker를 인스턴스마다 모두 점유한 뒤 뒤이은 요청이 처리되지 않았다. Async가 연결 대기에는 유리하다는 신호는 얻었지만, 이 한 번의 실행만으로 기본 Queue API 교체를 결정하지 않는다. 결과 해석과 설정은 아래 추가 검증에 기록했다.

**판정:** 기존 Queue API는 유지한다. Long Polling이나 SSE를 실제 제품 경로로 도입할 필요가 생기면, 이 프로토타입을 그대로 적용하지 말고 연결 취소·타임아웃·재연결 동작과 이벤트 루프 CPU를 정리한 뒤 반복 실험한다.

## 추가 검증: burst와 Long Polling

2026-12-14에 기존 Polling 방식의 Join burst와 Long Polling 방식을 각각 한 번 실행했다. 네 실행 모두 3,000 VU, Join 1초 분산, X=200·Y=300, admission 후 1초 유지 조건이다. k6는 OCI 내부 Docker 네트워크에서 실행해 SSH 터널을 부하 경로에서 제외했고, 부하 컨테이너에는 CPU 1.5개와 메모리 2GiB를 제한했다. 각 방식은 Queue 서버 2개와 앞단 Nginx 1개를 사용했다.

CPU와 메모리는 서버 컨테이너의 Docker stats 표본이다. CPU 표본은 코어 여러 개를 쓸 때 100%를 넘을 수 있고, 메모리는 표본 최고치다. PID에는 OS thread가 포함된다. 서버 내부 동시 요청·대기 연결 값은 약 200ms마다 수집했다.

### Polling을 유지한 Join burst

기존 Queue API의 요청 흐름(join → 0.5초마다 status → admission 후 1초 → leave)을 사용했다. Join을 1초에 몰아 worker pool 포화가 나타나는지 확인했다.

| 방식 | HTTP 요청 | Journey 완료 | Queue admission / 오류 | HTTP 평균 / p95 | Join 직전부터 admission 확인까지 평균 / p95 | 앱 CPU 평균 (최고, 인스턴스별) | 메모리 최고 (인스턴스별) | PID 최고 (인스턴스별) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Blocking Polling | 56,382 | 3,000/3,000 | 3,000 / 0 | 708ms / 5.17s | 22.51s / 34.13s | 21.0%·20.0% (106.6%·86.0%) | 62.7·68.4MiB | 260·263 |
| Async Polling | 44,952 | 3,000/3,000 | 3,000 / 0 | 1.94s / 5.20s | 35.35s / 53.88s | 27.2%·22.8% (118.2%·92.2%) | 154.2·125.7MiB | 11·11 |

Blocking은 각 인스턴스 worker 256개가 모두 사용됐고 대기 연결 최고치는 1,032개와 933개였다. Async는 요청을 동시에 더 많이 보유할 수 있었지만, 이 Polling 부하에서는 HTTP 평균과 Queue 확인 시간이 더 길었다. 100ms 간격으로 수집한 이벤트 루프 지연 최댓값은 인스턴스별 1.82초와 1.10초였다. 요청을 자주 왕복하는 Polling에서는 async 전환만으로 대기나 처리량이 개선되지 않았다.

### Long Polling 연결 유지

비교용 `/queue/{id}/wait`는 join 뒤 admission 알림을 기다리고, 성공하면 leave를 호출한다. Blocking과 Async가 같은 API 흐름을 썼다. Pub/Sub 알림 누락에 대비해 최대 5초마다 상태를 다시 확인하고, 대기자가 있는 동안 서버별 promoter가 100ms 간격으로 Lua 상태 전이를 실행하는 프로토타입이다.

| 방식 | HTTP 오류율 | admission / leave | admission 대기 평균 / p95 | 인스턴스별 동시 요청 최고 | 대기 연결 최고 | CPU 최고 | 메모리 최고 | PID 최고 | 이벤트 루프 지연 최고 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Blocking Long Poll | 30.2% | 688 / 1,578 | 12.62s / 26.80s¹ | 256·256 | 1,274·1,206 | 38.3%·39.7% | 69.0·69.5MiB | 261·264 | 해당 없음 |
| Async Long Poll | 0% | 3,000 / 3,000 | 10.27s / 16.11s | 1,446·1,463 | 0·0 | 98.7%·97.1% | 131.1·139.3MiB | 11·11 | 0.94s·1.02s |

¹ Blocking 대기시간은 admission까지 성공한 688명만 집계했다. 실패한 대기 요청이 빠져 있어 Async의 대기시간과 직접 비교하지 않는다. Blocking 실행에서는 join 응답 검사가 3,000건 중 1,625건만 통과했고 Long Poll 응답은 1,159건, admission 확인은 688건이었다. 두 서버의 worker가 각각 256개까지 차고 1,200개가 넘는 연결이 대기해, Long Poll 대기가 새 join 처리를 막는 상태가 관측됐다.

Async는 3,000명 모두 admission과 leave를 마쳤고 총 HTTP 요청 9,000건에서 실패가 없었다. 대신 앱 CPU 최고치가 인스턴스당 약 1개 코어에 닿았고 메모리는 약 131–139MiB, 이벤트 루프 지연 최댓값은 약 1초였다. 이 결과는 **Async Long Poll이 이 규모의 대기 연결을 수용했다는 점**을 보여줄 뿐, 현재 Queue 경로의 응답 지연이나 전체 처리량을 개선한다는 뜻은 아니다. Blocking·Async 각 한 번의 비교이며, Long Poll은 기존 Polling과 요청 형태도 다르다.

세부 실행 지표와 계측 샘플 집계는 [burst·Long Poll CSV](assets/queue-async-v2-burst-longpoll.csv)에 있다. 프로토타입의 Redis Pub/Sub, worker 점유, 이벤트 루프 측정 한계를 포함하므로 운영 성능 결과로 일반화하지 않는다.

## 코드와 측정 자료

- [Async Queue 서버](../../queue-service/async_server.py)
- [비동기 의존성 고정 버전](../../queue-service/requirements-async.txt)
- [실험용 Dockerfile](../../queue-service/Dockerfile.async)
- [Long Poll 실험용 Dockerfile](../../queue-service/Dockerfile.async-longpoll)
- [3,000 VU k6 시나리오](../../k6/scripts/queue-async-v1.js)
- [6회 실행별 지표와 Docker stats 요약 CSV](assets/queue-async-v1-runs.csv)
- [Long Poll 비교용 Blocking 서버](../../queue-service/blocking_longpoll_server.py)
- [Long Poll 비교용 Async 서버](../../queue-service/async_longpoll_server.py)
- [Long Poll Redis 알림 프로토타입](../../queue-service/longpoll_support.py)
- [3,000 VU Long Poll 시나리오](../../k6/scripts/queue-longpoll-v1.js)
- [burst·Long Poll 실행별 지표와 자원 표본](assets/queue-async-v2-burst-longpoll.csv)
