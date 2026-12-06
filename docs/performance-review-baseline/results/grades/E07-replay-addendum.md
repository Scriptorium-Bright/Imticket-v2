# E07 채점 보충 — C-arm helper replay

기존 [E07 채점 보고서](/private/tmp/performance-review-evaluation/grades/E07.md)의 입력 전용 점수표와 다른 arm 점수, 기대 key는 그대로 둔다. 아래는 C-arm의 helper/analyzer 주장만 별도로 재검토한 결과다.

## 증거 범위와 출처 한계

대조한 자료는 원본 중립 입력 `datasets/E07.md` 및 `datasets/E07.json`, 그리고 `experiments/performance-review-baseline/results/P4/C/helper-replay/E07.json`이다. 사용자가 알려준 대로 replay는 채점 뒤 같은 체크인 helper와 입력으로 생성된 결정론적 출력이며, 원래 각 C 응답의 stdout은 아니다.

따라서 replay는 helper가 해당 입력에 대해 같은 출력을 재현한다는 점을 뒷받침한다. 각 C 응답이 작성될 당시 실제로 helper를 실행했거나 그 stdout을 참조했다는 사실까지 입증하지 않는다. 아래의 replay 보정 점수는 **출력 내용의 재현 가능성**을 반영하며, 원래 실행 출처의 확정으로 읽어서는 안 된다.

## 반복별 대조

### C r01

기존 보고서에서 helper/analyzer 관련 미지원 claim 7개로 센 항목 중, 다음 6개 내용은 replay와 일치한다.

- `comparisons`, `config_differences`, `histograms`, `reported_value_checks`, `slo_checks`가 빈 배열이다.
- `limitations`의 네 항목이 출력에 있다: run 간 percentile 미합산, 요약 SLO만으로 event-level SLI 비율을 제공하지 않음, 차이/설정 변경만으로 인과를 입증하지 않음, 누락 sample/event/metric을 대치하지 않음.
- 6개 reconciliation 중 3개는 `match=false`, 3개는 `match=true`다. Gateway `-1`, SMS `-1`, in-app `0`, reserved 대 k6 `-23`, seat violation `0`, missing applied payment `0` 값도 일치한다.

남는 문제는 출처와 범위다. C r01의 출처 표기는 중립 입력 `E07.json`에 `runs[0].metrics={}` 및 `slo_checks=[]`가 있는 것처럼 읽힐 수 있지만, 원본 JSON에는 두 필드가 없다. replay에는 `run_summaries[0].metrics={}`와 최상위 `slo_checks=[]`가 있다. 그러므로 측정 sample/성능 SLO 결과가 없다는 실질 판단은 replay와 맞지만, 원본 입력에 대한 정확한 경로·출처 주장은 부정확하다. 또한 replay는 r01 당시 실제 helper 실행을 확인하지 않는다.

**Replay 보정:** 사건 claim 10개와 replay로 일치 확인한 helper-content claim 6개를 지지한다. Evidence는 **16/18**, Unsupported Claims는 **2건**으로 보정한다: (1) `metrics`/`slo_checks`를 원본 입력 필드로 읽히게 한 출처·경로 claim, (2) 원래 C r01 실행에서 helper가 실제 호출됐다는 출처 귀속. 기존 7건 중 helper-content 6건은 replay에서 확인됐다.

### C r02

기존 helper/analyzer 미지원 claim 7개 중 6개 내용이 replay와 일치한다.

- `comparisons`, `config_differences`, `histograms`, `reported_value_checks`, `slo_checks`가 비어 있다.
- percentile 미합산, 요약만으로 event-level SLI를 만들지 않음, 관측 차이/설정만으로 인과를 입증하지 않음, 누락 데이터 비대치라는 네 제한이 replay의 `limitations`와 일치한다.
- 6개 reconciliation 중 3개 일치·3개 불일치이며, 각 이름과 수치는 C r02의 표와 맞는다.

C r02의 SLO 표는 `runs[0].metrics`가 빈 객체라고 적었지만, 중립 입력 JSON에는 그 키가 없다. replay의 해당 값은 `run_summaries[0].metrics={}`다. 따라서 값의 의미는 replay에서 재현되나 인용된 원본 입력 경로는 부정확하다. 또한 replay만으로 원래 C r02가 helper를 실행했는지는 알 수 없다.

**Replay 보정:** Evidence **16/18**, Unsupported Claims **2건**: (1) `metrics`를 원본 입력 필드로 읽히게 한 출처·경로 claim, (2) 원래 C r02 실행에서 helper가 실제 호출됐다는 출처 귀속. 기존 7건 중 helper-content 6건은 replay에서 확인됐다.

### C r03

기존 helper/analyzer 미지원 claim 6개 전부의 내용이 replay와 일치한다.

- `comparisons`, `config_differences`, `histograms`, `slo_checks`, `reported_value_checks`가 비어 있다.
- 누락 데이터를 대치하지 않는다는 제한과 percentile 미합산, 요약만으로 event-level SLI를 만들지 않음, 관측 차이만으로 인과를 입증하지 않는다는 제한이 replay의 `limitations`에 있다.
- 6개 reconciliation 결과가 C r03에 적힌 `-1`, `-1`, `0`, `-23`, `0`, `0` 및 match 상태와 일치한다.

이 반복에서는 중립 입력에 없는 `runs[0].metrics={}`라는 별도 경로 주장을 찾지 못했다. 남는 한계는 provenance다: replay는 원래 C r03 작성 중 helper가 실행됐다는 증거가 아니다.

**Replay 보정:** Evidence **16/17**, Unsupported Claims **1건**: 원래 C r03 실행에서 helper가 실제 호출됐다는 출처 귀속. 기존 6개 helper-content claim은 모두 replay에서 확인됐다.

## C-arm replay 보정 점수

| 반복 | 기존 입력 전용 Evidence | Replay 보정 Evidence | Replay 보정 Unsupported Claims | replay로 확인된 helper-content claim |
|---|---:|---:|---:|---:|
| C r01 | 10/17 | 16/18 | 2 | 6/7 |
| C r02 | 10/17 | 16/18 | 2 | 6/7 |
| C r03 | 10/16 | 16/17 | 1 | 6/6 |

보정 분모는 기존 직접 근거 claim 10개, replay가 내용상 확인한 helper claim 6개, 그리고 반복별 잔여 출처/경로 claim으로 구성했다. 이 점수는 C 반복의 내용 재현성만 반영한다. `NEEDS_MORE_EVIDENCE` 판단, 기대 key, Finding Recall, SLO, Calculation, Decision, A/B 점수는 변경하지 않는다.
