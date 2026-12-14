# Performance Review Skill 비교 평가 분석

## Executive Summary

10개 케이스의 P4 A/B/C 각 3회 출력과 P1 A 기준선 30회를 채점했다. P4 B는 Finding Recall 156/156, Evidence Accuracy 214/215였고 P4 A는 153/156, 217/220이었다. 케이스 가중치와 출력이 만든 claim 수가 달라 이 수치는 설명적이다. P1 기준선은 JSON sidecar를 받지 않아 P4 A와 차이를 Skill 효과라고 부를 수 없다.

P4 C의 입력 전용 Evidence 211/323은 helper 출력 내용을 scorer가 보지 않은 평가 경계가 포함된 점수다. 동일 helper/input 사후 replay에서는 다수 도구 주장 내용이 맞았으나, 원래 task가 그 helper를 실제 실행했다는 출처 증거는 없다. 따라서 helper 유용성의 정확도를 이 한 숫자로 결론 내릴 수 없다.

Skill은 분석 순서와 보고 구조를 더 일관되게 만들었고 P4 B에서 기대 finding 누락이 없었다. 그러나 일반 A도 대부분의 케이스를 정확히 처리했다. 품질 향상은 소폭이거나 케이스 의존적이며, Skill 적용 task의 중앙 경과시간은 크게 늘었다. Helper는 계산 정합성에서 뚜렷한 추가 이득을 보이지 않았다. 현 버전은 재사용 가능한 절차로 유지하고, helper는 구조화된 입력이 있을 때 선택적으로 쓴다. 다음 개선은 더 긴 성능 분석 프롬프트가 아니라 도구 stdout/hash를 결과와 함께 보존하는 것이다.

## 직접 비교 범위

- 직접 arm 비교: P4 A 일반 요청, B Skill, C Skill+helper. 동일 10 case input Markdown+JSON, 각 3개 새 task.
- 사전 기준선: P1 A 일반 요청 30 task. P1은 Markdown만 받아 P4 arms와 입력이 다르므로 직접 효과 비교에 합산하지 않는다.
- 각 케이스 채점 파일에는 기대 key, 근거, 판정과 metric별 분모가 있다. Aggregate CSV는 이 case-level 점수의 단순 합이다.

## 주요 결과

### A에서 B

- Finding Recall: 153/156 → 156/156. 세 건 차이는 E03의 1 key 누락이 없어졌기 때문이다.
- Evidence Accuracy: 217/220 → 214/215. 비율은 98.6% → 99.5%로 소폭 증가했다.
- SLO scoring: P4 A 198/198(24개 출력에서 numeric score), B 214/216(27개 출력). 출력별 SLO 분모 차이가 있으므로 같은 수의 판정 단위 비교가 아니다.
- Calculation: 두 arm 모두 채점 가능한 계산은 모두 맞았다. A 185/185, B 132/132; B는 5개 출력에서 N/A.
- Decision: 각 arm의 case-weighted 42/42 accepted decisions.
- P4 B의 median elapsed time 139.745s는 P4 A의 43.806s보다 약 3.19배 길다. 이는 task 전체 벽시계 시간이며 token이나 추론시간 비교가 아니다.

### B에서 C

- Finding Recall은 양쪽 모두 156/156이다.
- 계산이 채점된 모든 출력에서 숫자 오류가 없었다(B 132/132, C 189/189). 계산 가능한 output 수와 claim 수가 같지 않아 이를 helper의 추가 정확도 개선으로 볼 수 없다.
- C의 input-only Evidence score는 helper diagnostics를 포함하는 반복에서 크게 낮아졌다. 사후 replay addendum은 많은 diagnostic 내용 주장이 현재 helper의 동일 입력 실행 결과와 맞음을 확인했다. original stdout가 없어 task 당시 호출 여부나 명시적 exit-code claim은 검증되지 않았다.
- P4 C median task wall time 144.779s는 P4 A의 약 3.31배, B보다 약 3.6% 길다. helper 실행 비용뿐 아니라 더 긴 리뷰와 도구 접근 시간이 포함된다.
- 따라서 P4에서 C가 B보다 전반적으로 낫다는 일관된 근거를 얻지 못했다. helper는 수치 검산·누락 대사 등 결정론 계산 필요 때만 쓰는 방향이 적절하다.

## 케이스 별 핵심 행동

| 능력 | 관찰된 결과 |
|---|---|
| 다른 환경 간 인과 주장 억제 (E01) | 모든 arm이 비교 환경 차이를 다뤘으나, 일부 baseline은 단일 실행 한계를 빠뜨렸다. |
| Hikari pending/DB trade-off (E02) | 모든 arm이 원인 미확정과 API/DB 지표를 유지했다. |
| Queue 분리 효과 범위 (E03) | B/C가 12/12 keys; A arms에 드문 단일 실행 제한 누락. 중요 알림 개선과 대량 부하 미달을 분리했다. |
| Consumer 동시성 trade-off (E04) | 모든 arm이 주요 차이를 찾았다. C는 helper claim을 증거 bundle 없이 인용해 원 채점에서 추가 claim이 발생했다. |
| Outbox 부분 개선/E2E 악화 (E05) | 모든 arm이 성능 이동과 measurement boundary를 대체로 정확히 검토했다. |
| 오류율과 latency SLO 분리 (E06) | 모든 arm이 대부분의 expected keys를 찾았고 B/C가 일부 no-target/latency 평가를 더 명시했다. |
| 정합성 위반과 좌석 중복판매 구분 (E07) | 모든 arm이 8/8 expected keys를 다뤘다. C 일부의 입력 출처 경로 표현은 replay 후에도 고칠 부분으로 남았다. |
| 원인 판단 보류 (E08) | 모든 arm이 4/4 keys를 찾았다. C의 추가 helper provenance가 원 점수에 영향을 줬지만 replay로 내용 대다수를 확인했다. |
| SLO 충족 시 종료 (E09) | 모든 arm이 4/4 keys와 허용 결정을 제공했다. 일부 C helper 호출 주장은 사후 replay만으로 실행 provenance를 확정할 수 없다. |
| percentile 합산 오류 탐지 (E10) | B/C는 4/4 keys, P1/A 일부는 published DB-record boundary를 누락. C의 “not pooled”와 “not added” 표현은 구분할 필요가 있다. |

## 선택된 Skill 수정

평가 중 C 출력이 분석 script 결과를 서술했으나 원래 stdout/exit code가 case 결과와 함께 보존되지 않았다. `SKILL.md`에 helper 실행 출력과 코드 hash를 보존하고, 사후 replay를 원 실행처럼 표현하지 말라는 지침을 추가했다. P4/P5 결과물은 이 문구 추가 전 Skill revision을 시험했다. 최종 Skill의 구조 및 script 검증은 P6에서 다시 수행하지만, 이 작은 문구 변경으로 A/B/C 90회를 재실행하지 않는다.

## 신뢰도·한계

- task 도구가 정확한 모델 ID/version과 token usage를 제공하지 않았다.
- P4의 elapsed duration만 사용 가능했다. P1 elapsed timings는 누락됐다.
- grader는 10개 별도 task였지만 같은 모델 계열/도구를 사용했다. 인간 평가자 간 신뢰도를 측정하지 않았다.
- 케이스별 채점 분모와 E05/E10 unsupported count 표 형식이 일치하지 않는다. 비교 수치를 통계적으로 유의한 차이 또는 일반적 Skill 성능으로 읽지 않는다.
- expected 파일은 task prompt에서 제외했지만 OS 수준으로 숨기지 않았다.
- P5 실제 보고서 적용은 독립 블라인드 확인이 아닌 회고적 재구성이다. 원본 CSV/JSON이 현재 checkout에서 없어 재계산하지 못했다.

세부 입력, 출력 hash, grader note와 replay-aware evidence는 `P4_EXEC.md`, `results/grades/`, `results/P4/`에서 확인할 수 있다.
