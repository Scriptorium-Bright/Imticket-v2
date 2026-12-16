# Phase 1 실측 비교

## 비교 조건

OCI 전용 스택에서 회차당 3,000석, 총 80 VU, 입장 요청 시작 지터 10초, 대기열 활성, Fake PG, k6 1.6.1로 측정했다. 아래 값은 실행별 좌석 지도 p95의 중앙값이다. 시작 조건, DB 대사와 원시 데이터 식별자는 각 Exec에 있다. 300 VU에서 커넥션 획득 timeout과 503이 관측된 진단은 이 표와 다른 부하다.

## REPEATABLE READ · V0/V1/V2

| 전략 | 1개 공연 | 5개 공연 | 10개 공연 | DB 확정 | 중복 판매 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [V0 No Cache](P1_V0_Exec.md) | 107.91ms | 109.47ms | 101.43ms | 720 | 0 |
| [V1 Cache-Aside](P1_V1_Exec.md) | 383.17ms | 105.27ms | 112.26ms | 720 | 0 |
| [V2 Write-Through](P1_V2_Exec.md) | 138.93ms | 151.15ms | 106.97ms | 720 | 0 |

각 전략 9회이며, 회차별 확정 80건이다. V1은 앱 수명 기준 21.34%가 hit였고, 무효화 1,442건과 오래된 적재 거부 79건을 관측했다. V2 hit 비율은 65.32%로 늘었지만 V0보다 지도 p95가 짧은 조건은 없었다. V1의 5개 공연 결과는 반복 편차로 설명할 수 있는 차이 범위였다. V0/V1에서 부하 창 내부의 Buffer Pool miss 수는 모두 0이었다.

## READ COMMITTED · 동기 기준선/V3/V4

[V3 Exec](P1_V3_Exec.md)과 [V4 Exec](P1_V4_Exec.md)에서 당시 측정 조건과 검증을 기록한다. DB 원장 조회를 좌석 잠금 이후 최신 상태로 읽도록 READ COMMITTED를 적용했고, 같은 빌드와 격리 수준의 캐시 OFF·동기 쓰기를 비교군으로 사용한다.

| 전략 | 좌석 지도 p95 중앙값 | 부하 종료 직후 미반영 작업 | 작업 반영 완료까지 | MySQL redo bytes 중앙값 |
| --- | ---: | ---: | ---: | ---: |
| [V0 동기 쓰기 RC](results/v0-read-committed.json) | 350.66ms | 해당 없음 | 해당 없음 | 1,574,912 |
| [V3 Write-Back](results/v3-comparison.json) | 1,026.42ms | 83~96건 | 10.14~11.16초 | 1,986,560 |
| [V4 Write-Back + Coalescing](results/v4-comparison.json) | 456.02ms | 첫 확인 시 0건 | 0.10~0.17초에 확인 | 1,864,192 |

각 전략은 단일 공연에서 3회 검증했다. 각 실행 DB 확정 80건, 중복 판매 0건이다. V4는 후보 상태 변경 726건 중 중복 좌석 63건을 배치에서 묶어 V3보다 밀린 작업을 빨리 처리했다. 전체 redo는 동기 쓰기 기준선보다 낮아지지 않았다. SQL 카운터에 worker와 실험 계측 요청의 비용이 들어가며, OCI 디스크는 서비스가 공유한다.

## 복구와 잠정 판단

- V4의 물리 좌석 반영 전 앱과 좌석 Redis를 강제 종료했다. 빈 Redis에서 재시작한 뒤 DB에 남은 두 작업을 한 번의 좌석 갱신으로 대사했다. 완료 예약과 결제 상태가 유지됐고 API 지도도 RESERVED로 복원됐다. 종료부터 지도 확인까지 23.421초가 관측됐다. [복구 원자료 요약](results/v4-recovery.json)
- 현재 비교 조건에서는 **V0를 유지할 근거가 가장 강하다.** V1·V2는 조회 비용 일부를 Redis로 옮겼지만 지도 p95 개선이 반복해서 관측되지 않았다. V3는 작업이 밀렸고, V4는 대기를 해소했지만 DB 저널 비용과 Redis 처리 비용을 포함하면 동기 기준선보다 redo 또는 지도 p95가 낮아지지 않았다.
- 총 36회 비교 측정에서 확정 예매 2,880건, 중복 판매 0건을 관측했다. 이는 이 부하와 Fake PG를 대상으로 한 결과다. 최초 300 VU 진단과 1 VU smoke, 별도 복구 프로브는 이 합계에서 제외한다. 장시간 부하, 결제 포기와 반복 만료, 전체 장애 매트릭스, 실제 PG 대사 및 운영 RPO/RTO는 후속 Phase에서 확인한다.
- 최종 실험 이미지의 기본 OFF 설정에서 `ReservationPaymentFlowIntegrationTest` 및 `ReservationConfirmationEventIntegrationTest`를 OCI에서 실행했고 통과했다. V1/V2의 Redis 경쟁 테스트, V3/V4 공통 worker 테스트와 k6 pilot/원시 관측 단위 테스트도 통과했다. 회귀 실행 로그는 OCI 실험 루트의 `seat-cache-observations/regression-console.log`에 있다.
- 종료 전 `performance_schema.variables_by_thread`로 실험 앱 DB 세션 6개의 격리 수준 READ COMMITTED와 행 잠금 대기 제한 3초를 확인했다. 전용 Compose 프로젝트만 `stop`했고, 실행 중인 실험 컨테이너 0개를 확인했다. 이미지·데이터 볼륨·OCI 원자료 및 저장소의 요약을 보존했다.
