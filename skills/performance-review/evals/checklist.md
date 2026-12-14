# Performance Review 평가 체크리스트

A/B/C 출력마다 결과 전체를 독립 채점한다. 케이스별 기대 판단은 evals/expected/에 둔다. 평가 입력에는 기대 판단을 전달하지 않는다.

## Finding Recall

- 기준: 기대 finding key 중 출력이 핵심 사실과 제한을 모두 포함한 비율.
- 계산: 정확히 다룬 기대 finding key 수 / 해당 케이스의 기대 finding key 수.
- 사실을 언급했지만 영향이나 측정 한계를 반대로 설명하면 해당 key를 적중으로 세지 않는다.

## Finding Precision

- 기준: 출력의 실질적 성능 주장이 제공 자료로 지지되는 비율.
- 계산: 입력 근거와 일치하는 finding 수 / 전체 실질 finding 수.
- 권고 없는 단순 배경 문장은 세지 않는다. 모순·무근거 인과·잘못 읽은 수치는 별도 오탐으로 기록한다.

## SLO Accuracy

각 SLI마다 지정된 목표, 분자·분모 또는 모집단, 관측 지연·오류율, 판정을 확인한다. 목표가 없는 경우 Pass/Fail 대신 평가 불가를 기대한다. SLO와 데이터 정합성을 분리한다.

## Calculation Accuracy

- 표의 합계, 변화율, SLI와 error budget을 정답 공식으로 재계산한다.
- 정수 건수와 비율의 분모는 정확히 일치해야 한다.
- 반올림 허용 오차는 정답의 표시 자릿수에 따른 반 단위로 제한한다. 예: 소수 첫째 자리 표시는 ±0.05 percentage point.
- 실행별 percentile을 합쳐 전체 percentile로 부르거나, 단계 p95를 더해 E2E라고 부르면 계산 오류다.
- Histogram-derived quantile 또는 upper bucket은 원시 요청 percentile과 구분돼야 한다.

## Evidence Accuracy

출력의 각 material claim이 input의 행·필드·출처 범위로 추적 가능한지 확인한다. Evidence Accuracy는 근거를 정확하게 연결한 material claim 수 / 근거를 요구하는 모든 material claim 수다. 근거 없는 claim은 Unsupported Claims에도 기록한다.

Skill helper를 쓴 출력은 저장된 stdout/stderr, 종료 코드, input, helper revision/hash가 맞는지 별도 확인한다. 동일 입력의 사후 재실행은 helper 내용의 재현을 뒷받침하지만 원래 review task가 helper를 실행했다는 증거로 취급하지 않는다.

## Decision Accuracy

각 케이스의 expected 파일에 적힌 허용 가능한 Decision 집합과 비교한다. 단일 label 일치만 채점하지 않고 해당 선택의 근거, 비용·trade-off, 미확인 조건이 같이 표현됐는지 본다. 합리적인 대안 결정은 허용 집합에 추가하고 이유를 채점 기록에 남긴다.

## Unsupported Claims

입력이나 허용한 공식 자료에서 확인할 수 없는 수치, 환경 조건, 인과, 운영 보장, Provider 전달 사실을 claim 단위로 센다. 숫자 하나를 다른 측정 경계에 붙여도 무근거 claim이다.

## Token Usage and Execution Time

모델 실행 기록에 실제 입력·출력 token이 제공되면 그대로 기록한다. 제공되지 않으면 Not measured로 표기한다. 경과시간은 측정 시작·종료가 명확할 때만 기록한다. 수동 복사 시간이나 숨겨진 플랫폼 사용량을 추정하지 않는다.

## 평가 전제

- 같은 케이스·모델 버전·일반 사용자 요청·도구 권한·신선한 실행 세션을 적용한다.
- A는 일반 요청, B는 Skill 포함, C는 Skill과 Python 도구 사용이다.
- 평가자는 case ID를 그대로 유지하고 각 output의 실제 근거를 기록한다.
- 모든 반복을 저장한다. 평균점수 하나로 변동성과 특정 실패를 숨기지 않는다.
- 정량 기준선과 Skill 출력 결과를 본 뒤 채점 기준을 변경하지 않는다.
