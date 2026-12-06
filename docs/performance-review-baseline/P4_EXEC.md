# P4 실행 기록: A/B/C 성능 리뷰 비교

실행일: 2026-12-06  
상태: 90개 비교 리뷰와 10개 케이스 채점 완료. 점수는 탐색적으로 해석한다.

## 실행 설계와 산출물

- P1의 미적용 기준선 A 30회에 더해 P4에서 A 일반 리뷰, B Skill 적용, C Skill+Python helper를 E01–E10 각각 3회 수행했다. P4 비교는 총 90개 새 Codex task다.
- 각 P4 arm은 동일 케이스의 Markdown 입력과 JSON sidecar를 받았다. A는 일반 리뷰만, B는 Skill/Reference, C는 Skill/Reference와 helper 사용이 차이다.
- 리뷰 원문 90개는 `results/P4/{A,B,C}/E##/run-##/review.md`, P1 기준선 30개는 `results/A-baseline/`에 보존했다. 원문 SHA-256은 각 manifest를 확인한다.
- 독립 채점 task 10개가 케이스마다 P1 baseline 세 출력과 P4 A/B/C 각 세 출력을 기대 판단과 대조했다. 원본 채점은 `results/grades/E##.md`, C helper replay를 반영한 별도 보정은 `results/grades/E##-replay-addendum.md`다.
- CSV는 채점 보고서의 수치를 옮긴 것이다: `scores-original-input-only.csv`(120행), `arm-summary-original-input-only.csv`. 각 케이스의 분모·판정 수는 grading report를 함께 읽어야 한다.

## 원 채점 결과 (입력만 증거로 허용)

| Arm | Finding Recall | Finding Precision | SLO Accuracy | Calculation Accuracy | Evidence Accuracy | Decision Accuracy |
|---|---:|---:|---:|---:|---:|---:|
| P1 A baseline | 152/156 (97.4%) | 165/167 (98.8%) | 189/195 (96.9%) | 159/162 (98.1%) | 216/219 (98.6%) | 42/42 (100%) |
| P4 A 일반 요청 | 153/156 (98.1%) | 170/170 (100%) | 198/198 (100%) | 185/185 (100%) | 217/220 (98.6%) | 42/42 (100%) |
| P4 B Skill | 156/156 (100%) | 155/156 (99.4%) | 214/216 (99.1%) | 132/132 (100%) | 214/215 (99.5%) | 42/42 (100%) |
| P4 C Skill+helper | 156/156 (100%) | 161/165 (97.6%) | 220/220 (100%) | 189/189 (100%) | 211/323 (65.3%) | 42/42 (100%) |

분모는 케이스별 채점 보고서에서 합산했다. SLO와 calculation은 입력에 목표/계산 항목이 없으면 해당 반복을 점수 분모에서 제외했다. Evidence의 claim 수와 finding precision 분모는 출력 내용에 따라 달라진다. 이 비율은 여러 케이스를 가중 합산한 탐색 지표이며 사전 고정된 단일 골드셋 계산으로 보지 않는다.

P1과 P4-A는 입력이 달라 통제 전후 비교가 아니다. P1 A에는 Markdown만 제공했고 P4 A/B/C에는 동일 Markdown과 JSON을 함께 제공했다. P4 내 A/B/C 비교가 상대적으로 적합한 비교다. 모델의 정확한 ID/version은 실행 도구가 노출하지 않아 동일 모델 버전을 확인할 수 없으며, 새 thread에 현재 설정을 상속해 실행했다.

### C helper evidence 보충

C 원 채점은 evaluator가 중립 입력만 읽도록 해 helper 결과를 증거로 채점하지 않았다. 그래서 C의 input-only Evidence 211/323은 helper 진단 내용을 담은 claim이 많을수록 불리하게 계산됐다. P4 종료 후 같은 체크인 helper와 같은 JSON 입력으로 결정론 replay를 수행했고, hash·종료 코드를 `results/P4/C/helper-replay.tsv` 및 JSON에 보존했다. 10개 addendum은 C 출력의 helper 내용 대부분이 replay 결과와 맞는지 따로 확인한다.

이 보충은 원 채점표를 덮어쓰지 않는다. replay는 원래 C task의 stdout 또는 당시 helper 실행 증거가 아니다. 특히 명시적인 original invocation·exit code, 일부 E07 입력 출처 표현처럼 replay로 증명할 수 없는 주장은 계속 미확인/무근거로 남겼다. C의 65.3%만 보고 계산 도구의 정확도가 낮다고 결론 내리지 않으며, replay-aware 결과를 원 채점 수치와 분리한다.

## 경과 시간과 계측 제한

`results/P4/duration-manifest.tsv`의 task-tool `latestTurn.durationMs`로 측정했다. 이것은 모델 순수 생성 시간이 아니라 reasoning, 파일 읽기/실행, 결과 저장을 포함한 각 task 전체 경과시간이다.

| Arm | 출력 수 | 중앙값 | 평균 | P90 | 범위 |
|---|---:|---:|---:|---:|---:|
| P4 A | 30 | 43.806초 | 48.098초 | 63.472초 | 30.983–88.415초 |
| P4 B | 30 | 139.745초 | 146.648초 | 181.033초 | 93.652–312.002초 |
| P4 C | 30 | 144.779초 | 145.249초 | 197.353초 | 90.712–214.245초 |

실제 입력·출력 token은 계측되지 않았다. P1 A 30회는 개별 task 경과시간을 보존하지 않았다. P4 정확한 모델 ID/version도 미확인이다. 따라서 token이나 순수 추론시간의 비교를 주장하지 않는다.

## 유효성 및 평가 한계

- Arm별로 새 task를 사용했고 비교 데이터는 같았지만, 실행 순서를 무작위화했다는 기록은 없다.
- 기대 판단 파일은 task prompt에서 제외했고 C 임시 bundle에도 포함하지 않았다. 하지만 모든 Codex task가 같은 호스트 파일시스템에 접근할 가능성을 OS sandbox로 차단하지 않았다. 따라서 블라인드를 보안 격리로 표현하지 않는다.
- 10개 grading task는 별도 세션이지만 같은 모델 도구의 판정이다. 사람 간 복수 평가자 일치도를 측정하지 않았다.
- 채점 체크리스트는 P4 전에 고정했지만, material-claim/evidence 단위의 세부 분모는 케이스별 grader 보고서에서 구체화됐다. E05/E10 표에는 unsupported claim 열이 일부 누락됐다. `unsupported_claims_count`의 arm 합계는 불완전해 CSV에서는 수치가 비어 있는 출력이 있다.
- P4 A/B/C의 exact prompt bytes/hash가 별도 manifest로 보존되지 않았다. 입력, Skill·helper hash, 출력과 task elapsed time은 보존했지만, 완전한 byte-for-byte rerun 패키지는 아니다.

정량 결과의 세부 판단, replay-aware case result, 오탐과 누락은 각 E01–E10 채점 보고서와 addendum을 참조한다. P4는 모델 행동을 완전히 블라인드·통제한 검증이 아니라 독립 task 기반의 탐색 비교다.
