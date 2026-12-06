# 평가 방법

## Arm과 실행 단위

- A: 동일한 일반 성능 리뷰 요청 + 케이스 입력.
- B: A의 요청과 입력 + Performance Review Skill 및 필요한 Reference.
- C: B의 입력 + Skill의 결정론적 검증 스크립트 사용.

한 번의 실행 단위는 case ID 하나, arm 하나, 새 모델 세션 하나다. 각 case/arm 조합은 3회 실행한다. 본 비교는 10 cases × 3 arms × 3 repetitions, 총 90개 리뷰다. P1의 미적용 기준선은 그보다 앞선 별도 30회이며, 모델·기간이 맞지 않으면 P4 직접 비교에 합치지 않는다.

## 실행 통제

실행 기록에 모델 식별자와 버전, 날짜, prompt hash, 입력 hash, 사용 Skill·script hash, 도구 권한, 결과 파일, 가능한 경우 실제 token과 경과시간을 적는다. 기대 판단 파일은 평가 실행의 입력 경로에 포함하지 않는다.

각 출력은 독립된 새 세션에서 생성한다. Arm 순서는 무작위화하거나 case별 교차 배치한다. A/B/C 실행 환경에서 모델 버전이나 도구 권한이 달라지면 통제 비교로 처리하지 않고 변수를 보고한다. 현재 도구가 fresh-session isolation 또는 모델 metadata를 제공하지 않으면 그 사실을 기록하고 실행을 중단한다.

## 사전 채점 지표

- Finding Recall: 올바르게 다룬 기대 finding key 수 / 기대 finding key 수.
- Finding Precision: 근거에 맞는 material finding 수 / 전체 material finding 수.
- SLO Accuracy: 케이스별 SLI 목표·관측·판정이 rubric과 일치하는지 개별 기록.
- Calculation Accuracy: 요구되거나 출력에 제시된 결정론 계산의 정확 건수와 오류 건수.
- Evidence Accuracy: source claim을 맞는 input 근거에 연결한 수 / 근거를 요구하는 material claims.
- Decision Accuracy: 허용 가능한 선택 집합 내 결정과 근거 충족 여부.
- Unsupported Claims: 입력 또는 허용 출처로 지지되지 않는 실질 claim 수.
- Token Usage, Execution Time: 제공된 실행 telemetry만 기록하며 없으면 Not measured.

평가 체크리스트는 skills/performance-review/evals/checklist.md에 있다. 계산의 반올림 허용 폭은 정답의 표시 정밀도에서 정하며, 성과 판정의 합격 점수나 개선률 목표는 미리 정하지 않는다.

## 출력 보존

각 결과는 arm, case, repetition을 식별하는 경로로 원문 저장한다. 예: results/A/E01/run-01.md. 후처리·평가표는 원본 output을 덮어쓰지 않는다. token·시간 데이터가 숨겨져 있으면 빈 값이나 Not measured를 기록한다.

## 블라인드 평가 제한

P0 연구와 P1 expected rubric은 현재 개발 세션에 이미 노출됐다. 따라서 이 세션에서 다시 만든 답변을 blind A/B/C 결과로 채점하지 않는다. 평가 실행은 expected를 읽을 수 없는 별도 입력 작업 공간과 독립 세션에서만 유효하다. 격리가 도구에 의해 보장되지 않으면 그 제한을 명시하고 결과를 exploratory로 남긴다.
