# Case E01 성능 검토

### Executive Summary

- **목적:** 보고된 3,000 VU 두 실행에서 B의 p95가 개선된 이유를 특정 설정 변경에 귀속할 수 있는지 평가한다. 두 실행이 동일 코드와 1,500석을 사용했다는 내용은 보고되었지만, 제공된 증거는 요약 표와 두 실행의 설정 및 run-level p95뿐이다. (`inputs/E01.md` 표·본문, `inputs/E01.json`의 `runs`)
- **관측:** B에서 보고된 여섯 p95가 모두 A보다 낮다. 그러나 admission 상한이 25/s에서 300/s로 바뀌었고 애플리케이션 및 MySQL의 CPU 제한도 함께 제거됐다. 따라서 어떤 단일 변경이 차이를 만들었는지는 이 비교로 분리할 수 없다. (`inputs/E01.md` 표, `inputs/E01.json`의 `runs[].config`·`runs[].statistics`)
- **판정:** **NEEDS_MORE_EVIDENCE.** 이 자료로는 B의 run-level p95가 더 낮았다고 기술할 수 있지만, 특정 설정의 인과 효과나 사용자 요구 충족을 결론 내릴 수 없다.

### Experiment Validity

| 항목 | 확인 내용 | 비교 영향 |
|---|---|---|
| 실행 간 설정 | Active permit 상한 200과 SSH 터널 12개는 동일하게 보고됨. Admission은 25/s→300/s, 앱 CPU 제한은 2 vCPU→제한 없음, MySQL CPU 제한은 1.25 vCPU→제한 없음. (`E01.md` 표; `E01.json`의 `runs[].config`) | 세 설정이 동시에 변해 원인 귀속이 불가능하다. B의 “제한 없음”은 실제 사용 가능 CPU량을 알려주지 않는다. |
| 코드 및 데이터 | 동일 코드와 1,500석 사용은 입력 설명에 보고됨. (`E01.md` 본문) | 커밋/이미지, 데이터 분포나 시드가 없어 독립 확인은 불가능하다. |
| 부하 모델 및 달성 부하 | 각 실행 3,000 VU라고 보고됨. (`E01.md` 본문) | 요청 도착률, 실제 시작·완료 수, 동시 실행 분포, 실패·재시도·드롭 수가 없다. VU 수만으로 실제 제공 부하가 같았다고 판단할 수 없다. 특히 admission 설정이 크게 다르다. |
| 실행 환경과 절차 | 터널 수 외에는 생성기 자원·위치, 실행 시간, warm-up/cache, 종속 서비스, worker/pool 설정, 시간대, 반복 횟수, 제외 기준이 제공되지 않음. (`E01.md`, `E01.json`) | 실행 간 부하 전달 경로가 같다는 제한된 정보만 확인된다. 환경·시간 효과를 배제할 수 없다. |
| 측정 경계 | Join, Status, 대기, 좌석 조회·선점, 결제 확인의 run-level p95가 제공됨. (`E01.json`의 `runs[].statistics`) | 각 지표의 시작/종료 이벤트가 정의되지 않았고 전체 사용자 여정의 E2E 표본은 없다. 독립된 stage p95를 더해 E2E p95로 볼 수 없다. |
| 분석기 진단 | `performance_review.py E01.json` 결과에서 `config_equal=false`, `histograms=[]`, `slo_checks=[]`, 각 실행 `counters={}`였다. 제한 사항은 run-level percentile을 합산/풀링하지 않음, 요약값만으로 event-level SLI를 제공하지 않음, 차이와 설정 변화가 인과를 증명하지 않음, 누락된 표본/이벤트/지표를 보정하지 않음이라고 명시됐다. | 입력에 없는 트래픽·오류·무결성·SLO 근거를 분석기가 만들어내지 않았다. (`bundle/skills/performance-review/scripts/performance_review.py` 출력) |

### SLO Evaluation

제공된 입력에는 latency, availability/error 또는 무결성 목표와 대상 모집단/기간이 없다. 그러므로 p95 차이는 관측값으로만 제시한다.

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Join p95 | Not provided | A 21.533 s; B 0.323 s | NO TARGET | `E01.json`, `runs[0..1].statistics.join_p95` |
| Status p95 | Not provided | A 8.661 s; B 1.128 s | NO TARGET | `E01.json`, `runs[0..1].statistics.status_p95` |
| 입장 대기 p95 | Not provided | A 153.974 s; B 74.183 s | NO TARGET | `E01.json`, `runs[0..1].statistics.queue_wait_p95` |
| 좌석 조회 p95 | Not provided | A 6.011 s; B 3.271 s | NO TARGET | `E01.json`, `runs[0..1].statistics.seat_read_p95` |
| 좌석 선점 p95 | Not provided | A 9.634 s; B 4.439 s | NO TARGET | `E01.json`, `runs[0..1].statistics.seat_reserve_p95` |
| 결제 확인 p95 | Not provided | A 10.677 s; B 4.606 s | NO TARGET | `E01.json`, `runs[0..1].statistics.payment_p95` |
| E2E latency / 오류율 / 데이터 무결성 | Not provided | E2E 표본·오류/타임아웃·좌석 판매/중복 결과 없음 | NOT EVALUABLE | `E01.json`에 E2E, 오류, 무결성 표본 또는 카운터가 없음; analyzer `counters={}` |

### Findings

1. **Severity: 결정적 — 여섯 보고 p95는 B에서 낮음.** A→B에서 Join 21.533→0.323초(분석기 비교값 기준 98.5% 감소), Status 8.661→1.128초(87.0%), 입장 대기 153.974→74.183초(51.8%), 좌석 조회 6.011→3.271초(45.6%), 좌석 선점 9.634→4.439초(53.9%), 결제 확인 10.677→4.606초(56.9%)로 보고됐다. (`E01.json`의 `runs[].statistics`; analyzer의 `comparisons[].metrics`) 이는 **서로 다른 두 실행의 요약 p95 차이**다. 반복 실행이나 원시 표본이 없으므로 풀링된 요청 p95 또는 통계적 재현성으로 해석할 수 없다. **수준: Observed.**

2. **Severity: 결정적 — 변경 원인은 식별되지 않음.** 같은 비교에서 admission 25→300/s, 앱 CPU 제한 2→제한 없음, DB CPU 제한 1.25→제한 없음이 함께 바뀌었다. (`E01.json`, analyzer의 `config_differences[].changed`) 각 변경은 개선을 설명할 수 있는 가설일 수 있으나, 현재 자료에는 원인을 판별할 메커니즘 계측이나 통제된 개입이 없다. **수준: Observed**(설정 동시 변경), 각 설정이 속도 차이를 일으켰다는 설명은 **Hypothesis**이며 검증되지 않았다.

3. **Severity: 높음 — 성능 요구와 시스템 결과를 평가할 증거가 부족함.** 지표별 목표, E2E latency, 제공/시작/완료 부하, 실패·타임아웃·재시도·드롭, 큐 추이, CPU/메모리/DB 대기 및 좌석 무결성 결과가 없다. 따라서 더 낮은 stage p95가 더 나은 사용자 경험·처리량 또는 무결성을 뜻하는지 확인할 수 없다. **수준: Observed**(입력에서 근거 부재); 실제 영향은 **미확인**이다.

### Trade-off

- **개선 방향으로 관측된 것:** B의 여섯 run-level p95가 모두 더 낮다. 분석기가 계산한 상대 변화는 위 Findings에 적었다. 이는 입력된 수치의 산술 비교다.
- **비용/위험:** B는 admission 한도를 12배로 높이고 앱과 MySQL의 CPU 제한을 없앴다. (`E01.json`, `runs[].config`) 실제 CPU 소비·비용·포화·오류·데이터 무결성은 측정되지 않아 추가 자원 비용이나 신뢰성 영향의 크기는 알 수 없다. 한도가 높아졌다고 처리량이 실제로 늘었다고 단정할 수도 없다.
- **미확인:** 처리량 및 완료량, 실패와 드롭, E2E latency, 좌석 결과, 복구 시간 자료가 없어 전체 시스템의 이득과 악화를 저울질할 수 없다.

### Decision

**NEEDS_MORE_EVIDENCE.** B가 해당 두 run-level 요약에서 낮은 p95를 보였다는 관측은 유효하지만, 세 설정이 동시에 변경됐고 실행 반복·실제 부하·오류·자원·무결성 자료가 없다. 따라서 특정 설정의 효과를 채택하거나 현재 구성보다 우월하다고 판정할 근거가 부족하다. SLO와 무결성 목표가 제공되지 않아 요구사항 통과/실패도 판단할 수 없다. 범위는 제공된 두 실행에 한정한다.

### Next Steps

1. **Admission 효과 분리**
   - **가설:** CPU 제한과 나머지 조건이 고정됐을 때 admission 25→300/s 변경이 보고된 지표와 사용자 여정의 latency를 바꾼다.
   - **변수:** `admission_per_s` 하나만 변경한다.
   - **통제:** A 조건(앱 2 vCPU, MySQL 1.25 vCPU, active permits 200, 동일 코드/데이터, 3,000 VU, 터널 12개)을 고정하고 기준 조건도 같은 실험 블록에서 반복한다. 같은 warm-up, duration, 생성기/환경, 제외 규칙을 사용한다.
   - **측정:** 각 stage와 요청 단위 E2E 표본, 제공·시작·완료율, 실패/타임아웃/재시도/드롭, admission/queue 깊이와 대기 시간, 자원 사용량 및 좌석 무결성.
   - **성공 조건:** 제공된 자료에 목표가 없으므로 수치형 pass 기준은 정할 수 없다. 실행 전에 기존 제품 SLO와 무결성 기준을 명시하고, 반복 결과가 해당 요구와 일치할 때만 효과를 주장한다.
   - **중단 조건:** 기존 SLO 또는 무결성 기준을 위반하면 해당 조건의 채택을 중지한다. 기준이 마련되지 않으면 결과는 관측된 비교로만 남긴다.

2. **CPU 제한 변경 분리**
   - **가설:** CPU 제한 완화가 admission 변화와 별개로 지표를 바꾼다.
   - **변수:** 앱 CPU 제한만 제거하는 실험과 MySQL CPU 제한만 제거하는 실험을 별도 실행한다(각 실행에서 변수 하나).
   - **통제:** 각각 A 설정을 기준으로 삼아 다른 CPU 한도, admission 25/s, permits 200, 코드/데이터, 부하·경로, 실행 절차를 고정하고 기준 실행을 반복한다.
   - **측정:** 1번과 같은 사용자 결과 및 트래픽·오류·큐·자원 지표를 수집하고, 앱 CPU/GC와 DB CPU/lock/pool wait를 시간 정렬해 기록한다.
   - **성공 조건 및 중단 조건:** 1번과 동일하게 기존 SLO·무결성 기준을 사전 명시한다. 현재 입력만으로는 임의의 개선율 기준을 만들지 않는다.

이 분리 실험에서 효과가 재현되면 마지막으로 B의 전체 조합을 반복 측정해 조합 효과와 자원/오류/무결성 trade-off를 확인한다. E2E 및 event-level 결과와 요구 기준이 없는 동안에는 성능 개선의 채택 결론을 내리지 않는다.
