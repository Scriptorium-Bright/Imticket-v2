# 좌석 캐시 설계 후보와 정합성 계약

## 1. 책임과 허용 지연

| 데이터 | 기준 데이터와 쓰기 정책 |
| --- | --- |
| 회차별 좌석 위치·등급·가격 | MySQL. Redis에 조회용 복제 가능. 회차 생성 또는 차후 카탈로그 변경 시 갱신 경로가 필요하다. 서버는 최종 가격과 회차 소속을 확정 경로에서 확인한다 |
| 확정 판매, 예약 원장, 결제 주문·승인 시도, 멱등 claim, 알림 발행 의도 | 현재와 같이 MySQL에서 업무 변경을 동기 커밋한다. 외부 승인·취소의 실사실은 PG에서 재조회해 내부 주문과 대사한다 |
| 활성 선점 | V0~V2는 MySQL의 예약·링크·좌석 및 잠금. V3/V4에서는 Redis에 임시 선점 및 표시 상태를 먼저 반영하는 후보를 검토한다. 성공한 예약의 소유권·기한, 확정 가능 조건과 복구 시점은 DB 원장과 fencing으로 검증한다. DB 거래가 실패하면 해당 token의 임시 선점을 취소하거나 lease로 회수한다 |
| 조회용 상태와 worker 투영 | 캐시 지도와 V3/V4의 `seat.seat_status` 투영은 정의된 한도에서 늦을 수 있다. 판매 여부와 현재 권한은 원장으로 판정한다. 확정/만료 기록, 결제 및 감사 이력은 병합하지 않는다 |

Phase 0 초깃값 후보는 지도 상태의 최대 경과 시간 2초, write-back 정상 구간의 end-to-end 최대 lag 5초다. 측정 결과나 채택 기준으로 확정한 값은 아니다. V0 검토에서 UX와 부하를 보고 동결한다. 지도 시점은 조회 응답 시각과 스냅샷 생성 시각으로, stale window는 DB 업무 커밋 후 새 상태가 응답에 보일 때까지로 검증한다. 허용 범위를 강제하려면 갱신 실패 및 이전 스냅샷 재적재를 막고, 최대 나이 초과 시 DB 조회로 전환하거나 제어된 오류를 낸다. Redis의 TTL 슬라이딩 갱신으로 허용 지연을 연장하지 않는다. V3/V4에서 projection 지연 때문에 DB fallback도 오래된 값을 읽는 경우에는 원장으로 대체하거나 해당 회차 조회·선점을 제한한다. lag 상한 초과 정책은 새 지연 쓰기 유입 제한, 대사·drain, 복구 순이다. 결제·확정 판정에는 표시 지연 허용을 적용하지 않는다.

오래된 AVAILABLE 표시는 선점 충돌·재선택을 늘릴 수 있고, 오래된 LOCKED/RESERVED 표시는 판매 가능한 좌석을 숨기거나 잘못된 매진 판단을 만들 수 있다. 두 방향을 나눠 대사하고 클라이언트가 사용한 지도 버전, DB 상태와 거절 사유를 수집한다.

## 2. 불변식과 증거

| ID | 불변식 | 판정 방법 |
| --- | --- | --- |
| I01 | 좌석 ID마다 서로 다른 CONFIRMED 예약은 최대 하나 | 전체 실험 회차 `seat → reserved_seat → reservation` 조인 후 좌석별 distinct CONFIRMED 수 집계. 예약 좌석 수·재고 총수도 초기 fixture와 대조 |
| I02 | 활성 선점은 좌석당 최대 한 소유권이며, 확정 예매·판매 좌석·APPLIED 결제가 일치한다 | 손실 없는 활성/확정 링크 snapshot, 소유자·token·기한 대조. V0~V2 또는 V3/V4 drain 이후 양방향으로 확인: CONFIRMED 링크에는 RESERVED 좌석, RESERVED에는 하나의 CONFIRMED 링크. 활성 선점 및 만료 배치 대기 상태는 기한 기준으로 구분한다 |
| I03 | 모든 PG 승인 건은 확정, 환불 또는 소유자와 처리 이력이 확인되는 복구 대기 상태에 연결된다 | PG의 독립 승인/취소 기록을 merchant order ID·provider transaction ID·금액·통화 기준으로 결제 주문과 대사한다. 미연결·중복·금액 불일치와 추적 가능한 대기 건을 나누고 건별 처리 증거를 남긴다. Outbox만으로 실제 환불을 판정하지 않는다 |
| I04 | 만료·회수된 권한으로 신규 확정 불가 | 만료 직전/직후, 같은 좌석 재선점, 이전 주문 verify를 강제해 새 소유 권한 보호 및 늦은 승인의 REFUND_PENDING/복구 연결 확인. 경계 시각과 판정 clock 기록 |
| I05 | 이전 작업의 지연 반영이 최신 상태를 덮지 않는다 | 같은 좌석에서 이전 worker·재전달·epoch 변경을 일정 순서로 풀어 out-of-order 반영 방지와 worker ACK 조건 확인 |
| I06 | 재시도/동시 요청이 업무상 중복 처리를 만들지 않는다 | 같은 키/같은 payload·다른 payload, 응답 유실, 동시 prepare/verify, 동일 PG 거래 ID, crash 후 replay에서 예약·주문·승인·확정 Outbox 건수와 API 계약을 대조. 외부 실제 결제 멱등성은 테스트 PG/샌드박스에서 별도 확인 |
| I07 | 정상 drain/복구 이후 Redis와 DB가 계약상 같고 기존 작업이 안전하게 종료된다 | 쓰기가 멈춘 지정 watermark에서 회차·좌석별 버전/상태·선점 소유자·불확실 결제를 확인. pending/failed/oldest age, 만료 정리, 캐시 미적재와 잘못 적재된 값도 구분한다 |
| I08 | 알림은 커밋된 업무 상태와 정책에 일치한다 | 활성 설정에서 확정·만료·좌석 반환·환불 대기 이벤트를 DB 상태와 event ID로 대사한다. 유효 시간 안에 반환 후 아직 AVAILABLE인 좌석의 알림이 지연 투영으로 누락되는지, 이미 재선점된 좌석을 잘못 알리는지 확인한다. 커밋되지 않은 예약 확정 알림은 0건이어야 한다 |

기존 [좌석 대사](../../k6/scripts/seat_inventory.py)는 출발점이다. PG 진실, 활성 선점 소유권, 지연 worker, 캐시 버전, 알림 대사를 보강한다. 정상 상태의 일시 차이와 불변식 위반을 함께 기록하며, 증거를 못 얻은 불변식은 미확인으로 남긴다.

## 3. V0~V4 후보

모든 변형에서 지도 API 응답 형태와 ID 정렬을 유지한다. 선택 요약과 예약 상세는 초기 비교에서 기존 DB 경로를 사용한다. 전환은 설정으로 선택 가능한 격리 환경에서 구현하고, cache-off 기준을 다시 측정할 수 있게 한다.

| 전략 | 설계 후보 | 비용 및 판정 포인트 |
| --- | --- | --- |
| V0 No Cache | 지도·쓰기 MySQL, 기존 queue Redis 유지 | 기준값. 동일한 코드와 설정에서 읽기 전용 workload와 E2E를 각각 수집 |
| V1 Cache-Aside | 회차별 지도 Redis GET, miss 시 DB projection 적재. 선점·확정·만료/반환·회차 생성 커밋 후 invalidate. 회차+schema fingerprint 키에 짧은 TTL, payload 원본 시점·generation 부여 | DB 조회 감소 vs Redis 직렬화/네트워크, 경쟁 miss, 오래된 재적재. Redis 장애에는 bounded timeout과 DB fallback; stampede는 단일 loader/제한된 refresh로 검증. 동시 로딩은 correctness와 별도로 통제 |
| V2 Write-Through | DB 업무 커밋 후 같은 요청에서 Redis의 회차별 상태 갱신까지 bounded wait. Redis에는 version/generation 비교를 적용. DB 실패면 캐시를 갱신하지 않는다. DB commit 후 Redis 실패는 캐시 재동기화 대상으로 표시하고 가능한 경우 invalidate한다. 이미 커밋된 예약/결제의 성공 의미는 API에 보존하며 캐시 실패 건은 별도 집계 | 정상 동기 갱신은 두 쓰기 확인으로 판정. degraded 성공은 DB만 완료된 상태로 따로 센다. 성공 응답이 두 쓰기 모두를 요구하는 변형은 기존 계약을 바꾸므로 독립 후보로만 검토. 전체 지도 재생성과 상태만 갱신하는 방식의 비용이 다르므로 표현을 고정하고 비교 |
| V3 Write-Back | Redis에서 token/만료/버전을 비교해 상태와 작업을 원자적으로 등록하는 후보. 예약·결제·확정·만료 원장은 DB 동기. worker가 좌석 상태 투영을 버전 조건으로 MySQL에 반영. 시간 또는 건수 기준 flush, 우선 이벤트별 반영 | Redis 시점의 임시 상태, DB 성공 뒤 ACK 유실, lag 및 저장소 재시작 비용. 기준 후보는 일정 주기 또는 최대 batch 도달 시 쓰고, 수치·재시도 한도는 pilot에서 고정한다 |
| V4 Write-Back + Coalescing | V3와 동일한 입력·보호 계약에서 좌석별 최고 유효 버전만 묶어 쓰고 batch는 좌석 ID 순, 경합 시 버전/fence 검사. 처리한 이전 항목은 최신 내역 커밋을 확인한 뒤 함께 ACK | AVAILABLE→LOCKED→AVAILABLE→LOCKED→RESERVED 같은 중간 투영을 줄일 수 있다. 각 업무 원장·감사 기록은 모두 유지. 배치 크기·지연·worker 수를 통제하고, 이전 ACK가 새 dirty 작업을 지우지 못하는지 확인 |

### 읽기와 COMMIT 경계

- V1의 stale-fill 재현은 A가 이전 DB snapshot을 읽고 적재 직전 정지 → B 커밋/무효화 → A 재개다. Redis generation 조건부 적재로 A를 거부하는 후보를 검증한다. 커밋과 generation 갱신 사이 process crash에는 TTL로 잔존 범위를 제한하고, 더 강한 보장이 필요하면 커밋과 함께 기록한 변경 의도를 재처리한다. 기존 알림 Outbox 설정을 캐시 유지의 전제 조건으로 삼지 않는다. [Spring 6.2 트랜잭션 콜백](https://docs.spring.io/spring-framework/docs/6.2.x/javadoc-api/org/springframework/transaction/support/TransactionSynchronization.html)
- V2는 Redis 업데이트가 실패했을 때 과거 캐시를 읽는 경로까지 시험한다. 실패 표식도 Redis 장애로 남길 수 없으므로 TTL 상한, 건강 상태에 따른 우회 및 재적재를 함께 시험한다. 여러 앱이 있으면 각 인스턴스의 로컬 상태만으로 즉시 전체 우회를 보장할 수 없다.

### V3/V4 구현 전 증명할 조건

1. 기존 `PaymentCompletionService`와 만료 TX는 `seat` 행을 잠가 작업을 직렬화한다. 그 행의 상태를 지연 투영한다면 이전 경로와 신규 경로가 같이 쓰는 DB 권한 기준이 필요하다. 후보는 좌석 PK 기반의 현재 hold/확정 권한과 generation을 같은 업무 TX에서 잠그고 검증하는 경량 DB 모델이다. 기존 원장/락 재사용 가능성을 먼저 확인한다. 새 동기 쓰기가 필요할 경우 증가한 쓰기를 모두 비용에 포함한다. DB에 안전한 권한을 기록할 수 없으면 이 설계로 성공을 반환할 수 없다.
2. 승계·재선점·회차 재개로 generation이 바뀌면 worker의 조건부 UPDATE가 오래된 epoch 및 낮은 버전을 거부해야 한다. Redis 재생성 후 버전 재사용을 막을 기준은 DB에서 유지한다. 업무 완료/만료 TX와 worker가 같은 버전 체계를 사용해야 하며 Hibernate `@Version`을 임의로 건너뛰는 업데이트는 금지한다. 동일 버전 재실행과 낮은 버전 무시를 구분해 결과를 집계한다.
3. Redis Lua에서 상태와 작업 등록의 중간 노출을 방지하는 후보를 검토한다. 스크립트 오류 시 앞서 실행된 명령도 자동 rollback되는 것은 아니므로 자료형·한도를 사전에 검증하고 부분 오류 및 재시도를 시험한다. Streams consumer group은 ACK 전 crash를 재처리할 수 있지만 Redis 전체 유실에 대비한 원장은 별도다. 만료/eviction으로 pending 기록을 제거할 수 없도록 구성한다. [Redis Lua](https://redis.io/docs/latest/develop/programmability/eval-intro/) · [Redis Streams](https://redis.io/docs/latest/develop/data-types/streams/)
4. Worker는 DB commit 확인 뒤 ACK한다. commit 성공 여부를 모르면 현재 버전·작업 ID를 읽고 재시도한다. pending 누락, recovery epoch를 확보할 수 없는 상황, PG 결과 불명확 시 영향을 받은 회차의 신규 선점 권한은 fail-closed 한다. DB에서 확정/활성 권한을 재구축할 수 있는지 먼저 입증하고, DB 원장으로 설명할 수 없는 임시 상태는 확인 후 선별 정리한다.
5. V3/V4에서 `seat` 쓰기를 미뤄도 동기 원장과 권한 기록이 바뀐 비용을 분리해 수치로 보인다. 업무 안전성을 입증할 방법이 없거나 drain까지 포함한 총 쓰기 이득이 미미하면 해당 후보를 보류할 수 있다.
