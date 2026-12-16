# V0–V4 성능 비교 · 1,000석 / 1,500명

## 방법

각 전략을 RR/RC에서 3회씩 실행했다. 좌석 점유 충돌은 같은 사용자 여정 안에서 다른 좌석을 골라 계속 시도한다. `SEAT_UNAVAILABLE`은 업무 충돌로 집계하고, seat-map timeout·payment 5xx 등 시스템 실패는 별도 집계했다. 아래 값은 세 회차의 중앙값이고, 시스템 실패 수는 중앙값(최솟값–최댓값)이다. 캐시가 아닌 대기열 Redis는 모든 전략에서 유지했다.

## 결과

| 버전 | 격리 | 성공 예매 p95 ms | seat-map p95 ms | 시스템 오류 여정 중앙값 (범위) | MySQL SELECT / rows read / UPDATE | 좌석 Redis hit ratio | write-back 대기/배출 |
|---|---|---:|---:|---:|---:|---:|---|
| V0 | RR | 20,768 | 6,583 | 189 (0–233) | 17,587 / 1.959M / 5,956 | N/A | N/A |
| V0 | RC | 15,036 | 7,106 | 1 (0–251) | 17,177 / 1.846M / 5,794 | N/A | N/A |
| V1 | RR | 16,968 | 10,129 | 29 (0–273) | 16,076 / 430k / 5,938 | 63.3% | N/A |
| V1 | RC | 14,250 | 13,182 | 52 (4–212) | 15,654 / 470k / 5,820 | 62.0% | N/A |
| V2 | RR | 17,776 | 7,161 | 0 (0–229) | 16,336 / 152k / 6,046 | 77.1% | N/A |
| V2 | RC | 14,386 | 7,764 | 0 (0–220) | 16,147 / 144k / 6,029 | 77.2% | N/A |
| V3 | RR | 15,668 | 15,001 | 136 (93–345) | 20,294 / 951k / 4,904 | 61.4% | 663–709 / 72–77 s |
| V3 | RC | 14,704 | 15,001 | 125 (83–335) | 20,502 / 918k / 4,936 | 61.9% | 700–732 / 76–80 s |
| V4 | RR | 16,008 | 15,000 | 141 (101–370) | 19,467 / 915k / 4,732 | 63.0% | pending 0 / ~0.09 s; worker failures 16/39/50 |
| V4 | RC | 16,448 | 15,001 | 148 (122–383) | 19,601 / 998k / 4,826 | 62.2% | pending 0 / ~0.09 s |

`LOCKED` 좌석은 확정 판매가 아니다. 모든 전략에서 inventory audit상 중복 초과판매는 0건이었지만, 이는 fault tolerance 통과 증거가 아니다. V0와 V4 RR 일부 회차에는 결제 미완료 LOCKED 좌석이 남았다. API inventory 사후 GET은 403이었고, 최종 정합성은 MySQL read-only snapshot으로 확인했다.

## 해석과 한계

- V1/V2는 V0보다 `Innodb_rows_read` 중앙값이 낮았다. V2의 hit ratio가 가장 높았지만 성공 p95의 최저값은 V1 RC였다.
- V3/V4는 MySQL `Com_update`를 줄이는 경향을 보였지만 seat-map p95가 timeout 한도인 약 15초에 붙고 시스템 실패가 많았다. V3는 종료 후 작업 수백 건을 1분 이상 배출했다.
- V4 RR은 queue가 비어 있었어도 batch failure counter가 반복 증가했다. counter와 API 성공률만으로 원인을 판단할 수 없어 stack trace 재수집 중이다.
- 3회 중앙값/범위는 통계적 보증이 아니다. 한 OCI host에서 앱과 k6가 함께 실행되어 자원 경합이 있었고, 장치 I/O를 서비스별로 귀속할 수 없다.
- MySQL counter는 구간 전후의 global delta다. SQL 실행, buffer-pool access, 물리 disk I/O는 서로 다른 지표다.

## 실행 자료

- [전체 P1 재측정 Exec](../../seat-cache/P1_Rerun_1000_1500_Comparison.md)
- 버전별: [V0](../../seat-cache/P1_Rerun_1000_1500_Exec.md), [V1](../../seat-cache/P1_Rerun_1000_1500_V1_Exec.md), [V2](../../seat-cache/P1_Rerun_1000_1500_V2_Exec.md), [V3](../../seat-cache/P1_Rerun_1000_1500_V3_Exec.md), [V4](../../seat-cache/P1_Rerun_1000_1500_V4_Exec.md)
- OCI 원자료는 `/home/ubuntu/imticket-seat-cache-lab/k6/results/`와 `seat-cache-observations/`에 보존되어 있다.
