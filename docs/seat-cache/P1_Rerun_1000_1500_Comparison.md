# V0~V4 성능 재측정 종합 · 1,000석 / 1,500명

## 범위와 집계법

V0~V4의 5개 전략을 RR/RC에서 각각 3회씩 실행했다(총 30회). 각 fixture는 좌석 1,000개, 참가자 여정 1,500개다. `SEAT_UNAVAILABLE`이면 사용자가 포기하지 않고 좌석을 바꿔 계속 시도했다. 성공 p95는 예매 완료 여정의 client E2E 시간이고, 좌석 지도 p95와 여정 시스템 오류를 별도 집계했다.

표는 격리 수준과 전략별 3개 실행 값의 중앙값이다. 괄호는 시스템 오류 여정의 관측 범위다. 중앙값은 정상 분포를 보장하지 않으므로 각 반복 결과는 V0~V4 Exec에서 확인한다. MySQL Counter는 실행 구간 전후의 sampled global Counter delta이고 좌석 테이블 단독 수치가 아니다. Redis hit ratio도 별도 좌석 Redis의 keyspace hit/miss delta로 계산했다.

## 주요 비교

| 전략 | 격리 | 성공 예매 p95 (ms) | seat-map p95 (ms) | 시스템 오류 여정 median (range) | MySQL `Com_select` / `Innodb_rows_read` / `Com_update` median | 좌석 Redis hit ratio median | 최대 미확정 `LOCKED` 좌석 | Write-back pending / drain |
|---|---|---:|---:|---:|---:|---:|---:|---|
| V0 No Cache | RR | 20,768 | 6,583 | 189 (0–233) | 17,587 / 1,959k / 5,956 | N/A | 89 | N/A |
| V0 No Cache | RC | 15,036 | 7,106 | 1 (0–251) | 17,177 / 1,846k / 5,794 | N/A | 113 | N/A |
| V1 Cache-Aside | RR | 16,968 | 10,129 | 29 (0–273) | 16,076 / 430k / 5,938 | 63.3% | 0 | N/A |
| V1 Cache-Aside | RC | 14,250 | 13,182 | 52 (4–212) | 15,654 / 470k / 5,820 | 62.0% | 0 | N/A |
| V2 Write-Through | RR | 17,776 | 7,161 | 0 (0–229) | 16,336 / 152k / 6,046 | 77.1% | 0 | N/A |
| V2 Write-Through | RC | 14,386 | 7,764 | 0 (0–220) | 16,147 / 144k / 6,029 | 77.2% | 0 | N/A |
| V3 Write-Back | RR | 15,668 | 15,001 | 136 (93–345) | 20,294 / 951k / 4,904 | 61.4% | 0 | 663–709 / 72–77 s |
| V3 Write-Back | RC | 14,704 | 15,001 | 125 (83–335) | 20,502 / 918k / 4,936 | 61.9% | 0 | 700–732 / 76–80 s |
| V4 Coalescing | RR | 16,008 | 15,000 | 141 (101–370) | 19,467 / 915k / 4,732 | 63.0% | 41 | 0 / 0.09 s |
| V4 Coalescing | RC | 16,448 | 15,001 | 148 (122–383) | 19,601 / 998k / 4,826 | 62.2% | 0 | 0 / 0.09 s |

`LOCKED`은 확정 판매가 아니다. V0의 일부 실행과 V4 RR에서 결제 미완료 reservation이 잠금 상태로 남았다. 좌석 수량 점유와 확정 판매를 구분해 읽어야 한다. V4의 확인 시점 pending이 0이어도 RR worker batch 실패 Counter가 회차별 16/39/50 증가했다. [V4 Exec](P1_Rerun_1000_1500_V4_Exec.md)에 별도 기록했다.

## 관측된 자원 변화

- V1~V4의 Redis hit ratio는 V2가 가장 높았지만, 가장 높은 hit ratio가 API 지연을 일관되게 낮추지는 않았다. V1/V2의 seat-map p95 반복 범위는 6.96~15.01초, V3/V4는 약 15초로 timeout 근처였다. V0은 약 6.46~7.20초 범위였다.
- V1/V2에서 `Innodb_rows_read` 중앙값은 V0보다 낮았다. V3/V4는 약 0.9~1.0M 행을 읽었다. `Com_select`, row reads, logical buffer pool reads, physical buffer pool reads, device I/O는 서로 다른 양이다.
- V3는 load 후 수백 건의 projection 작업이 남아 drain까지 대략 1분 넘게 걸렸다. V4는 부하 종료 시 queue가 비어 있었고 관측 drain은 약 0.09초였지만, RR batch 실패가 반복됐다. worker 적용 지연이 API 창 밖으로 밀리지 않도록 작업 완료·오류 지표까지 포함해 읽는다.
- V0~V4 반복 중 Tomcat busy thread가 200에 닿았고 Hikari pending도 여러 번 관측됐다. V4 RR은 pending peak 44였다. API timeout과 앱 포화가 전략 간 성공 p95를 왜곡할 수 있다.
- seat Redis eviction은 V1~V4 모두 0이었다. 앱/좌석 Redis/DB/부하 생성기가 한 OCI host에서 실행되어 iostat은 공용 host 장치 통계다. MySQL과 Redis별 storage I/O를 분리해 비교할 수 없고, 현재 표에는 장치별 지표를 포함하지 않는다.

## 지금까지 말할 수 있는 점

이번 부하에서 모든 실행이 여정 분류를 완료하고 DB inventory audit의 좌석 중복 초과판매가 0건으로 관측됐다. 이는 fault tolerance 통과 판정은 아니다. V0~V4 모두 재선택 부하에서 시스템 오류가 반복됐고, 일부 실행에서 미완료 선점도 남았다. V4 RR worker batch 실패와 결제 검증 5xx의 예외 원인은 실행 자료에 stack trace가 없어 미해결이다.

성능만 보면 V0의 seat-map p95와 구성 단순성이 유리한 초기 후보이고, V1/V2는 DB row read를 줄이면서 반복별 지연 편차가 크며, V3/V4는 write-back 운영 비용과 사용자 read path 지연을 함께 감당해야 한다. 현재 자료만으로 최종 아키텍처를 선정하지 않는다. 장애 시 핵심 원장 보존, Redis/DB 복구, stale cache와 예약 만료, V4 RR worker 실패 원인을 확인한 뒤 평가한다.

## 측정 한계와 계측 결함

- 세 반복만 있어 중앙값과 범위는 비교 요약이며 통계적 보증이 아니다. 격리 그룹별 시스템 오류 원인이 달라 RR/RC 차이를 격리 수준 효과로만 해석할 수 없다.
- API 사후 inventory GET은 매 실행 HTTP 403으로 실패했다. 최종 정합성은 별도 성공한 MySQL snapshot에서 검증했다. 성능 구간 안의 seat-map 403으로 보지 않는다.
- V4 RR worker batch 실패 Counter는 추출했지만 stack trace는 개별 run artifact에 저장되지 않았다. 로그 수집 부족으로 인과 판별이 막혔다.
- Redis AOF는 꺼져 있었다. 정상 성능 실험은 Redis crash durability 또는 Redis data loss 복구 증거가 아니다.
- OCI host disk I/O는 통합 raw sample에 보존했지만 서비스별로 나눌 수 없다. mysql host / OCI host / DB lock wait 일부 collector도 수집되지 않았다.

## 추적 링크

- [재측정 Plan](P1_Rerun_1000_1500_Plan.md)
- [V0 Exec](P1_Rerun_1000_1500_Exec.md)
- [V1 Exec](P1_Rerun_1000_1500_V1_Exec.md)
- [V2 Exec](P1_Rerun_1000_1500_V2_Exec.md)
- [V3 Exec](P1_Rerun_1000_1500_V3_Exec.md)
- [V4 Exec](P1_Rerun_1000_1500_V4_Exec.md)
- OCI 원자료: `/home/ubuntu/imticket-seat-cache-lab/k6/results/` 및 `/home/ubuntu/imticket-seat-cache-lab/seat-cache-observations/`

## 다음 단계

성능 단계가 끝났다. 장애 내성 프로젝트는 먼저 버전별 코드 경로와 시험 가능한 경계를 분석하고, 동일한 저장소/하드웨어가 아닌 이 전용 OCI Compose 프로젝트에서 복제 가능한 fault workload로 시작한다. 근거를 얻지 못한 품질 항목은 점수나 합격으로 대체하지 않는다.
