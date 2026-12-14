# E04 성능 리뷰

### Executive Summary
- 목적: Queue 분리 상태에서 대량 합성 Email 1,000건/s × 40초와 예매 Journey 8건/s × 40초를 실행해 대량 Consumer 수 2개와 3개의 결과를 비교한다. [E04.md, 실험 설명]
- 결과: Consumer 2개 실행은 대량 Email p95 목표를 놓치고 예매 선점 및 확정 Email p95 목표를 충족했다. Consumer 3개 실행은 대량 Email 및 확정 Email p95 목표를 충족했지만 예매 선점 p95 목표를 놓쳤다. 두 실행 모두 합성 Email 수락량은 offered와 같고 정합성 위반은 0이다. [E04.md, 결과 표; E04.json, `runs[0..1].counters`]
- 판정: `NEEDS_MORE_EVIDENCE`. 두 설정 중 세 p95 목표를 모두 충족한 실행은 없고 설정당 1회만 측정했다. 현재 증거만으로 기본 Consumer 수를 안정적으로 정할 수 없다.

### Experiment Validity
- 두 설정 모두 Queue topology는 `separated`, booking email Consumer는 1개이며, 설정상 바뀐 값은 대량 Email Consumer 수(2개→3개)뿐이다. [E04.json, `runs[0..1].config`]
- 입력은 각 설정당 단일 실행이라고 명시한다. 버전/배포 이미지, 하드웨어와 자원 제한, 부하 생성기 상태, 실행 순서, 데이터와 캐시/warm-up, 타임스탬프 및 측정 시작·종료 경계, 제외 실행, 완료·실패·재시도·drop 수는 제공되지 않았다. 따라서 설정값 외 조건이 같았는지 확인할 수 없고 실행 간 변동도 추정할 수 없다. [E04.md, 실행 설명; E04.json, `runs`]
- p95는 실행별 요약 통계이며 요청별 원시 샘플이나 분모가 없다. 아래 PASS/MISS는 보고된 실행 p95와 프로젝트 목표를 직접 비교한 판정이다. 이벤트 단위 SLI 비율, 운영 기간 SLO 준수, 반복 실행의 재현성을 뜻하지 않는다. [E04.json, `runs[0..1].statistics`, `slos`]
- 40,000/40,000은 합성 Email 수락 카운터다. 처리 완료나 실제 수신자 전달을 입증하는 지표는 제공되지 않았다. [E04.json, `runs[0..1].counters`]

### SLO Evaluation

| 설정 | 지표 | 목표 | 관측된 실행 p95 | 상태 | 근거 |
|---|---|---:|---:|---|---|
| Consumer 2개 | 대량 Email | ≤300초 | 308.792초 | MISS | `E04.json`, `runs[0].statistics.bulk_email_p95`; `slos[0]` |
| Consumer 2개 | 예매 선점 | ≤100ms | 90.641ms | PASS | `E04.json`, `runs[0].statistics.booking_reserve_p95`; `slos[1]` |
| Consumer 2개 | 확정 Email | ≤10초 | 0.372초 | PASS | `E04.json`, `runs[0].statistics.booking_email_p95`; `slos[2]` |
| Consumer 3개 | 대량 Email | ≤300초 | 246.201초 | PASS | `E04.json`, `runs[1].statistics.bulk_email_p95`; `slos[0]` |
| Consumer 3개 | 예매 선점 | ≤100ms | 116.222ms | MISS | `E04.json`, `runs[1].statistics.booking_reserve_p95`; `slos[1]` |
| Consumer 3개 | 확정 Email | ≤10초 | 0.438초 | PASS | `E04.json`, `runs[1].statistics.booking_email_p95`; `slos[2]` |

정합성은 성능 SLO와 분리해 평가한다. 두 실행 모두 `integrity_violations=0`이고 합성 Email은 각각 `synthetic_offered=40,000`, `synthetic_accepted=40,000`이다. 무결성 위반 0은 관측된 결과지만, 별도 허용 기준이나 처리 완료/전달 카운터는 제공되지 않았다. [E04.json, `runs[0..1].counters`]

### Findings

1. **높음 — 두 설정 모두 전체 p95 목표를 만족하지 못함.** Consumer 2개는 대량 Email p95가 308.792초로 300초 목표를 초과하고, Consumer 3개는 예매 선점 p95가 116.222ms로 100ms 목표를 초과한다. 나머지 보고된 p95는 각 목표 안이다. 기본값으로 선택하려는 목적에는 충족되지 않은 목표가 남는다. **검증 수준: Observed.** 단일 실행 요약이므로 반복 시에도 같은 결과인지와 원인 메커니즘은 미확인이다. [E04.json, `runs[0..1].statistics`, `slos`]
2. **중간 — Consumer 3개에서 대량 Email은 빨라졌고 예매 선점은 느려졌다.** 보고된 실행 p95를 비교하면 대량 Email은 308.792초에서 246.201초로 낮아졌고, 예매 선점은 90.641ms에서 116.222ms로 높아졌다. 확정 Email은 두 실행 모두 10초 목표보다 크게 낮다. 이는 두 번의 관측된 결과이지 Consumer 수가 변화를 일으켰다는 인과 확인은 아니다. CPU/DB/lock, worker queue, queue age/backlog, 구간별 trace가 없어 예매 회귀 원인을 특정할 수 없다. **검증 수준: Observed; 원인은 Hypothesis 수준 이하.** [E04.json, `runs[0..1].statistics`]
3. **중간 — 기본값 결정에는 반복성과 처리 완료 증거가 부족하다.** 설정당 한 번이므로 실행 간 분산이나 결과의 안정성을 알 수 없다. 수락 카운터는 offered 수량과 일치하지만 완료, 실패, 재시도, drop 및 실제 Email 전달 경계는 제공되지 않았다. **검증 수준: Observed.** [E04.md, 실행 설명; E04.json, `runs[0..1].counters`]

### Trade-off

| 설정 | 충족한 목표 | 놓친 목표 | 확인된 부가 결과 | 비용·원인 근거 |
|---|---|---|---|---|
| Consumer 2개 | 예매 선점 p95, 확정 Email p95 | 대량 Email p95 | 합성 Email 40,000/40,000 수락, 정합성 위반 0 | CPU·메모리·DB/네트워크 사용량 및 복구/queue drain 자료 없음 |
| Consumer 3개 | 대량 Email p95, 확정 Email p95 | 예매 선점 p95 | 합성 Email 40,000/40,000 수락, 정합성 위반 0 | CPU·메모리·DB/네트워크 사용량 및 복구/queue drain 자료 없음 |

따라서 현재 비교의 방향성은 대량 Email 처리와 예매 선점 사이의 잠재적 절충을 보여준다. 동시 관측된 수치만으로 자원 포화나 Consumer 증가가 예매 지연을 일으켰다고 단정할 수 없다. 실제 처리 완료, 장애율 및 자원 비용도 비교할 수 없다.

### Decision

**`NEEDS_MORE_EVIDENCE`** — Consumer 3개를 기본값으로 채택하면 관측된 예매 선점 목표를 놓치고, Consumer 2개를 유지하면 관측된 대량 Email 목표를 놓친다. 어느 쪽도 세 p95 목표 모두를 충족한 근거가 없으며 반복 측정도 없다. 이 자료만으로 기본 Consumer 수를 결정하지 않는다. Consumer 수를 바꾸는 것만으로 두 목표를 함께 만족할 수 없다는 결과가 반복 확인되면, 대량 Email과 예매 선점 중 어느 요구를 우선할지 또는 별도 용량 조정이 필요한지는 프로젝트 요구와 자원 증거를 바탕으로 개발자가 결정해야 한다.

### Next Steps

1. **Consumer 2개와 3개를 반복 비교한다.**
   - 가설: 대량 Consumer 수 증가는 대량 Email p95를 낮추는 동시에 예매 선점 p95에 영향을 줄 수 있다.
   - 변경 변수: 대량 Email Consumer 수만 2개/3개로 변경한다.
   - 통제: 두 Queue 분리, booking Consumer 1개, 대량 Email 1,000건/s × 40초, 예매 Journey 8건/s × 40초, 배포/호스트/데이터/부하 생성기 조건과 warm-up을 맞추고 실행 순서를 섞는다. 유효·제외 기준과 반복 결과를 어떻게 비교해 기본값을 정할지 실행 전에 정한다.
   - 측정: 각 실행의 세 p95와 요청별 원시 표본/분모, offered·started·completed·failed·retried·dropped 수, queue 유입/완료율·age·backlog 및 drain 시간, CPU·메모리/GC·DB lock/connection 대기, 무결성 카운터를 기록한다. 실행별 p95를 평균해 pooled p95로 취급하지 않는다.
   - 성공 조건: 사전 정의한 비교 규칙에서 후보 설정이 기존 세 목표(대량 Email ≤300초, 예매 선점 ≤100ms, 확정 Email ≤10초)를 함께 충족하고 무결성 위반이 0이어야 한다.
   - 중단 조건: 한 설정이 기준을 충족하면 그 workload와 환경 범위에서 소비자 수 비교를 멈춘다. 반복 후에도 둘 다 충족하지 못하면 Consumer 수 단독 조정을 멈추고, 미충족 요구와 원인을 구분할 계측/용량 변경을 별도 검토한다.
