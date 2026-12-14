# P6 최종 수용 범위

**개발과 실험을 종료했다.** 공용 Hikari 30개와 확정 Email Consumer 1개를 유지한다. 피크 지연과 1,000건/s 대량 Email의 p95는 SLO 미달로 기록했다.

마지막 실험은 예매·알림 커넥션 풀을 분리하는 대조와 확정 Email Consumer 1개·2개 대조로 한정했다. X=100, Y=300, 대량 Email Consumer 2개, Fake Gateway, OCI 4 vCPU 호스트와 앱·MySQL CPU 무제한을 유지했다. k6는 3,000 VU, 1,500석, 같은 시드와 30초 Join 분산을 사용했다. 매 실행에 새 좌석 fixture를 만들었으며 피크 트래픽은 Mac의 SSH 터널 12개를 거쳤다. [앞선 Relay 계측](../relay/decision.md) · [OCI 공용 풀](oci-shared.txt)

## 풀 격리 경계

| 구성 | Hikari 최대 연결 | 확정 Email Consumer |
| --- | ---: | ---: |
| 공용 풀 | 공용 30 | 1 |
| 분리 풀 | 예매 24 + 알림 6 | 1 |
| 분리 풀, Consumer 2개 | 예매 24 + 알림 6 | 2 |

하나의 JVM, Hibernate 매핑과 MySQL 스키마를 사용했다. Relay의 Claim·완료 저장, Email·SMS·인앱 Consumer와 알림 스케줄러만 알림 풀을 선택했다. 예매 확정·결제와 Outbox INSERT는 기존 트랜잭션에서 같이 커밋했다. 총 최소 유휴 연결도 이전과 같은 5개였다. 분리 실행은 공용 실행에서 발급한 3,000개 테스트 계정을 재사용했다. 계정 등록은 측정 전 준비 단계에서만 했다. [분리 JAR](oci-split-jar.txt)

RabbitMQ 3.13의 관리 API로 확정 Email 큐의 Ready, Unacked, Consumer Capacity 및 ACK 처리율을 표본 수집했다. Consumer Capacity는 큐가 메시지를 즉시 전달할 수 있었던 시간의 비율로 읽었다. 발행 완료 DB 기록부터 첫 Delivery 저장까지에는 브로커 경로와 애플리케이션 측 처리 시작 대기가 모두 포함된다. Hikari 획득 시간은 풀별 서버 히스토그램에서 부하 전후 차이를 읽었다. [RabbitMQ 3.13 지표 설명](https://www.rabbitmq.com/docs/3.13/prometheus)

## 마지막 피크 대조

| 지표 | 공용 30, Consumer 1개 | 분리 24/6, Consumer 1개 | 분리 24/6, Consumer 2개 | SLO |
| --- | ---: | ---: | ---: | ---: |
| Join p95 | 0.465초 | 1.426초 | 0.655초 | ≤0.5초 |
| Status p95 | 2.312초 | 2.215초 | 1.786초 | ≤0.2초 |
| 입장 대기 p95 | 90.850초 | 91.272초 | 135.909초 | ≤120초 |
| 좌석 조회 p95 | 1.243초 | 1.297초 | 1.489초 | ≤0.5초 |
| 좌석 선점 p95 | 2.383초 | 2.749초 | 2.360초 | ≤0.5초 |
| 결제 확인 p95 | 2.016초 | 2.911초 | 3.153초 | ≤1초 |
| 확정 Email p95 · p99 | 78.380초 · 79.351초 | 77.641초 · 78.818초 | 65.134초 · 66.387초 | ≤10초 · ≤60초 |
| 확정 SMS p95 | 45.862초 | 39.501초 | 53.253초 | ≤10초 |
| 예매 확정 및 채널 대사 | 913건 | 902건 | 916건 | 일치 |

세 실행 모두 3,000명 입장 및 여정 종결, 1,500석 판매, API 시스템 오류·대기열 시스템 오류·dropped iteration·정합성 위반 0건을 확인했다. 세 실행의 피크 지연 SLO는 미달했다. [공용 실행](shared-peak.json) · [분리 1개 실행](split-one-peak.json) · [분리 2개 실행](split-two-peak.json)

| 관측 지표 | 공용 30, Consumer 1개 | 분리 24/6, Consumer 1개 | 분리 24/6, Consumer 2개 |
| --- | ---: | ---: | ---: |
| 확정 Email Ready 최대 표본 | 461건 | 427건 | 98건 |
| 확정 Email Unacked 최대 표본 | 10건 | 10건 | 20건 |
| Ready가 1건 이상일 때 Consumer Capacity 표본 중앙값 | 0.049% | 0.060% | 0.094% |
| 피크 중 확정 Email ACK 처리율 최대 표본 | 34.6건/s | 28.4건/s | 32.0건/s |
| Hikari 연결 획득 p95 버킷 상한 | 공용 357.914ms | 예매 536.871ms · 알림 55.924ms | 예매 715.828ms · 알림 89.478ms |

풀 분리만 적용한 실행에서는 확정 Email p95가 0.739초 줄었고 좌석 선점 p95가 0.366초 늘었다. 같은 분리 풀에서 Consumer를 2개로 늘리면 확정 Email Ready 최대 표본과 첫 Delivery 저장 전 지연이 줄었다. 발행 완료 기록→첫 Delivery 저장 p95는 55.382초에서 24.525초로 줄었고, 이벤트 생성→발행 완료 기록 p95는 39.208초에서 52.741초로 늘었다. Consumer Capacity와 ACK 처리율은 표본이며, 단일 실행으로 각 설정과 지연 변화의 인과나 운영 처리량의 상한을 확정하기는 어렵다. Consumer 2개 대조에는 24/6 분리 풀을 사용했다. [집계와 풀 표본](comparison.json) · [구간별 DB 대사](peak-delivery-stages.json)

## 같은 OCI에서 확인한 수용 범위

| 조건 | 확인된 범위 |
| --- | --- |
| 정상 예매 | 8 Journey/s × 40초를 세 차례 실행해 예매와 확정 알림 SLO 통과 |
| 인앱 팬아웃 병렬 | 8 Journey/s × 40초의 예매와 병렬로 10,000개 인앱 알림 생성. 예매 SLO와 대상 대사 통과 |
| 예매와 합성 Email 300건/s × 40초 | 확정 Email p95 0.411초. 대량 12,000건 수락. 기본 환경에서 좌석 조회와 선점 p95 미달 |
| 예매와 합성 Email 1,000건/s × 40초 | 예매와 확정 Email SLO 통과. 대량 40,000건 수락. 대량 Email p95 308.792초로 목표 300초 미달 |

정상과 팬아웃은 앞선 OCI P6 통합 실행, 병렬 Email은 확정·대량 큐를 분리한 뒤 공용 풀과 리스너 1개·2개에서 나온 결과다. 각 성능 수치는 해당 부하 시간과 데이터 조건에 해당한다. [OCI 통합 검증](../decision.md) · [큐 분리 대조](../follow-up/decision.md)

피크 기준은 X=100 실험에서 확인한 3,000명 여정 종결과 재고·채널 정합성까지다. 피크 지연 SLO, 기존 핫스팟 공개 경로, 운영 Email/SMS 실발송 및 실제 수신은 각각 미달 또는 미검증 상태로 남겼다. 이번 Email 수락 경계는 Fake Gateway 이후 DB `ACCEPTED` 커밋이다.

실험용 DataSource 코드와 검증 테스트는 압축본의 `experiment/pool-isolation.patch`에 보관했다. 상태 쓰기와 처리 보장을 유지한 공용 풀 코드에서 Gradle 회귀를 재검증했다. OCI 격리 컨테이너를 중지하고 증거 DB와 브로커를 보존했다. [실험 환경 종료 상태](oci-end-state.txt) · [원시 증거 및 실험 코드](p6-closure-evidence.tar.gz) · [SHA-256](p6-closure-evidence.sha256)
