# 장애 주입, 결제 대사와 복구 계획

Phase 3~4에서 실행할 계획이다. Phase 0 결과에는 실행 성공률이나 복구 시간을 포함하지 않는다.

## 장애 경계와 관측

고유한 Compose 프로젝트·컨테이너·네트워크·volume·테스트 계정·PG simulator를 마련한다. 기존 Compose는 고정 container name과 호스트 포트가 있어 동시 실행에 격리 override 또는 전용 호스트가 필요하다. 장애 제어는 테스트 fixture와 대상 endpoint를 먼저 확인한 뒤 수행한다. 테스트에서 사용하는 토큰·PG 비밀키 및 개인 정보는 원자료에 기록하지 않는다.

부하 타이밍으로 우연히 crash 시점을 맞추는 대신 해당 코드·DB·worker의 경계에서 일시 정지 가능한 실험용 지점을 사용한다. 작업 ID, 좌석 ID, token/버전, PG 승인 ID, DB commit/ACK 확인 여부와 시각을 기록하고 그 뒤 프로세스를 제어한다. 정상 종료와 비정상 종료는 별도 회차로 다룬다. 실패 주입에는 SIGKILL/컨테이너 강제 종료, 격리 네트워크 단절/복구, DB 오류·응답 유실·timeout을 사용한다. Redis 볼륨 유실은 테스트용 복제 fixture의 데이터만 대상으로 한다. 종료 시점과 실제 복구 시작의 차이도 기록한다.

| ID | 적용 대상 | 주입 경계와 관측 |
| --- | --- | --- |
| F01 | V1–V4. V0 좌석 Redis는 N/A | 지도 cache read 중 seat Redis 접근 불가. timeout, 우회 성공과 DB 포화, 실제 입장·선점 가능 여부 확인. 대기열 Redis 장애는 공통 실험으로 별도 기록 |
| F02 | V0–V4 | 선점 상태 변경 직후 앱 종료. DB commit 직전과 commit 후 응답 전을 분리. V3/V4는 Redis 임시 선점과 DB 권한 기록 사이도 분리. 동일 멱등 키 재요청 및 좌석 고립 대사 |
| F03 | V1–V4 | Redis 상태 적재/갱신 직후 crash. V1/V2는 마커·projection, V3/V4는 임시 hold와 pending 기록의 복구 범위를 대사. AOF/RDB 프로필별 반복 |
| F04 | V3/V4 | Redis 상태 및 작업 등록 뒤 DB 반영 전에 강제 종료. DB 업무 원장 commit 이전과 이후를 분리. 미처리 작업 추적과 안전한 rollback/replay 확인 |
| F05 | V3/V4 | batch 일부 실행 후 worker 강제 종료. 단일 DB TX 전체 rollback인지 batch 경계별 commit인지 기록하고 어느 작업까지 재처리하는지 대사 |
| F06 | V3/V4 | MySQL commit 성공 직후 worker ACK 전에 종료 또는 commit 응답만 유실. 재전달 시 동일 버전/작업 ID로 중복 반영 방지 확인 |
| F07 | V0–V4 | DB 쓰기 전/commit 응답 전 장애 후 재기동. 이미 확정된 판매 보존, Hikari 회복, queue 및 신규 예약 제한, backlog/PG 대사 확인 |
| F08 | V1–V4 | 앱/worker에서 한 저장소만 도달하도록 네트워크 분리. Redis와 MySQL 사이에 직접 접속을 전제하지 않는다. 양 방향 조합에서 stale read, sync write degraded 성공과 fail-closed 판단을 검증 |
| F09 | V1–V4 | seat Redis 전체 유실 후 빈 인스턴스. DB 기반 rebuild, 기존 epoch worker 차단, Redis 전용 임시 상태가 손실된 범위 집계 |
| F10 | V0–V4 | PG simulator가 승인을 영속화한 직후 앱 종료. verify 요청 전, PG 응답 수신 후 DB 완료 TX 전, commit 후 HTTP 응답 전을 분리. merchant order ID 재조회, 만료 후 환불 대기, 중복 결제 대사 |
| F11 | V1–V4 | DB commit 후 invalidate/갱신 실패 또는 이전 읽기의 지연 적재. V3/V4는 DB 원장 확정과 Redis 표시 상태의 어긋남 및 재동기화 경계를 적용. stale window와 사용자 오류 확인 |
| F12 | V1–V4 | 지도 refresh/동기 갱신 및 worker의 old generation을 멈추고 최신 작업을 먼저 성공시킨 뒤 재개. V0는 cache/worker 경로 N/A이며 기존 reserve/payment/expiry 경합은 공통 검증 |
| F13 | V1–V4 | 좌석 Redis가 maxmemory에 도달. 캐시 키 eviction과 `noeviction`의 쓰기 거부를 구분. V3/V4의 복구 로그·유효 lease 소실 가능성과 backpressure/fail-closed 확인 |

Phase 2 기본 검증은 무장애 정상 처리, 여러 좌석 원자성, 멱등 replay, 선점-만료-재선점, PG 결과 불확실·늦은 승인, 캐시 지연의 동시 순서를 다룬다. Phase 3는 같은 논리 지점의 프로세스·저장소 장애를 추가한다. 전략에 존재하지 않는 장애 경로는 N/A와 근거를 기록한다. 장애별 대표 정상/버스트 조건을 고른 뒤 고위험 교차 조건(다회차+복구, 재선점+늦은 승인, 지속 부하+worker 장애)을 별도로 반복한다.

### Redis 영속성 프로필

- 조회 캐시의 재생성 비용은 persistence off 프로필로 비교할 수 있다. 복구 검증 프로필은 RDB-only, AOF `appendfsync everysec`, AOF `appendfsync always`로 구분하고 테스트 전 `save`, `appendonly`, `appendfsync`, rewrite·fsync 관련 설정, 데이터 볼륨, 실제 적용값을 저장한다.
- 각 프로필에서 snapshot/fsync 전후, AOF rewrite 중, 정상 정지와 강제 정지, 전체 볼륨 유실을 구분한다. Redis 저장 파일의 복구 결과를 마지막 승인/선점 상태와 대사하고 Redis 쓰기 지연·장치 I/O·pending 손실과 rebuild 시간을 함께 측정한다. OS/장치 장애와 프로세스 crash의 보장 범위도 구분한다. [Redis 영속성 문서](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)

## 복구 비교

| 방법 | 순서와 판정 |
| --- | --- |
| R1 로그 재처리 | 복구한 AOF/변경 로그에서 backlog와 미확정 ACK를 재구성한다. 소유권이 유효한 항목만 버전 순으로 반영하고 commit 뒤 ACK한다. 로그 누락을 원장과 대조한다 |
| R2 DB 기반 재구축 | 확정 예약·좌석 연결·활성 권한·결제 상태를 일관된 기준점에서 대사한다. Redis에 회차별 스냅샷을 새 generation으로 적재한다. 만료와 불확실 PG 결과를 확인한 뒤 임시 상태를 정리한다 |
| R3 선별 복구 | 회차 또는 좌석별 대사와 isolation 가능 여부를 확인한다. 안전성이 검증된 범위만 재개한다. 다좌석 요청이 제한 좌석을 포함하면 요청 전체를 원자적으로 제한한다. 일부 중단 시 적용 범위와 사용자 응답을 기록한다 |
| R4 Fail-Closed | 영향 회차 신규 선점 차단 → 진행 중 작업·PG 승인 확인 → DB 원장 대사 → 복구 가능 데이터 반영 → 안전한 임시 상태만 정리 → 이전 epoch 차단 확인 → 캐시 재구축 → 불변식 검증 → 재개. 이전 worker를 새 데이터에 접근시키기 전에 fence를 올리고 불확실 결제와 연결된 좌석은 보류한다 |

### F10과 서비스 재개

1. 독립 PG 로그 기준으로 장애 창의 merchant order/payment ID를 나열한다. 성공 콜백·HTTP 응답 유무와 실제 승인/취소 상태를 구분한다.
2. DB 주문과 시도·예약·좌석 연결을 대조한다. 동일 주문으로 PG 상태를 조회해 승인 시 현재 기한과 선점 권한을 재검증한다. 정상 권한이면 기존 완료 TX로 반영하고 만료됐으면 환불 대기/대상으로 보존한다. 외부 환불 성공은 PG 조회로 확인한다.
3. 결과가 불확실하거나 주문 연결이 안 되는 건은 따로 조사하고 연관 좌석을 격리한다. 현재 자동 대사·환불 실행 경로가 미확인이라서 Phase 3 전에 테스트용 독립 PG와 대사 수단을 우선 준비해야 한다.

### 측정과 완료

- RPO/RTO 목표는 Phase 3 시작 전에 범위별로 승인한다. 확정 판매·원장 유실, 중복 판매, 추적 불가능한 결제, 복구 후 정합성 위반의 허용치 0건을 적용한다. 임시 projection의 목표 지연은 [정합성 계약](strategy.md)의 후보값을 검토하고 고정한다.
- 실제 지표는 장애 발생·감지·차단·데이터 복구·대사 완료·부분/전체 재개 타임스탬프, 마지막 복구 가능한 변경과 유실 수·범위, 복구 성공 수/전체 회차, 재반영·중복/위반 수, 미해결 결제 수, 회차/좌석 단위 중단 범위, 복구 건/s, oldest pending 및 drain 완료 시각이다. 관측 시간은 RTO와 비교하고 관측된 유실 범위는 RPO와 비교한다.
- 결과에는 주입 증거, 복구 명령, PG/DB/Redis 대사 결과와 N/A·실패·미확인 사유를 남긴다. 실행을 통과한 경계와 아직 시험하지 못한 경계를 명시한다.
