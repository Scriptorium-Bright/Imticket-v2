# OCI 내부 경로 3,000 VU 진단

## 결론

OCI Docker 네트워크에서 같은 대기열·예매 흐름을 실행하자 3,000 VU가 모두 입장하고 종료됐으며, 예매 API나 큐의 시스템 오류와 네트워크 timeout은 없었습니다. 따라서 Run14에서 발생한 Mac→OCI 공개 경로 timeout은 OCI 앱·Nginx·Redis 내부 요청 처리에서 재현되지 않았습니다.

다만 이 실행은 전체 검증을 통과하지 못했습니다. 한 여정이 60초 안전 제한에 걸려 K6가 종료 코드 99를 반환했습니다. 성능 비교용 결과로 보지 않습니다. 예매 경로에서는 좌석 선점 충돌과 재선택이 반복됐고, 좌석 잠금 조회의 p95는 26.2ms, 성공 트랜잭션의 잠금 점유 p95는 110.2ms였습니다. Hikari 대기도 관측됐지만 timeout은 없었습니다. 현재 확인된 앱 측 병목 후보는 좌석별 잠금 경합과 재선택 꼬리 지연이며, 인덱스 추가 근거는 없습니다.

먼저 생긴 fixture 준비 403의 원인은 별도였습니다. OCI 저장소에 있던 오래된 테스트 helper가 큐 입장 뒤 좌석 조회에 필요한 X-Queue-Performance-Time 헤더를 보내지 않았습니다. 최신 helper를 임시 경로에서 사용해 문제를 해결했고, 앱·Nginx·Redis 설정은 바꾸지 않았습니다.

## 실행 조건

| 항목 | 값 |
|---|---|
| 실행 | Run15, 2026-12-03 18:49:53–18:52:07 KST |
| 부하 경로 | OCI Docker 네트워크의 Nginx 서비스 주소 |
| 실행 방식 | 3,000 VU, VU당 1회, musical-high, 재선택 |
| 좌석 | 1,500석, 전부 AVAILABLE인 새 fixture |
| admission | X=200 active, Y=300 admission/s |
| Nginx | 좌석 조회 300 RPS, 큐 입장 1,000 RPS |
| 발생기 제한 | 2 CPU, 6 GiB; 앱·MySQL과 같은 4 OCPU 호스트 공유 |

이 실행은 공개 경로 대신 OCI 내부 연결을 검증하기 위한 진단입니다. 발생기와 앱·DB가 CPU를 공유하므로 독립 부하 발생기에서 얻는 성능 기준값으로 쓰지 않습니다.

## 실행 결과

| 관측 | 값 | 해석 |
|---|---:|---|
| VU 여정 시작 / 종료 | 3,000 / 3,000 | iteration 누락 없음 |
| 예약 완료 | 925건 | 1,500석 전부 소진 |
| 매진 종료 | 2,074건 | 재고 소진에 따른 정상 도메인 종료 |
| 안전 제한 종료 | 1건 | selection-summary 단계에서 64.119초 후 60초 guard 작동; threshold 실패 |
| 시스템 실패 / API 시스템 실패 | 0 / 0 | 내부 경로에서 HTTP/network 시스템 오류 없음 |
| 좌석 충돌 / 재선택 | 1,018 / 1,018건 | 좌석 선점 경쟁이 반복됨 |
| 큐 입장 / admission / release | 3,000 / 3,000 / 3,000건 | 큐 사용자 모두 입장과 종료 응답 확인 |
| 큐 상태 조회 | 56,222건 | 조회 응답 누락 없이 처리 |
| 큐 대기 시간 | 평균 65.85초, p95 99.04초, 최대 103.44초 | X=200 동시 입장 제한으로 기다리는 구간이 큼 |
| HTTP 전체 지연 | p95 1.18초, 최대 2.99초 | 이전 공개 경로 실행보다 짧았지만 경로가 달라 직접 성능 비교는 불가 |
| 좌석 목록 API 지연 | p95 1.32초 | 대형 응답이 OCI 내부 경로에서는 모두 처리됨 |

중간 Redis 확인에서 active permit 200개와 대기자 809명이 관측됐고, 실행이 끝난 뒤 active/waiting은 모두 0이었습니다. Y=300 admission/s 제한이 포화됐다는 증거는 없으며, 이 실행에서는 X=200 active permit이 먼저 찬 상태가 확인됐습니다.

K6 종료 코드는 99입니다. 3,000 iteration은 모두 끝났지만 guard 종료 1건이 `booking_journey_guard_stopped count==0` 검증을 깨뜨렸으므로 통과한 실행으로 세지 않습니다. 이 1건은 selection-summary 직전 guard에서 멈췄습니다. 별도 VU trace를 켜지 않아 그 한 여정의 재시도 횟수와 직접 원인은 확정하지 않습니다.

## Hikari와 좌석 잠금 계측

Prometheus 5초 표본 27개를 실행 시각에 맞춰 비교했습니다.

| 지표 | Run15 |
|---|---:|
| Hikari active 최대 / pool max | 24 / 30 |
| Hikari pending 최대 | 39 |
| 커넥션 획득 평균 / 최대 | 16.4ms / 1.779초 |
| 커넥션 획득 timeout 증가 | 0 |
| 커넥션 사용 평균 | 24.7ms |
| Tomcat busy thread 최대 / 설정 상한 | 62 / 200 |
| SELECT FOR UPDATE 단계 p50 / p95 / p99 | 3.10 / 26.16 / 60.31ms |
| 성공 트랜잭션 p95 / p99 | 146.91 / 214.61ms |
| 성공 트랜잭션의 좌석 잠금 점유 평균 / p95 / p99 | 39.84 / 110.20 / 175.46ms |
| 성공 트랜잭션의 member 참조 단계 평균 | 0.038ms, 925회 |

Hikari pending과 최대 1.779초 획득 대기는 있었지만 timeout은 없고, 실행 전체의 평균 획득 대기는 16.4ms였습니다. 이를 커넥션 풀 고갈로 단정할 자료는 아닙니다. 반면 선점 충돌 1,018건과 SELECT FOR UPDATE 꼬리 지연은 좌석 행 잠금 경합이 예매 경로에 계속 존재함을 보여줍니다. DB 전체 lock-wait 카운터를 실행 전후로 비교하지 않았으므로 이 값들을 MySQL lock-wait 시간과 동일시하지는 않습니다.

예약된 좌석을 확인한 DB 결과는 1,500석 중 AVAILABLE 0석, reserved_seat 1,500행, 서로 다른 좌석 1,500개, 중복 좌석 0개, CONFIRMED 예약 925건입니다. 재고와 예약 결과는 일치했습니다.

## fixture 준비 403을 해결한 과정

첫 두 fixture(시간 ID 64, 65)는 큐 상태 조회에서 admitted를 받은 뒤 좌석 조회가 HTTP 403으로 실패했습니다. OCI 저장소의 기존 preparation helper는 좌석 조회에 X-Queue-Performance-Time을 붙이지 않았습니다. Nginx의 auth_request가 active permit을 검증하므로 헤더가 빠진 요청을 거절한 것이 원인이었습니다.

동일 토큰으로 큐 입장→상태 조회→좌석 조회→release를 각각 확인했을 때 모두 HTTP 200이었습니다. 이어서 현재 helper를 OCI 사용자 홈 아래 임시 경로로 옮기고, 큐 입장 및 Gzip 검증이 포함된 새 fixture(시간 ID 66)를 만들었습니다. 좌석 1,500개가 모두 AVAILABLE인 상태와 Gzip 응답을 확인한 뒤 부하를 실행했습니다. 실패 fixture 64·65는 범위가 제한된 정리 helper로 삭제했습니다.

## 판단과 다음 단계

1. Run14의 큐/예매 timeout은 OCI 내부 경로에서 재현되지 않았습니다. OCI 앱·Nginx·Redis가 3,000 VU 요청을 일괄 거절한 증거는 없습니다. 공개 경로 실행과 내부 경로 실행의 차이는 확인됐지만, Mac 부하 발생기와 핫스팟·공개 네트워크 중 어느 구간에서 응답이 유실됐는지는 이 실행으로 특정할 수 없습니다.
2. Y=300은 병목으로 확인되지 않았습니다. X=200 active permit은 실제로 차고 긴 큐 대기가 생겼습니다. Y를 더 올려도 X 제한이나 좌석 잠금 꼬리 지연은 해소되지 않습니다.
3. 예매 경로에서는 좌석 충돌이 반복됐고, SELECT FOR UPDATE 및 성공 트랜잭션의 꼬리 지연이 측정됐습니다. 따라서 다음 성능 실험은 인덱스 추가가 아니라 좌석 잠금 점유 구간의 변경을 대상으로 해야 합니다. 기존 Member 단건 조회 제거는 member 참조 단계에서 0.038ms가 관측됐지만, Run15는 단일 guard와 공용 호스트 발생기 조건 때문에 변경 전후 성능 향상을 증명하지 못합니다.

## 원자료

실행 요약과 계측 파일은 로컬 `k6/results/20261203T185207.041KST_musical-high_target-vu-3000_reselection_oci-internal-run-15/`에 보관했습니다. 주요 파일은 [K6 summary](../../k6/results/20261203T185207.041KST_musical-high_target-vu-3000_reselection_oci-internal-run-15/k6-summary.json), [Prometheus 원 표본](../../k6/results/20261203T185207.041KST_musical-high_target-vu-3000_reselection_oci-internal-run-15/prometheus-range.json), [잠금 histogram 계산](../../k6/results/20261203T185207.041KST_musical-high_target-vu-3000_reselection_oci-internal-run-15/lock-histograms.json), [최종 DB 재고 확인](../../k6/results/20261203T185207.041KST_musical-high_target-vu-3000_reselection_oci-internal-run-15/mysql-inventory.tsv), [fixture manifest](../../k6/results/20261203T185207.041KST_musical-high_target-vu-3000_reselection_oci-internal-run-15/fixture/fixture-manifest.json), [실행 metadata](../../k6/results/20261203T185207.041KST_musical-high_target-vu-3000_reselection_oci-internal-run-15/run-metadata.json).
